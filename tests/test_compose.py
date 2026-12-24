# Les poids préentraînés doivent survivre à la recréation du conteneur d'entraînement
import os
import re

COMPOSE = os.path.join(os.path.dirname(__file__), '..', 'docker-compose.yml')


def test_le_cache_des_poids_est_dans_un_volume():
    texte = open(COMPOSE, encoding="utf-8").read()
    service = re.search(r"^  training:\n.*?(?=^  \w+:|^\w)", texte, re.S | re.M).group()
    cache = re.search(r"- TORCH_HOME=(\S+)", service).group(1)
    volume = re.search(rf"- (\w+):{re.escape(cache)}\b", service).group(1)
    assert re.search(rf"^  {volume}:", texte.split("\nvolumes:")[1], re.M)
