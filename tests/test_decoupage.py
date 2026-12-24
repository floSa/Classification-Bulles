# Entraînement et validation ne doivent jamais partager un enregistrement
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services', 'training'))

from decoupage import split_by_recording


def test_aucun_enregistrement_des_deux_cotes():
    samples = [{"label": 20 * (r % 5), "recording": r} for r in range(50) for _ in range(8)]
    train, val = split_by_recording(samples, 0.2)
    assert sorted(train + val) == list(range(len(samples)))
    assert not {samples[i]["recording"] for i in train} & {samples[i]["recording"] for i in val}
    # Chaque niveau garde 2 enregistrements sur 10 en validation
    for label in (0, 20, 40, 60, 80):
        assert len({samples[i]["recording"] for i in val if samples[i]["label"] == label}) == 2


def test_anciennes_bulles_sans_enregistrement_regroupees_par_minute():
    t0 = datetime(2026, 1, 1)
    samples = [{"label": 0, "timestamp": t0 + timedelta(seconds=10 * i)} for i in range(60)]
    train, val = split_by_recording(samples, 0.2)
    assert len(val) == 12
    assert not {i // 6 for i in train} & {i // 6 for i in val}


def test_validation_jamais_vide_avec_peu_d_enregistrements():
    samples = [{"label": 20 * (r % 5), "recording": r} for r in range(10)]
    train, val = split_by_recording(samples, 0.2)
    assert len(train) == len(val) == 5


def test_une_conduite_reste_d_un_seul_cote():
    samples = [{"label": 20 * n, "recording": 10 * c + n, "conduite": c} for c in range(20) for n in range(5)]
    train, val = split_by_recording(samples, 0.2)
    assert len({samples[i]["conduite"] for i in val}) == 4
    assert not {samples[i]["conduite"] for i in train} & {samples[i]["conduite"] for i in val}
