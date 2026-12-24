# Service Inference - API de prédiction
"""
API REST FastAPI pour l'inférence en temps réel.
Charge le modèle entraîné et prédit le niveau de bouchage pour les bulles.

Particularités :
- Le modèle est rechargé automatiquement s'il apparaît ou est mis à jour
  après le démarrage du service (utile : training et inference tournent en
  parallèle, le fichier .pth peut arriver après le boot de l'API).
- Les prédictions sont écrites dans MongoDB (cache) avec la version du modèle :
  elles sont recalculées dès que le modèle change.
"""

import os
import io
import logging
import asyncio
import sys
from datetime import datetime, timezone
from contextlib import asynccontextmanager

import torch
from PIL import Image
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common.config import MinIOConfig, INDEX_TO_LABEL, MODEL_FILENAME, REFERENCE_FILENAME, SIMULATEUR
from common.db_connections import get_mongo_collection, get_minio_client
from conduite import charger_references, estimer
from utils import load_model, preprocess_image, MODELS_DIR

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("Inference_Service")

# =============================================================================
# ÉTAT GLOBAL
# =============================================================================

model = None
model_version = None       # empreinte du .pth chargé
model_mtime = 0.0          # mtime du .pth chargé en mémoire
device = None
minio_client = None
mongo_col = None

MODEL_PATH = os.path.join(MODELS_DIR, MODEL_FILENAME)
MODEL_WATCH_INTERVAL_S = 5  # période de surveillance du .pth


# =============================================================================
# MODÈLES PYDANTIC
# =============================================================================

class HealthResponse(BaseModel):
    status: str
    model_loaded: bool
    device: str


class PredictionResponse(BaseModel):
    bubble_id: str
    predicted_class: int
    predicted_label: str
    confidence: float
    timestamp: str
    rate: float | None = None              # taux moyen selon les probabilités (%)
    recording_rate: float | None = None    # même taux, moyenné sur les bulles de l'enregistrement
    recording_bubbles: int = 0             # nombre de bulles dans cette moyenne
    pipe: int | None = None                # conduite écoutée
    pipe_rate: float | None = None         # meilleure estimation pour l'enregistrement (%)
    margin: float | None = None            # son erreur moyenne, en points, sur des conduites jamais apprises
    method: str | None = None              # "ecart" (à la conduite propre), "sans_reference" ou "reference"
    note: str | None = None                # la même chose en clair


# =============================================================================
# CHARGEMENT / RECHARGEMENT DU MODÈLE
# =============================================================================

def _file_mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def try_reload_model() -> bool:
    """
    Recharge le modèle si le fichier .pth est apparu ou a été mis à jour
    depuis le dernier chargement. Retourne True si un (re)chargement a eu lieu.
    """
    global model, model_version, model_mtime

    current_mtime = _file_mtime(MODEL_PATH)
    if current_mtime == 0.0:
        return False
    if model is not None and current_mtime == model_mtime:
        return False

    charge = load_model(device)
    if charge is None:
        return False

    model, model_version = charge
    model_mtime = current_mtime
    logger.info(f"✅ Modèle (re)chargé depuis {MODEL_PATH} (version={model_version})")
    return True


async def model_watcher_loop():
    """Vérifie périodiquement si un nouveau modèle est disponible."""
    while True:
        try:
            try_reload_model()
        except Exception as e:
            logger.error(f"Erreur watcher modèle: {e}")
        await asyncio.sleep(MODEL_WATCH_INTERVAL_S)


# =============================================================================
# LIFECYCLE
# =============================================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    global device, minio_client, mongo_col

    logger.info("🚀 Initialisation du service d'inférence...")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    logger.info(f"🖥️ Device: {device}")

    if try_reload_model():
        logger.info("✅ Modèle initial chargé")
    else:
        logger.warning("⚠️ Aucun modèle au démarrage — surveillance activée.")

    minio_client = get_minio_client(ensure_bucket=False)
    mongo_col = get_mongo_collection()

    watcher_task = asyncio.create_task(model_watcher_loop())

    try:
        yield
    finally:
        watcher_task.cancel()
        logger.info("👋 Arrêt du service d'inférence")


app = FastAPI(
    title="Bubble Inference API",
    description="API de prédiction du niveau de bouchage industriel",
    version="1.1.0",
    lifespan=lifespan,
)


# =============================================================================
# ENDPOINTS
# =============================================================================

@app.get("/health", response_model=HealthResponse)
async def health_check():
    return HealthResponse(
        status="ok",
        model_loaded=model is not None,
        device=str(device) if device else "unknown",
    )


