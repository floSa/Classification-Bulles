# Apprentissage de l'écart à la conduite propre
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services', 'training'))

from common.config import CLOGGING_LEVELS
from ecart_conduite import apprendre_ecarts, ecarts_par_conduite


def conduites(n, bulles=8):
    rng, docs = np.random.default_rng(0), []
    for c in range(n):
        propre = rng.uniform(900, 1500)
        for r, (niveau, reference) in enumerate([(0, True)] + [(v, False) for v in CLOGGING_LEVELS]):
            f = propre * np.exp(niveau / 300 + rng.normal(0, 0.005))
            docs += [{"conduite": c, "recording": 10 * c + r, "reference": reference,
                      "label": niveau, "frequence": f}] * bulles
    return docs


def test_apprend_malgre_des_conduites_toutes_differentes():
    m = apprendre_ecarts(conduites(30), 0.2)
    assert m["conduites"] == 30 and m["marge"] < 5
    assert np.all(np.diff(m["moyennes"]) > 0)


def test_la_reference_n_est_pas_un_exemple():
    assert all(len(p) == 5 for p in ecarts_par_conduite(conduites(3)).values())


def test_refuse_avec_trop_peu_de_conduites_ou_sans_reference():
    assert apprendre_ecarts(conduites(4), 0.2) is None
    assert apprendre_ecarts([d for d in conduites(30) if not d["reference"]], 0.2) is None


def test_une_conduite_incomplete_sert_quand_meme():
    docs = [d for d in conduites(30) if not (d["conduite"] < 10 and d["label"] == 60)]
    assert apprendre_ecarts(docs, 0.2)["conduites"] == 30
