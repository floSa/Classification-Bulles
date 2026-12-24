# Le modèle ne doit apparaître qu'une fois l'entraînement fini (à lancer dans l'image training)
import importlib.util
import json
import os
import sys

import pytest

torch = pytest.importorskip("torch")

RACINE = os.path.join(os.path.dirname(__file__), '..', 'services')


@pytest.fixture
def entrainement(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "path", [os.path.join(RACINE, 'training'), RACINE] + sys.path)
    monkeypatch.delitem(sys.modules, "utils", raising=False)
    spec = importlib.util.spec_from_file_location("training_main", os.path.join(RACINE, 'training', 'main.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)

    class FauxJeu(torch.utils.data.Dataset):
        samples = [{"label": 20 * (r % 5), "recording": r} for r in range(20) for _ in range(2)]

        def __init__(self, transform=None):
            pass

        def __len__(self):
            return len(self.samples)

        def __getitem__(self, i):
            return torch.zeros(3, 32, 32), torch.tensor(self.samples[i]["label"] // 20)

    reseau = m.models.mobilenet_v2
    monkeypatch.setattr(m.models, "mobilenet_v2", lambda weights=None: reseau(weights=None))
    monkeypatch.setattr(m, "BubbleDataset", FauxJeu)
    monkeypatch.setattr(m, "EPOCHS", 2)
    monkeypatch.setattr(m, "MODELS_DIR", str(tmp_path))
    monkeypatch.setattr(m, "get_mongo_collection", lambda: type("Vide", (), {"find": lambda *_: []})())
    monkeypatch.setattr(m, "PROGRESS_FILE", str(tmp_path / "progression.json"))
    return m


def test_modele_publie_seulement_a_la_fin(entrainement, monkeypatch, tmp_path):
    final = tmp_path / entrainement.MODEL_FILENAME
    vus = []
    evaluer = entrainement.evaluate
    monkeypatch.setattr(entrainement, "evaluate",
                        lambda *a: (vus.append(final.exists()), evaluer(*a))[1])

    assert entrainement.train_model()
    assert vus == [False, False]
    marges = json.loads((tmp_path / entrainement.REFERENCE_FILENAME).read_text())
    assert marges["ecarts"] is None and 0 <= marges["marge_sans_reference"] <= 80
    assert final.exists() and not list(tmp_path.glob("*.partiel"))


def test_entrainement_interrompu_ne_publie_rien(entrainement, monkeypatch, tmp_path):
    def coupe(*_):
        raise KeyboardInterrupt

    monkeypatch.setattr(entrainement, "evaluate", coupe)
    with pytest.raises(KeyboardInterrupt):
        entrainement.train_model()
    assert not (tmp_path / entrainement.MODEL_FILENAME).exists()
