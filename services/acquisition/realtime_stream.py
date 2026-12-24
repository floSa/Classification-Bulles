# Script de flux temps réel
"""
Simule le flux continu APRES l'historique.
"""
import sys
import os
import time
import random
import logging
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common.config import (
    CHUNK_DURATION,
    CLOGGING_LEVELS,
    LABEL_NOISE_RATE,
    RECORDING_DURATION,
)
from common.db_connections import ensure_recording_schema, get_timescale_connection
from common.signal_processing import declarer_enregistrement, enregistrement, insert_batch, lignes_audio, programme

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("RealTime_Stream")


def _noisy_label(true_level: int) -> int:
    """
    Avec probabilité LABEL_NOISE_RATE, renvoie un label différent du vrai
    niveau utilisé pour la génération (simule des erreurs d'étiquetage).
    """
    if LABEL_NOISE_RATE <= 0:
        return true_level
    if random.random() >= LABEL_NOISE_RATE:
        return true_level
    others = [lv for lv in CLOGGING_LEVELS if lv != true_level]
    return random.choice(others) if others else true_level


def ecrire(conn, bloc: list, fin_bloc: datetime):
    """Insère un bloc puis attend l'instant où il se termine."""
    insert_batch(conn, bloc)
    time.sleep(max(0, (fin_bloc - datetime.now(timezone.utc)).total_seconds()))


def run():
    logger.info("📡 Démarrage Flux Temps Réel...")
    if LABEL_NOISE_RATE > 0:
        logger.info(f"🎲 Bruit de label actif : {LABEL_NOISE_RATE * 100:.1f}% des enregistrements seront mal étiquetés.")
    conn = get_timescale_connection()
    ensure_recording_schema(conn)

    ecoutes, conduite = programme(), None

    try:
        while True:
            nouvelle, reference, level, inst = next(ecoutes)
            debut = datetime.now(timezone.utc)
            if nouvelle:
                conduite = int(debut.timestamp())
            logger.info(f"🔄 Conduite {conduite} : " + ("référence propre" if reference else f"{level}%"))

            declarer_enregistrement(conn, debut, conduite, reference)
            lignes = lignes_audio(enregistrement(level, RECORDING_DURATION, inst=inst), debut, _noisy_label(level))

            # Écrit seconde par seconde, comme un vrai capteur
            fin_bloc, bloc = debut + timedelta(seconds=CHUNK_DURATION), []
            for ligne in lignes:
                if ligne[0] >= fin_bloc:
                    ecrire(conn, bloc, fin_bloc)
                    fin_bloc, bloc = fin_bloc + timedelta(seconds=CHUNK_DURATION), []
                bloc.append(ligne)
            ecrire(conn, bloc, fin_bloc)

    except KeyboardInterrupt:
        pass
    finally:
        conn.close()


if __name__ == "__main__":
    run()