@app.get("/predict/{bubble_id}", response_model=PredictionResponse)
async def predict_single(bubble_id: str):
    """
    Prédiction pour une bulle donnée.

    Si une prédiction de ce modèle est déjà stockée dans MongoDB on la renvoie sans
    refaire passer l'image dans le modèle (cache implicite).
    """
    if model is None:
        # Tentative de chargement à la volée au cas où le fichier vient d'arriver
        try_reload_model()
    if model is None:
        raise HTTPException(status_code=503, detail="Modèle non chargé")

    # Le modèle peut être remplacé pendant le calcul : on garde le même couple jusqu'au bout
    modele, version = model, model_version

    from bson import ObjectId

    if not ObjectId.is_valid(bubble_id):
        raise HTTPException(status_code=400, detail="Identifiant de bulle invalide")

    try:
        doc = mongo_col.find_one({"_id": ObjectId(bubble_id)})
        if not doc:
            raise HTTPException(status_code=404, detail="Bulle non trouvée")

        origine = doc.get("simulateur") or "ancien"
        if origine != SIMULATEUR:
            raise HTTPException(status_code=409, detail=(
                f"Bulle du simulateur « {origine} », modèle appris sur « {SIMULATEUR} » : pas de prédiction"))

        # Cache : si la bulle a déjà été prédite par ce modèle, ne pas recalculer
        cached = doc.get("prediction")
        if cached and cached.get("model") == version and "class" in cached and "confidence" in cached:
            taux = {k: cached[k] for k in ("rate", "recording_rate", "recording_bubbles") if k in cached}
            return PredictionResponse(
                bubble_id=bubble_id,
                predicted_class=cached["class"],
                predicted_label=f"{INDEX_TO_LABEL[cached['class']]}%",
                confidence=float(cached["confidence"]),
                timestamp=(cached.get("predicted_at") or datetime.now(timezone.utc)).isoformat(),
                **taux,
                **pipe_estimate(doc, taux.get("recording_rate")),
            )

        s3_key = doc.get("s3_key")
        if not s3_key:
            raise HTTPException(status_code=400, detail="Spectrogramme non disponible")

        predicted_class, confidence, rate = await asyncio.to_thread(predict_from_s3, s3_key, modele)
        taux = {"rate": rate, **recording_estimate(doc.get("recording"), rate, version)}

        now = datetime.now(timezone.utc)
        # Persist en cache pour les prochains appels
        try:
            mongo_col.update_one(
                {"_id": doc["_id"]},
                {"$set": {"prediction": {
                    "class": predicted_class,
                    "label": INDEX_TO_LABEL[predicted_class],
                    "confidence": float(confidence),
                    "predicted_at": now,
                    "model": version,
                    **taux,
                }}},
            )
        except Exception as e:
            logger.warning(f"Impossible de cacher la prédiction pour {bubble_id}: {e}")

        return PredictionResponse(
            bubble_id=bubble_id,
            predicted_class=predicted_class,
            predicted_label=f"{INDEX_TO_LABEL[predicted_class]}%",
            confidence=float(confidence),
            timestamp=now.isoformat(),
            **taux,
            **pipe_estimate(doc, taux.get("recording_rate", rate)),
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Erreur prédiction: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# INFÉRENCE
# =============================================================================

def recording_estimate(recording, rate: float, version: str) -> dict:
    """Moyenne de ce taux et de ceux des bulles déjà prédites, même enregistrement et même modèle."""
    if recording is None:  # bulle d'avant la colonne `recording`
        return {}
    autres = next(mongo_col.aggregate([
        {"$match": {"recording": recording, "prediction.model": version}},
        {"$group": {"_id": None, "somme": {"$sum": "$prediction.rate"}, "n": {"$sum": 1}}},
    ]), {"somme": 0.0, "n": 0})
    n = autres["n"] + 1
    return {"recording_rate": (autres["somme"] + rate) / n, "recording_bubbles": n}


def pipe_estimate(doc: dict, taux_image: float | None) -> dict:
    """Refait à chaque appel : la conduite reçoit de nouvelles bulles, parfois une nouvelle référence."""
    bulles = []
    if doc.get("conduite") is not None:
        bulles = list(mongo_col.find(
            {"conduite": doc["conduite"], "frequence": {"$exists": True},
             "$or": [{"reference": True}, {"recording": doc["recording"]}]},
            {"_id": 0, "recording": 1, "reference": 1, "frequence": 1}))
    return estimer(doc, bulles, charger_references(os.path.join(MODELS_DIR, REFERENCE_FILENAME)), taux_image)


def predict_from_s3(s3_key: str, modele) -> tuple[int, float, float]:
    """Charge un spectrogramme depuis MinIO ; renvoie (classe, confiance, taux moyen en %)."""
    response = minio_client.get_object(MinIOConfig.BUCKET, s3_key)
    img_data = response.read()
    response.close()
    response.release_conn()

    image = Image.open(io.BytesIO(img_data)).convert('L').convert('RGB')
    tensor = preprocess_image(image).unsqueeze(0).to(device)

    modele.eval()
    with torch.no_grad():
        outputs = modele(tensor)
        probabilities = torch.softmax(outputs, dim=1)
        confidence, predicted = torch.max(probabilities, 1)

    rate = sum(p * INDEX_TO_LABEL[i] for i, p in enumerate(probabilities[0].tolist()))
    return predicted.item(), confidence.item(), rate


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
