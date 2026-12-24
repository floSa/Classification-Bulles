# Un réseau muet ne doit pas suspendre le service d'entraînement
import os
import socket
import sys
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services', 'training'))

from poids import attendre_poids


def test_reseau_muet_abandonne_signale_puis_reessaie():
    muet = socket.create_server(("127.0.0.1", 0))  # accepte la connexion, ne répond jamais
    essais, messages = [], []

    def charger():
        essais.append(1)
        if len(essais) == 1:
            urllib.request.urlopen(f"http://127.0.0.1:{muet.getsockname()[1]}/")

    debut = time.monotonic()
    attendre_poids(charger, messages.append, delai=0.3, pause=0)
    muet.close()

    assert time.monotonic() - debut < 5
    assert len(essais) == 2 and len(messages) == 1 and "Internet" in messages[0]
    assert socket.getdefaulttimeout() is None
