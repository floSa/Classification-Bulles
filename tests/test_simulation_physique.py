# Simulateur physique : formules, reproductibilité, absence de fuite du bouchage
import inspect
import os
import sys
from dataclasses import replace
from datetime import datetime, timezone

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services'))

from common import simulation_physique as sp
from common.config import CLOGGING_LEVELS, DECIMATE_FACTOR, SAMPLE_RATE
from common.signal_processing import enregistrement, lignes_audio

# Aucune dispersion, aucun bruit, aucune résonance : la physique seule
IDEALE = sp.Installation(
    diametre=4e-3, tension=0.0728, pression=sp.P_ATM, cadence_ref=1.0, alimentation=0.0,
    forme_depot=0.5, dispersion_rayon=0.0, irregularite=0.0, amortissement=1.0,
    gain=0.5, bruit=1e-6, pente_bruit=0.0, modes=())


def frequence_dominante(signal):
    spectre = np.abs(np.fft.rfft(signal))
    return np.fft.rfftfreq(len(signal), 1 / SAMPLE_RATE)[spectre.argmax()]


def test_minnaert_retrouve_la_valeur_connue():
    # Air dans l'eau à 1 atm : fréquence x rayon = 3,26 m/s
    assert sp.frequence_minnaert(1e-3, sp.P_ATM) * 1e-3 == pytest.approx(3.26, rel=0.01)


@pytest.mark.parametrize("bouchage", CLOGGING_LEVELS)
def test_le_son_suit_la_formule(bouchage):
    signal = sp.generer(bouchage, 5, SAMPLE_RATE, np.random.default_rng(0), IDEALE)
    r, _ = sp.rayon_et_cadence(bouchage, IDEALE)
    assert frequence_dominante(signal) == pytest.approx(sp.frequence_minnaert(r, sp.P_ATM), rel=0.02)


def test_le_bouchage_monte_la_frequence_selon_tate():
    r0, c0 = sp.rayon_et_cadence(0, IDEALE)
    r80, c80 = sp.rayon_et_cadence(80, IDEALE)
    assert r0 / r80 == pytest.approx(0.2 ** (-1 / 6))
    assert c80 / c0 == pytest.approx(0.2 ** -0.5)  # débit imposé
    _, c80_libre = sp.rayon_et_cadence(80, replace(IDEALE, alimentation=1.0))
    assert c80_libre / c0 == pytest.approx(0.2 ** 0.5)  # débit proportionnel à la section


def test_reproductible_a_graine_fixee():
    a, b, c = (enregistrement(40, 2, np.random.default_rng(g)) for g in (7, 7, 8))
    np.testing.assert_array_equal(a, b)
    assert not np.array_equal(a, c)


def test_le_tirage_de_l_installation_ignore_le_bouchage():
    assert list(inspect.signature(sp.tirer_installation).parameters) == ["rng"]


def test_bruit_seul_identique_pour_tous_les_bouchages():
    """Même graine, aucune bulle : l'enregistrement est le même quel que soit le bouchage."""
    muette = replace(sp.tirer_installation(np.random.default_rng(3)), cadence_ref=1e-9)
    signaux = [sp.generer(b, 1, SAMPLE_RATE, np.random.default_rng(1), muette) for b in CLOGGING_LEVELS]
    for s in signaux[1:]:
        np.testing.assert_array_equal(s, signaux[0])


def test_rien_au_dessus_de_la_limite_de_decimation():
    signal = sp.generer(80, 5, SAMPLE_RATE, np.random.default_rng(0), replace(IDEALE, bruit=0.05))
    spectre = np.abs(np.fft.rfft(signal)) ** 2
    haut = np.fft.rfftfreq(len(signal), 1 / SAMPLE_RATE) > SAMPLE_RATE / DECIMATE_FACTOR / 2
    assert spectre[haut].sum() < 1e-6 * spectre.sum()


def test_signal_borne():
    for graine in range(10):
        s = enregistrement(80, 2, np.random.default_rng(graine))
        assert np.abs(s).max() <= 1 and np.isfinite(s).all()


def test_ancien_simulateur_disponible(monkeypatch):
    import common.signal_processing as spr
    monkeypatch.setattr(spr, "SIMULATEUR", "ancien")
    monkeypatch.setattr(spr, "generer", None)  # ne doit pas être appelé
    assert len(enregistrement(0, 2, np.random.default_rng(0))) == pytest.approx(
        2 * SAMPLE_RATE / DECIMATE_FACTOR, abs=2)


def test_lignes_audio_portent_un_seul_enregistrement():
    debut = datetime(2026, 1, 1, tzinfo=timezone.utc)
    lignes = lignes_audio(np.zeros(5, dtype=np.float32), debut, 40)
    assert {l[3] for l in lignes} == {int(debut.timestamp())}
    assert lignes[0][0] == debut and {l[2] for l in lignes} == {40}
