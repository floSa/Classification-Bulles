# Reprise de l'historique après une coupure de la base
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

RACINE = os.path.join(os.path.dirname(__file__), '..', 'services')
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.join(RACINE, 'acquisition'))

import initial_population as ip


class FausseBase:
    """Garde les lignes insérées ; refuse les lots au-delà de `lots_max`."""

    def __init__(self, lots_max):
        self.lignes, self.lots, self.lots_max = [], 0, lots_max

    def insert(self, _conn, lot):
        if self.lots >= self.lots_max:
            return False
        self.lots += 1
        self.lignes += [l[0] for l in lot]
        return True

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, _sql, _valeurs=None):
        pass

    def fetchone(self):
        return (max(self.lignes, default=None),)

    def commit(self):
        pass

    def close(self):
        pass


@pytest.fixture
def base(tmp_path, monkeypatch):
    b = FausseBase(lots_max=2)
    monkeypatch.setattr(ip, "PROGRESS_DIR", str(tmp_path))
    monkeypatch.setattr(ip, "ACQ_FILE", str(tmp_path / "acq.json"))
    monkeypatch.setattr(ip, "TRAINING_FILE", str(tmp_path / "train.json"))
    monkeypatch.setattr(ip, "get_timescale_connection", lambda: b)
    monkeypatch.setattr(ip, "insert_batch", b.insert)
    return b


def test_un_historique_coupe_reprend_sans_trou_ni_doublon(base):
    with pytest.raises(RuntimeError):
        ip.run()
    assert ip.historique_interrompu()

    base.lots_max = 10**9
    debut_reprise = datetime.now(timezone.utc)
    ip.run(reprise=True)

    assert not ip.historique_interrompu()
    t = sorted(base.lignes)
    assert len(set(t)) == len(t)
    ecarts = max(b - a for a, b in zip(t, t[1:]))
    assert ecarts <= timedelta(seconds=2 * ip.DECIMATE_FACTOR / ip.SAMPLE_RATE)
    assert t[-1] - t[0] >= timedelta(minutes=59)
    # Depuis le début de la reprise : la génération dure plus d'une minute sur une machine chargée
    assert debut_reprise - t[-1] < timedelta(minutes=1)


def test_pas_de_reprise_sans_fichier_de_progression(base):
    assert not ip.historique_interrompu()
