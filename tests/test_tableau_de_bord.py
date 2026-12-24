# Le tableau de bord reste sur l'entraînement tant qu'aucun modèle fini n'existe (image app)
import json
import os
import sys

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

APP = os.path.join(os.path.dirname(__file__), '..', 'services', 'app')


def titre(dossier, monkeypatch):
    monkeypatch.setattr(sys, "path", [APP, os.path.dirname(APP)] + sys.path)
    monkeypatch.delitem(sys.modules, "utils", raising=False)
    source = open(os.path.join(APP, "main.py"), encoding="utf-8").read()
    source = source.replace("__file__", repr(os.path.join(APP, "main.py")))
    source = source.replace('"/app/models"', repr(str(dossier)))
    return AppTest.from_string(source, default_timeout=60).run().title[0].value


def test_bascule_seulement_avec_un_modele_fini(tmp_path, monkeypatch):
    (tmp_path / "acquisition_progress.json").write_text(json.dumps({"status": "completed", "total": 1, "current": 1}))
    (tmp_path / "training_progress.json").write_text(json.dumps({"status": "training", "current_epoch": 1}))
    (tmp_path / "bubble_classifier_physique.pth.partiel").touch()
    assert "Initialisation" in titre(tmp_path, monkeypatch)

    (tmp_path / "bubble_classifier.pth").touch()  # modèle de l'ancien simulateur : ne compte pas
    assert "Initialisation" in titre(tmp_path, monkeypatch)

    (tmp_path / "bubble_classifier_physique.pth").touch()
    assert "Temps Réel" in titre(tmp_path, monkeypatch)
