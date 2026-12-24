# Une prédiction gardée dans MongoDB doit être refaite quand le modèle change (image inference)
import asyncio

from tests.test_simulateurs_separes import BULLE, FausseCollection, inference  # noqa: F401


def predire(m):
    return asyncio.run(m.predict_single(BULLE))


def test_prediction_refaite_seulement_si_le_modele_change(inference, monkeypatch):  # noqa: F811
    appels = []

    def faux_calcul(_cle, modele):
        appels.append(modele)
        return (0, 0.9, 5.0) if modele == "A" else (4, 0.8, 75.0)

    monkeypatch.setattr(inference, "predict_from_s3", faux_calcul)
    # Prédiction d'avant cette version : sans empreinte, donc à refaire
    inference.mongo_col = FausseCollection({
        "_id": 1, "s3_key": "x", "simulateur": "physique", "recording": 7,
        "prediction": {"class": 2, "confidence": 0.99}})

    inference.model, inference.model_version = "A", "aaa"
    assert predire(inference).predicted_label == "0%"
    assert predire(inference).rate == 5.0
    assert appels == ["A"]

    inference.model, inference.model_version = "B", "bbb"
    assert predire(inference).predicted_label == "80%"
    assert appels == ["A", "B"]
    assert inference.mongo_col.doc["prediction"]["model"] == "bbb"


def test_version_est_l_empreinte_du_fichier(inference, monkeypatch, tmp_path):  # noqa: F811
    import torch
    import utils

    reseau = utils.models.mobilenet_v2(weights=None)
    reseau.classifier[1] = torch.nn.Linear(reseau.last_channel, utils.NUM_CLASSES)
    monkeypatch.setattr(utils, "MODELS_DIR", str(tmp_path))
    versions = []
    for _ in range(2):
        torch.save(reseau.state_dict(), tmp_path / utils.MODEL_FILENAME)
        versions += [utils.load_model(torch.device("cpu"))[1] for _ in range(2)]
        torch.nn.init.zeros_(reseau.classifier[1].bias)
    assert versions[0] == versions[1] != versions[2] == versions[3]
