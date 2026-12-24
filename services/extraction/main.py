# Service d'Extraction - Détection et découpage des bulles
"""
Ce service surveille TimescaleDB pour détecter les événements acoustiques (bulles)
et les enregistre dans MongoDB pour traitement ultérieur.
"""

import time
import logging
import sys
import os
import numpy as np
import scipy.signal
from datetime import datetime, timedelta, timezone
from pymongo import ASCENDING, UpdateOne

# Ajout du chemin parent pour importer common
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common.config import SAMPLE_RATE, DECIMATE_FACTOR, MongoConfig
from common.db_connections import ensure_recording_schema, get_timescale_connection, get_mongo_client

logging.basicConfig(
    level=logging.DEBUG, 
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("Extraction_Service")

# =============================================================================
# CONFIGURATION DSP (Traitement du Signal)
# =============================================================================

BATCH_DURATION = 1.0       # On traite par blocs de 1 seconde pour fluidité temps réel
MARGIN_DURATION = 0.2       # Marge réduite pour fenêtres courtes (0.5 -> 0.2)
BUBBLE_LENGTH = 0.2         # Durée extraite par bulle (secondes)
PRE_ROLL = 0.05             # Temps gardé avant le pic (pour avoir l'attaque)
PEAK_HEIGHT = 0.3           # Seuil minimum d'amplitude pour considérer une bulle

# Fréquence effective après décimation
EFFECTIVE_FS = SAMPLE_RATE / DECIMATE_FACTOR
MIN_PEAK_DISTANCE = int(0.15 * EFFECTIVE_FS)  # Pas de bulles trop proches

# =============================================================================
# FONCTIONS MONGODB
# =============================================================================

def init_mongo_indexes(db):
    """Crée les index pour accélérer les recherches futures."""
    db[MongoConfig.COLLECTION_BUBBLES].create_index([("processed", ASCENDING)])
    db[MongoConfig.COLLECTION_BUBBLES].create_index([("timestamp", ASCENDING)])
    db[MongoConfig.COLLECTION_BUBBLES].create_index([("conduite", ASCENDING)])


def get_last_checkpoint(db, pg_conn):
    """Récupère la date de fin du dernier traitement."""
    state = db[MongoConfig.COLLECTION_STATE].find_one({"_id": "extraction_cursor"})
    
    if state:
        return state["last_processed_timestamp"].replace(tzinfo=timezone.utc)
    
    # Si aucun état, on ne cherche PAS dans tout l'historique (trop lent).
    # On reprend le flux temps réel avec une marge de sécurité de 30 secondes.
    logger.warning("⚠️ Aucun checkpoint trouvé. Démarrage au temps actuel - 30s.")
    return datetime.now(timezone.utc) - timedelta(seconds=30)


def update_checkpoint(db, new_timestamp):
    """Sauvegarde où on s'est arrêté."""
    db[MongoConfig.COLLECTION_STATE].update_one(
        {"_id": "extraction_cursor"},
        {"$set": {"last_processed_timestamp": new_timestamp}},
        upsert=True
    )

# =============================================================================
# FONCTIONS DE TRAITEMENT
# =============================================================================

def fetch_audio_segment(conn, start_time, duration_with_margin):
    """
    Récupère le signal audio brut depuis TimescaleDB.
    Retourne : (timestamps, amplitudes, labels, enregistrements) ou quatre None si vide.
    Un enregistrement est (numéro, simulateur, conduite, référence ?) ; l'audio d'avant n'a que "ancien".
    """
    end_time = start_time + timedelta(seconds=duration_with_margin)
    
    query = """
        SELECT time, amplitude, label, recording, simulateur, conduite, reference
        FROM audio_data LEFT JOIN recordings USING (recording)
        WHERE time >= %s AND time < %s
        ORDER BY time ASC;
    """
    
    with conn.cursor() as cur:
        cur.execute(query, (start_time, end_time))
        rows = cur.fetchall()
        
    if not rows:
        return None, None, None, None

    # Conversion en Numpy pour traitement rapide
    times = np.array([r[0] for r in rows])
    amps = np.array([r[1] for r in rows], dtype=np.float32)
    labels = np.array([r[2] for r in rows], dtype=np.int16)
    recordings = [(r[3], r[4] or "ancien", r[5], bool(r[6])) for r in rows]
    
    return times, amps, labels, recordings


def next_audio_time(conn, after):
    """Première mesure à partir de `after`, ou None si rien n'est encore écrit."""
    with conn.cursor() as cur:
        cur.execute("SELECT min(time) FROM audio_data WHERE time >= %s;", (after,))
        return cur.fetchone()[0]


def process_and_extract(times, amps, labels, recordings):
    """
    Cœur du système : Détection de pics et découpage.
    
    Returns:
        Liste de documents MongoDB représentant les bulles extraites
    """
    extracted_bubbles = []
    
    # 1. Détection des pics (Bubbles)
    peaks, properties = scipy.signal.find_peaks(
        amps, 
        height=PEAK_HEIGHT, 
        distance=MIN_PEAK_DISTANCE
    )
    
    samples_len = int(BUBBLE_LENGTH * EFFECTIVE_FS)
    pre_roll_len = int(PRE_ROLL * EFFECTIVE_FS)
    
    for p_idx in peaks:
        # 2. Calcul des indices de découpe
        start_idx = p_idx - pre_roll_len
        end_idx = start_idx + samples_len
        
        # 3. Vérification des bords
        if start_idx < 0 or end_idx > len(amps):
            continue
            
        # Une fenêtre à cheval sur deux enregistrements mélangerait deux installations
        if recordings[start_idx] != recordings[end_idx - 1]:
            continue
            
        # 4. Extraction
        bubble_amp = amps[start_idx:end_idx]
        bubble_time = times[p_idx]
        bubble_label = labels[p_idx]
        
        # Récupération du peak height
        peak_mask = np.where(peaks == p_idx)[0]
        peak_height_val = properties["peak_heights"][peak_mask[0]] if len(peak_mask) > 0 else 0.0
        
        # Création du document Mongo
        doc = {
            "timestamp": bubble_time,
            "label": int(bubble_label),
            **dict(zip(("recording", "simulateur", "conduite", "reference"), recordings[p_idx])),
            "amplitude_max": float(peak_height_val),
            "duration_sec": BUBBLE_LENGTH,
            "sample_rate": int(EFFECTIVE_FS),
            "raw_audio": bubble_amp.tolist(),
            "processed": False,
            "s3_spectrogram_path": None
        }
        extracted_bubbles.append(doc)
        
    return extracted_bubbles


def main():
    logger.info("🚀 Démarrage du service d'Extraction...")
    
    # Initialisation des connexions
    try:
        mongo_client = get_mongo_client()
        db = mongo_client[MongoConfig.DATABASE]
        init_mongo_indexes(db)
        
        pg_conn = get_timescale_connection()
        ensure_recording_schema(pg_conn)
        # Lecture seule : sans autocommit, la transaction reste ouverte et bloque la rétention
        pg_conn.autocommit = True
    except Exception as e:
        logger.error(f"FATAL ERROR INIT: {e}")
        exit(1)
    
    try:
        while True:
            # 1. Où en sommes-nous ?
            current_cursor = get_last_checkpoint(db, pg_conn)
            
            target_next_cursor = current_cursor + timedelta(seconds=BATCH_DURATION)
            
            # Sécurité : on attend que Timescale ait fini d'écrire
            # On réduit la latence de sécurité à 0.5s pour le mode temps réel
            safety_now = datetime.now(timezone.utc) - timedelta(seconds=0.5)
            
            # 2. Logique Turbo vs Wait
            if target_next_cursor > safety_now:
                time.sleep(1.0)
                continue

            # 3. Où commence le bloc suivant ? Demandé avant la lecture : tout ce qui
            #    précède est alors déjà écrit. Plus loin que prévu = trou dans l'audio.
            suite = next_audio_time(pg_conn, target_next_cursor)
            if suite is None:
                time.sleep(1.0)
                continue
            if suite - target_next_cursor > timedelta(seconds=BATCH_DURATION):
                logger.warning(f"⚠️ Trou dans l'audio après {current_cursor}, reprise à {suite}")
            target_next_cursor = suite

            # Récupération des données (Batch + Marge)
            times, amps, labels, recordings = fetch_audio_segment(
                pg_conn, 
                current_cursor, 
                BATCH_DURATION + MARGIN_DURATION
            )

            # 4. Traitement
            bubbles = [] if times is None else process_and_extract(times, amps, labels, recordings)
            
            # 5. Sauvegarde Mongo
            if bubbles:
                # Une bulle déjà enregistrée (bord de bloc, arrêt avant le checkpoint) n'est pas doublée
                db[MongoConfig.COLLECTION_BUBBLES].bulk_write([
                    UpdateOne({"timestamp": b["timestamp"]}, {"$setOnInsert": b}, upsert=True)
                    for b in bubbles
                ])
                logger.info(f"✅ Extrait {len(bubbles)} bulles entre {current_cursor.time()} et {target_next_cursor.time()}")
            else:
                logger.info(f"∅ Aucune bulle détectée sur ce segment.")

            # 6. Mise à jour du Checkpoint
            update_checkpoint(db, target_next_cursor)

    except KeyboardInterrupt:
        logger.info("Arrêt du service.")
    finally:
        pg_conn.close()


if __name__ == "__main__":
    main()
