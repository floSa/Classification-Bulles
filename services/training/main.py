# Service Training - Entraînement du modèle CNN
"""
Service d'entraînement du classificateur de bulles.
Utilise MobileNetV2 avec Transfer Learning.
"""

import copy
import os
import time
import json
import logging
import sys
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader, Subset
from torchvision import models

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common.config import INDEX_TO_LABEL, LABEL_TO_INDEX, MODEL_FILENAME, REFERENCE_FILENAME, simulateur_filter
from common.db_connections import get_timescale_connection, get_mongo_collection
from decoupage import split_by_recording
from ecart_conduite import apprendre_ecarts
from poids import attendre_poids
from utils import BubbleDataset, get_transforms, MODELS_DIR

logging.basicConfig(
    level=logging.INFO, 
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("Training_Service")

# =============================================================================
# HYPERPARAMÈTRES
# =============================================================================

BATCH_SIZE = 32
EPOCHS = 10
LEARNING_RATE = 0.001
VAL_SPLIT = 0.2
NUM_CLASSES = len(LABEL_TO_INDEX)

# =============================================================================
# FONCTIONS D'ENTRAÎNEMENT
# =============================================================================

# Seuils minimum pour l'entraînement
MIN_SPECTROGRAMS = 3000  # Plancher : environ 25 min de temps réel, soit 15 enregistrements par niveau
WAIT_INTERVAL = 10     # Secondes entre les vérifications


def check_model_exists():
    """Vérifie si un modèle existe déjà dans le volume dédié."""
    model_path = os.path.join(MODELS_DIR, MODEL_FILENAME)
    return os.path.exists(model_path)


def check_timescale_has_data() -> bool:
    """Vérifie si TimescaleDB contient des données brutes."""
    try:
        conn = get_timescale_connection(max_retries=3, retry_delay=2.0)
        cursor = conn.cursor()
        cursor.execute("SELECT EXISTS (SELECT 1 FROM audio_data);")
        exists = cursor.fetchone()[0]
        cursor.close()
        conn.close()
        return exists
    except Exception as e:
        logger.warning(f"⚠️ Erreur vérification TimescaleDB: {e}")
        return False


def count_processed_spectrograms() -> int:
    """Compte le nombre de spectrogrammes traités dans MongoDB."""
    try:
        col = get_mongo_collection()
        return col.count_documents({"processed": True, "s3_key": {"$exists": True}, **simulateur_filter()})
    except Exception as e:
        logger.warning(f"⚠️ Erreur comptage MongoDB: {e}")
        return 0


# Chemin du fichier de progression
PROGRESS_FILE = os.path.join(MODELS_DIR, "training_progress.json")
ACQ_PROGRESS_FILE = os.path.join(MODELS_DIR, "acquisition_progress.json")


def update_training_progress(status="training", epoch=0, total_epochs=0, loss=0.0, message=""):
    """Écrit la progression dans le fichier JSON partagé."""
    progress = {
        "status": status,
        "current_epoch": epoch,
        "total_epochs": total_epochs,
        "loss": loss,
        "message": message,
        "timestamp": time.time()
    }
    try:
        with open(PROGRESS_FILE, "w") as f:
            json.dump(progress, f)
    except Exception as e:
        logger.warning(f"Erreur écriture progression: {e}")


def get_acquisition_status():
    """Lit le statut de l'acquisition."""
    if os.path.exists(ACQ_PROGRESS_FILE):
        try:
            with open(ACQ_PROGRESS_FILE, "r") as f:
                return json.load(f)
        except:
            pass
    return {}


def wait_for_data_generation():
    """
    LOGIQUE STRICTE : 
    1. Attend que l'Acquisition soit TERMINEE (génération 1h finie).
    2. Attend que la Transformation ait traité TOUS les chunks générés.
    """
    logger.info("⏳ Phase 1 : Attente de la fin de l'Acquisition...")
    
    # Etape 1 : Attente fin Acquisition
    total_generated = 0
    while True:
        acq_status = get_acquisition_status()
        status = acq_status.get("status", "unknown")
        current = acq_status.get("current", 0)
        total = acq_status.get("total", 0)
        
        update_training_progress(
            status="waiting_data", 
            message=f"Acquisition en cours : {current}/{total} chunks"
        )
        
        if status == "completed":
            total_generated = total
            logger.info(f"✅ Acquisition terminée ({total_generated} chunks).")
            break
            
        time.sleep(WAIT_INTERVAL)

    # Etape 2 : Attente fin Transformation (Spectrogrammes)
    # On tolère une petite marge d'erreur (ex: 95% des données) car il peut y avoir des pertes (bout de signal coupé)
    # Plancher : après un redémarrage, l'acquisition n'annonce plus qu'un chunk au total
    target_spectrograms = max(MIN_SPECTROGRAMS, int(total_generated * 0.95))
    
    logger.info(f"⏳ Phase 2 : Attente de la Transformation ({target_spectrograms} spectrogrammes requis)...")
    
    while True:
        count = count_processed_spectrograms()
        
        update_training_progress(
            status="waiting_data", 
            message=f"Transformation en cours : {count}/{target_spectrograms} spectrogrammes"
        )
        
        if count >= target_spectrograms:
            logger.info(f"✅ {count} spectrogrammes prêts (Target: {target_spectrograms}). Lancement Training.")
            update_training_progress(status="starting", message="Démarrage de l'entraînement...")
            return
            
        logger.info(f"📊 Transformation: {count}/{target_spectrograms}...")
        time.sleep(WAIT_INTERVAL)



def train_model():
    """Lance la boucle d'entraînement optimisée."""
    logger.info("🚀 Démarrage de l'entraînement...")
    update_training_progress(status="starting", message="Initialisation du modèle...")

    
    # 1. Préparation des Données
    full_dataset = BubbleDataset(transform=get_transforms(train=True))
    dataset_size = len(full_dataset)
    
    if dataset_size == 0:
        logger.warning("⚠️ Aucune donnée trouvée dans la base. Annulation.")
        return False

    train_idx, val_idx = split_by_recording(full_dataset.samples, VAL_SPLIT)
    train_size, val_size = len(train_idx), len(val_idx)
    if not train_size or not val_size:
        logger.warning("⚠️ Trop peu d'enregistrements pour séparer entraînement et validation. Annulation.")
        return False
    train_data = Subset(full_dataset, train_idx)
    
    # Validation : mêmes échantillons, mais sans l'augmentation (RandomErasing)
    val_dataset = copy.copy(full_dataset)
    val_dataset.transform = get_transforms(train=False)
    val_data = Subset(val_dataset, val_idx)

    train_loader = DataLoader(
        train_data, 
        batch_size=BATCH_SIZE, 
        shuffle=True, 
        num_workers=4, 
        pin_memory=True
    )
    val_loader = DataLoader(
        val_data, 
        batch_size=BATCH_SIZE, 
        shuffle=False, 
        num_workers=4, 
        pin_memory=True
    )
    
    logger.info(f"📊 Données: {train_size} train, {val_size} validation.")

    # 2. Configuration du Modèle
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    logger.info(f"🖥️ Utilisation du device : {device}")

    # MobileNetV2 avec weights modernes (PyTorch 2.x compatible)
    model = models.mobilenet_v2(weights=models.MobileNet_V2_Weights.IMAGENET1K_V1)
    # Adaptation de la dernière couche pour notre nombre de classes
    model.classifier[1] = nn.Linear(model.last_channel, NUM_CLASSES)
    model.to(device)

    criterion = nn.CrossEntropyLoss()
    optimizer = optim.Adam(model.parameters(), lr=LEARNING_RATE)
    
    # Mixed Precision Training (torch.amp.GradScaler n'existe qu'à partir de PyTorch 2.3)
    use_amp = torch.cuda.is_available()
    scaler = torch.cuda.amp.GradScaler() if use_amp else None

    # 3. Boucle d'entraînement
    # Écrit à part, publié seulement à la fin : l'inférence et le tableau de bord ne voient
    # jamais un modèle à moitié entraîné, et un arrêt en route ne passe pas pour un succès
    best_acc = -1.0
    model_path = os.path.join(MODELS_DIR, MODEL_FILENAME)
    partial_path = model_path + ".partiel"

    for epoch in range(EPOCHS):
        model.train()
        running_loss = 0.0
        correct = 0
        total = 0

        for inputs, labels in train_loader:
            inputs, labels = inputs.to(device), labels.to(device)

            optimizer.zero_grad()

            if use_amp:
                with torch.amp.autocast("cuda"):
                    outputs = model(inputs)
                    loss = criterion(outputs, labels)

                scaler.scale(loss).backward()
                scaler.step(optimizer)
                scaler.update()
            else:
                outputs = model(inputs)
                loss = criterion(outputs, labels)
                loss.backward()
                optimizer.step()
            
            running_loss += loss.item() * inputs.size(0)
            _, predicted = torch.max(outputs, 1)
            total += labels.size(0)
            correct += (predicted == labels).sum().item()
            
        epoch_loss = running_loss / train_size
        epoch_acc = correct / total
        
        # Validation
        val_acc = evaluate(model, val_loader, device)
        
        logger.info(
            f"Epoch {epoch+1}/{EPOCHS} | "
            f"Loss: {epoch_loss:.4f} | "
            f"Train Acc: {epoch_acc:.4f} | "
            f"Val Acc: {val_acc:.4f}"
        )
        
        # Écrire la progression dans un fichier JSON
        progress_data = {
            "current_epoch": epoch + 1,
            "total_epochs": EPOCHS,
            "loss": epoch_loss,
            "train_acc": epoch_acc,
            "val_acc": val_acc,
            "status": "training"
        }
        progress_file = os.path.join(MODELS_DIR, "training_progress.json")
        with open(progress_file, "w") as f:
            json.dump(progress_data, f)
        
        # Sauvegarde du meilleur modèle
        if val_acc > best_acc:
            best_acc = val_acc
            torch.save(model.state_dict(), partial_path)
            logger.info(f"💾 Modèle retenu (Meilleur Val Acc: {best_acc:.4f})")

    model.load_state_dict(torch.load(partial_path))
    ecrire_references(marge_par_enregistrement(model, val_loader, [full_dataset.samples[i] for i in val_idx], device))
    os.replace(partial_path, model_path)
    logger.info(f"✅ Modèle publié : {model_path}")

    # Marquer l'entraînement comme terminé
    progress_data = {
        "current_epoch": EPOCHS,
        "total_epochs": EPOCHS,
        "status": "completed",
        "train_acc": epoch_acc,
        "val_acc": val_acc
    }
    progress_file = os.path.join(MODELS_DIR, "training_progress.json")
    with open(progress_file, "w") as f:
        json.dump(progress_data, f)
    
    logger.info("🏁 Entraînement terminé.")
    return True


def marge_par_enregistrement(model, loader, samples, device) -> float:
    """Erreur moyenne, en points, du taux moyenné sur chaque enregistrement (sans référence)."""
    niveaux = torch.tensor([float(INDEX_TO_LABEL[i]) for i in range(NUM_CLASSES)], device=device)
    model.eval()
    taux = []
    with torch.no_grad():
        for inputs, _ in loader:
            taux += (torch.softmax(model(inputs.to(device)).float(), dim=1) @ niveaux).tolist()
    groupes = {}
    for i, (s, t) in enumerate(zip(samples, taux)):
        rec = s.get("recording")
        groupes.setdefault(i if rec is None else ("rec", rec), []).append((t, s["label"]))
    erreurs = [abs(sum(t for t, _ in g) / len(g) - g[0][1]) for g in groupes.values()]
    return sum(erreurs) / len(erreurs)


def ecrire_references(marge_sans_reference: float):
    """Apprend le modèle d'écart à la conduite propre et l'écrit avec les deux marges d'erreur."""
    bulles = list(get_mongo_collection().find(
        {"conduite": {"$ne": None}, "frequence": {"$exists": True}, "label": {"$exists": True}, **simulateur_filter()},
        {"_id": 0, "conduite": 1, "recording": 1, "reference": 1, "frequence": 1, "label": 1}))
    ecarts = apprendre_ecarts(bulles, VAL_SPLIT)
    if ecarts:
        logger.info(f"📏 Avec référence : {ecarts['conduites']} conduites, erreur moyenne {ecarts['marge']:.1f} points")
    else:
        logger.warning("⚠️ Trop peu de conduites avec référence : estimation sans référence seulement.")
    logger.info(f"📏 Sans référence : erreur moyenne {marge_sans_reference:.1f} points")
    chemin = os.path.join(MODELS_DIR, REFERENCE_FILENAME)
    with open(chemin + ".partiel", "w") as f:
        json.dump({"ecarts": ecarts, "marge_sans_reference": marge_sans_reference}, f)
    os.replace(chemin + ".partiel", chemin)


def evaluate(model, loader, device):
    """Évalue le modèle sur un dataset."""
    model.eval()
    correct = 0
    total = 0
    with torch.no_grad():
        for inputs, labels in loader:
            inputs, labels = inputs.to(device), labels.to(device)
            outputs = model(inputs)
            _, predicted = torch.max(outputs, 1)
            total += labels.size(0)
            correct += (predicted == labels).sum().item()
    return correct / total if total > 0 else 0


def main():
    logger.info("🔧 Service d'Entraînement Initialisé.")
    
    # Vérification dossier models
    if not os.path.exists(MODELS_DIR):
        os.makedirs(MODELS_DIR, exist_ok=True)
        logger.info(f"📁 Dossier {MODELS_DIR} créé.")

    # 1. Vérifier si un modèle existe déjà
    if check_model_exists():
        logger.info(f"✅ Un modèle existe déjà ({MODEL_FILENAME}).")
        logger.info("Le service passe en mode attente. Pour réentraîner : supprimer le modèle dans models/, puis relancer ce service.")
        while True:
            time.sleep(3600)
    
    # Poids ImageNet vérifiés avant l'attente des données : sinon l'échec arrive 40 minutes plus tard
    attendre_poids(
        lambda: models.mobilenet_v2(weights=models.MobileNet_V2_Weights.IMAGENET1K_V1),
        lambda message: update_training_progress(status="error", message=message),
    )

    # 2. Vérifier si TimescaleDB contient des données brutes
    logger.info("🔍 Vérification des données brutes dans TimescaleDB...")
    has_raw_data = check_timescale_has_data()
    
    if has_raw_data:
        logger.info("✅ Données brutes trouvées dans TimescaleDB.")
    else:
        logger.info("⚠️ Aucune donnée dans TimescaleDB. Attente de la génération...")
    
    # 3. Attendre suffisamment de spectrogrammes traités
    wait_for_data_generation()
    
    # 4. Lancer l'entraînement
    logger.info("🚀 Lancement de l'entraînement...")
    success = train_model()
    
    if success:
        logger.info("✅ Entraînement terminé avec succès. Passage en veille.")
    else:
        logger.warning("⚠️ Entraînement échoué. Relancer le service pour réessayer.")
    
    # Mode veille
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
