# L'API compare à la conduite propre quand elle le peut, et dit quand elle ne le peut pas
import asyncio
import json
import os
import sys

import numpy as np
import pytest

RACINE = os.path.join(os.path.dirname(__file__), '..', 'services')
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.join(RACINE, 'inference'))

from conduite import charger_references, estimer
from tests.test_simulateurs_separes import BULLE, FausseCollection, inference  # noqa: F401

REFERENCES = {"ecarts": {"moyennes": [0, 0.05, 0.12, 0.2, 0.33], "ecarts_types": [0.01] * 5, "marge": 7.0},
              "marge_sans_reference": 17.0}
DOC = {"conduite": 1, "recording": 11}


def bulles(recording, frequence, reference=False, n=6):
    return [{"recording": recording, "reference": reference, "frequence": frequence}] * n


COMPLET = bulles(10, 1000, True) + bulles(11, 1000 * np.exp(0.2))


def test_compare_a_la_conduite_propre():
    r = estimer(DOC, COMPLET, REFERENCES, 33.0)
    assert r["method"] == "ecart" and r["margin"] == 7.0
    assert r["pipe_rate"] == pytest.approx(60, abs=1)


@pytest.mark.parametrize("doc, siennes, references", [
    ({"recording": 11}, [], REFERENCES),                                # conduite inconnue
    (DOC, bulles(11, 1200), REFERENCES),                                # jamais écoutée propre
    (DOC, bulles(10, 1000, True) + bulles(11, 1200, n=2), REFERENCES),  # trop peu de bulles
    (DOC, COMPLET, {**REFERENCES, "ecarts": None}),                     # rien d'appris
])
def test_sans_reference_le_dit_et_garde_l_estimation_des_images(doc, siennes, references):
    r = estimer(doc, siennes, references, 33.0)
    assert (r["method"], r["pipe_rate"], r["margin"]) == ("sans_reference", 33.0, 17.0)
    assert r["note"]


def test_l_ecoute_de_reference_n_est_pas_estimee():
    r = estimer({**DOC, "reference": True}, COMPLET, REFERENCES, 33.0)
    assert r["method"] == "reference" and r["pipe_rate"] is None


def test_fichier_absent(tmp_path):
    assert charger_references(str(tmp_path / "absent.json")) == {}
    assert estimer(DOC, COMPLET, {}, 33.0)["margin"] is None


def test_api_refait_l_estimation_quand_la_reference_arrive(inference, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(inference, "MODELS_DIR", str(tmp_path))
    (tmp_path / inference.REFERENCE_FILENAME).write_text(json.dumps(REFERENCES))
    monkeypatch.setattr(inference, "predict_from_s3", lambda *_: (2, 0.9, 41.0))
    inference.model_version = "aaa"
    base = FausseCollection({"_id": 1, "s3_key": "x", "simulateur": "physique", **DOC})
    base.find = lambda *_: base.bulles
    inference.mongo_col = base

    base.bulles = bulles(11, 1000 * np.exp(0.2))
    r = asyncio.run(inference.predict_single(BULLE))
    assert (r.method, r.pipe_rate, r.margin) == ("sans_reference", 41.0, 17.0)

    base.bulles = COMPLET
    r = asyncio.run(inference.predict_single(BULLE))
    assert r.method == "ecart" and r.predicted_label == "40%"
