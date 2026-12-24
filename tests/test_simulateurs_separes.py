# Une bulle d'un simulateur ne doit jamais rencontrer le modèle de l'autre (image inference)
import asyncio
import importlib
import importlib.util
import os
import sys

import pytest

RACINE = os.path.join(os.path.dirname(__file__), '..', 'services')
sys.path.insert(0, RACINE)

import common.config as config

BULLE = "0123456789abcdef01234567"


@pytest.fixture
def avec(monkeypatch):
    """Recharge la configuration pour un simulateur, puis la remet en état."""
    def choisir(nom):
        monkeypatch.setenv("SIMULATEUR", nom)
        return importlib.reload(config)
    yield choisir
    monkeypatch.undo()
    importlib.reload(config)


def test_un_modele_par_simulateur(avec):
    assert avec("ancien").MODEL_FILENAME == "bubble_classifier.pth"
    assert avec("physique").MODEL_FILENAME != "bubble_classifier.pth"


def test_bulle_sans_mention_compte_comme_ancienne(avec):
    assert avec("ancien").simulateur_filter() == {"simulateur": {"$in": ["ancien", None]}}
    assert avec("physique").simulateur_filter() == {"simulateur": "physique"}


@pytest.fixture
def inference(monkeypatch):
    pytest.importorskip("torch")
    pytest.importorskip("fastapi")
    monkeypatch.setattr(sys, "path", [os.path.join(RACINE, 'inference'), RACINE] + sys.path)
    monkeypatch.delitem(sys.modules, "utils", raising=False)
    spec = importlib.util.spec_from_file_location("inference_main", os.path.join(RACINE, 'inference', 'main.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.model = object()
    return m


class FausseCollection:
    def __init__(self, doc):
        self.doc = doc

    def find_one(self, _):
        return self.doc

    def update_one(self, _, maj):
        self.doc.update(maj["$set"])

    def aggregate(self, _):
        return iter([])


@pytest.mark.parametrize("mention", [{}, {"simulateur": "ancien"}])
def test_api_refuse_une_bulle_de_l_autre_simulateur(inference, mention):
    # Même avec une prédiction déjà enregistrée
    inference.mongo_col = FausseCollection(
        {"_id": 1, "s3_key": "x", "prediction": {"class": 2, "confidence": 0.9}, **mention})
    with pytest.raises(inference.HTTPException) as refus:
        asyncio.run(inference.predict_single(BULLE))
    assert refus.value.status_code == 409
