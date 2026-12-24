# Estimation par comparaison avec la même conduite propre
import os
import sys
from itertools import islice

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services'))

import common.signal_processing as spr
from common import simulation_physique as sp
from common.config import CLOGGING_LEVELS
from common.reference import ModeleEcart, ecart, frequence_bulle


def bulles(recording, frequence, n=10, reference=False):
    return [{"recording": recording, "reference": reference, "frequence": frequence} for _ in range(n)]


def test_frequence_retrouvee_malgre_le_bruit():
    fs, rng = 4009, np.random.default_rng(0)
    t = np.arange(int(0.15 * fs)) / fs
    son = np.concatenate([np.zeros(int(0.05 * fs)), np.exp(-80 * t) * np.sin(2 * np.pi * 1300 * t)])
    assert frequence_bulle(son + rng.normal(0, 0.03, len(son)), fs) == pytest.approx(1300, rel=0.01)


def test_ecart_a_la_reference():
    assert ecart(bulles(1, 1000, reference=True) + bulles(2, 1310), 2) == pytest.approx(np.log(1.31))
    # Plusieurs références : leur moyenne
    assert ecart(bulles(1, 900, reference=True) + bulles(3, 1100, reference=True) + bulles(2, 1000), 2) == 0


def test_pas_d_ecart_sans_reference_ou_avec_trop_peu_de_bulles():
    assert ecart(bulles(2, 1310), 2) is None
    assert ecart(bulles(1, 1000, n=2, reference=True) + bulles(2, 1310), 2) is None
    assert ecart(bulles(1, 1000, reference=True) + bulles(2, 1310, n=2), 2) is None


def test_modele_retrouve_les_niveaux():
    rng = np.random.default_rng(0)
    niveaux = np.repeat(CLOGGING_LEVELS, 50)
    x = niveaux / 300 + rng.normal(0, 0.01, len(niveaux))
    m = ModeleEcart.apprendre(x, niveaux)
    assert np.abs(m.taux(np.array(CLOGGING_LEVELS) / 300) - CLOGGING_LEVELS).max() < 3
    assert m.probabilites([5.0]).sum() == pytest.approx(1)  # très loin de tout : pas de division par zéro


def test_programme_une_reference_puis_tous_les_niveaux_de_la_meme_conduite():
    suite = list(islice(spr.programme(np.random.default_rng(0)), 12))
    for conduite in (suite[:6], suite[6:]):
        nouvelle, reference, niveau, propre = conduite[0]
        assert (nouvelle, reference, niveau) == (True, True, 0)
        assert sorted(e[2] for e in conduite[1:]) == CLOGGING_LEVELS
        for nouvelle, reference, _, inst in conduite[1:]:
            assert not nouvelle and not reference
            differents = {c for c in vars(propre) if getattr(inst, c) != getattr(propre, c)}
            assert differents == set(sp.CONDITIONS)
    assert suite[0][3].diametre != suite[6][3].diametre


def test_ancien_simulateur_sans_conduite(monkeypatch):
    monkeypatch.setattr(spr, "SIMULATEUR", "ancien")
    assert [e[2] for e in islice(spr.programme(), 5)] == CLOGGING_LEVELS
    assert all(e[:2] == (False, False) and e[3] is None for e in islice(spr.programme(), 7))
