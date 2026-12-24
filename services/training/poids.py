# Téléchargement des poids préentraînés, sans dépendance à PyTorch pour être testable
import http.client
import logging
import socket
import time

logger = logging.getLogger("Training_Service")


def attendre_poids(charger, signaler, delai: float = 30, pause: float = 60):
    """
    Appelle `charger` jusqu'à ce qu'il réussisse ; `signaler` reçoit le message de chaque échec.

    `delai` : secondes sans réponse avant d'abandonner un essai. PyTorch n'en fixe aucun, un
    réseau qui se tait laisserait le service suspendu.
    """
    ancien = socket.getdefaulttimeout()
    while True:
        socket.setdefaulttimeout(delai)
        try:
            logger.info("📥 Chargement des poids préentraînés de MobileNetV2...")
            charger()
            return
        # RuntimeError : fichier reçu abîmé (empreinte fausse)
        except (OSError, http.client.HTTPException, RuntimeError) as e:
            message = (
                "Poids préentraînés de MobileNetV2 absents et téléchargement impossible : "
                f"vérifiez la connexion à Internet. Nouvel essai dans une minute. ({e})"
            )
            logger.error(message)
            signaler(message)
        finally:
            socket.setdefaulttimeout(ancien)
        time.sleep(pause)
