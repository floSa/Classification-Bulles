# Une base injoignable ne doit pas passer pour une base vide (l'historique serait regénéré)
import importlib.util
import os
import sys

import pytest

RACINE = os.path.join(os.path.dirname(__file__), '..', 'services')
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.join(RACINE, 'acquisition'))

spec = importlib.util.spec_from_file_location(
    'acquisition_main', os.path.join(RACINE, 'acquisition', 'main.py'))
acquisition_main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acquisition_main)


def test_base_injoignable_n_est_pas_une_base_vide(monkeypatch):
    def refuse(**_):
        raise ConnectionError("base coupée")

    monkeypatch.setattr(acquisition_main, 'get_timescale_connection', refuse)
    with pytest.raises(ConnectionError):
        acquisition_main.check_data_exists()
