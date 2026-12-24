# Script de population initiale (Historique)
"""
Génère l'historique des données en mode Turbo.
NETTOIE l'environnement au démarrage.
"""
import sys
import os
import time
import json
import random
import logging
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common.config import (
    CHUNK_DURATION,
    DECIMATE_FACTOR,
    SAMPLE_RATE,
    CLOGGING_LEVELS,
    LABEL_NOISE_RATE,
    MODEL_FILENAME,
    RECORDING_DURATION,
)
from common.db_connections import ensure_recording_schema, get_timescale_connection
from common.signal_processing import declarer_enregistrement, enregistrement, insert_batch, lignes_audio, programme


def _noisy_label(true_level: int) -> int:
    """Voir realtime_stream._noisy_label — duplique pour éviter un import cyclique."""
    if LABEL_NOISE_RATE <= 0:
        return true_level
    if random.random() >= LABEL_NOISE_RATE:
        return true_level
    others = [lv for lv in CLOGGING_LEVELS if lv != true_level]
    return random.choice(others) if others else true_level

# Logger spécifique
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("Initial_Pop")

# Chemins
PROGRESS_DIR = "/app/models"
ACQ_FILE = os.path.join(PROGRESS_DIR, "acquisition_progress.json")
TRAINING_FILE = os.path.join(PROGRESS_DIR, "training_progress.json")
MODEL_FILE = os.path.join(PROGRESS_DIR, MODEL_FILENAME)

def write_progress(current, total, status):
    os.makedirs(PROGRESS_DIR, exist_ok=True)
    data = {
        "current": current, "total": total,
        "percentage": round((current/total)*100, 1) if total else 0,
        "status": status
    }
    with open(ACQ_FILE, "w") as f:
        json.dump(data, f)


def reset_all_progress_files():
    """
    Réinitialise TOUS les fichiers de progression au démarrage d'une nouvelle génération.
    Cela garantit que le Dashboard affiche un état cohérent.
    """
    os.makedirs(PROGRESS_DIR, exist_ok=True)
    
    # Reset acquisition progress
    acq_data = {
        "current": 0, "total": 0,
        "percentage": 0.0,
        "status": "starting"
    }
    with open(ACQ_FILE, "w") as f:
        json.dump(acq_data, f)
    logger.info(f"🔄 Fichier {ACQ_FILE} réinitialisé")
    
    # Reset training progress (le training n'a pas encore commencé)
    training_data = {
        "current_epoch": 0,
        "total_epochs": 10,
        "status": "waiting_data",
        "message": "En attente de la génération de données...",
        "loss": 0.0
    }
    with open(TRAINING_FILE, "w") as f:
        json.dump(training_data, f)
    logger.info(f"🔄 Fichier {TRAINING_FILE} réinitialisé")

def clean_environment(conn):
    """
    Nettoie DB et fichiers.
    ATTENTION: Cette fonction est DÉSACTIVÉE par défaut pour préserver les données.
    Utiliser FORCE_CLEAN=true pour forcer le nettoyage.
    """
    force_clean = os.environ.get("FORCE_CLEAN", "false").lower() == "true"
    
    if not force_clean:
        logger.info("ℹ️ Nettoyage désactivé (FORCE_CLEAN != true)")
        return
    
    logger.info("🧹 Nettoyage FORCÉ de l'environnement...")
    
    # 1. Fichiers (on ne supprime que le modèle si explicitement demandé)
    for f in [MODEL_FILE]:
        if os.path.exists(f): 
            try: 
                os.remove(f)
                logger.info(f"🗑️ Fichier supprimé: {f}")
            except Exception as e:
                logger.warning(f"Erreur suppression {f}: {e}")
    
    # 2. Base de données
    try:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE audio_data;")
        conn.commit()
        logger.info("✅ DB Vidée.")
    except Exception as e:
        logger.warning(f"Erreur trunk DB: {e}")

def historique_interrompu() -> bool:
    """Vrai si la dernière génération s'est arrêtée avant la fin (base coupée, service tué)."""
    try:
        with open(ACQ_FILE) as f:
            return json.load(f).get("status") in ("starting", "generating")
    except (OSError, ValueError):
        return False


def inserer(conn, buffer):
    # insert_batch signale un échec sans lever : sans ce contrôle, l'historique aurait des trous
    if not insert_batch(conn, buffer):
        raise RuntimeError("insertion de l'historique refusée par la base")


def run(reprise: bool = False):
    """Génère la dernière heure ; avec `reprise`, seulement ce qui manque après la dernière mesure en base."""
    conn = get_timescale_connection()
    ensure_recording_schema(conn)
    
    # IMPORTANT: Réinitialiser les fichiers de progression AVANT tout
    # Cela garantit que le Dashboard affiche l'état correct (génération en cours)
    reset_all_progress_files()
    
    # Nettoyage optionnel (désactivé par défaut) ; jamais pendant une reprise
    if not reprise:
        clean_environment(conn)
    
    logger.info("🚀 Démarrage Génération Historique (1h)...")
    SIMULATION_HOURS = 1
    maintenant = datetime.now(timezone.utc)
    virtual_clock = maintenant - timedelta(hours=SIMULATION_HOURS)
    if reprise:
        with conn.cursor() as cur:
            cur.execute("SELECT max(time) FROM audio_data;")
            derniere = cur.fetchone()[0]
        if derniere and derniere > virtual_clock:
            virtual_clock = derniere + timedelta(seconds=DECIMATE_FACTOR / SAMPLE_RATE)
            logger.info(f"↩️ Reprise de l'historique après {derniere}")
    total_iterations = max(0, int((maintenant - virtual_clock).total_seconds() / CHUNK_DURATION))
    
    ecoutes, conduite = programme(), None
    buffer = []
    BATCH = 50000 
    
    # Init progress
    write_progress(0, total_iterations, "generating")
    
    current_iter = 0
    
    try:
        while current_iter < total_iterations:
            # Un enregistrement entier par écoute ; le dernier peut être plus court
            nouvelle, reference, level, inst = next(ecoutes)
            if nouvelle:
                conduite = int(virtual_clock.timestamp())
            blocs = min(round(RECORDING_DURATION / CHUNK_DURATION), total_iterations - current_iter)
            signal = enregistrement(level, blocs * CHUNK_DURATION, inst=inst)
            declarer_enregistrement(conn, virtual_clock, conduite, reference)
            buffer += lignes_audio(signal, virtual_clock, _noisy_label(level))
            
            if len(buffer) >= BATCH:
                inserer(conn, buffer)
                buffer = []
                write_progress(current_iter, total_iterations, "generating")
                logger.info(f"📊 {current_iter}/{total_iterations} chunks")
            
            virtual_clock += timedelta(seconds=blocs * CHUNK_DURATION)
            current_iter += blocs
            
        # Final
        if buffer: inserer(conn, buffer)
        write_progress(total_iterations, total_iterations, "completed")
        logger.info("✅ Historique terminé.")
        
    except Exception as e:
        logger.error(f"Erreur: {e}")
        raise
    finally:
        conn.close()

if __name__ == "__main__":
    run()
