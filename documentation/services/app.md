# App (Dashboard)

## Description générale

Dashboard **Streamlit** de visualisation temps réel : signal de la dernière bulle, spectrogramme,
progression de la génération de données et prédictions du modèle comparées au label réel.

## Structure du service

| Fichier | Rôle |
|---|---|
| `main.py` | Interface Streamlit et boucle de rafraîchissement |
| `utils.py` | Connexions (`@st.cache_resource`) et lecture de la dernière bulle |
| `Dockerfile` | `python:3.12-slim` + package `common` |
| `requirements.txt` | `streamlit`, `streamlit-autorefresh`, `pandas`, `psycopg2-binary`, `pymongo`, `minio`, `Pillow`, `python-dotenv`, `requests` |

Imports partagés : `common.config` (`MongoConfig`, `MinIOConfig`, `MODEL_FILENAME`).

## Composants de l'interface

- **Tant qu'il n'y a pas de modèle** (génération, entraînement, ou entraînement jamais lancé) :
  deux barres de progression, lues dans les fichiers JSON de `models/`, rafraîchies toutes les 2 s.
- **Ensuite** : signal, FFT et spectrogramme de la dernière bulle, label réel, prédiction et
  taux estimé sur l'enregistrement en cours, avec sa marge d'erreur. Sans référence propre pour la
  conduite, la page l'écrit.
  La page se rafraîchit alors toutes les secondes.

## Flux de données

- **Entrée** : MongoDB (dernière bulle), MinIO (spectrogramme), et l'API Inference pour la
  prédiction, toujours demandée à elle (elle garde ses réponses).
- **Sortie** : interface web (aucune écriture en base).

## Lancement

```bash
docker compose up -d --build app
# puis ouvrir http://localhost:8501
```

## Dépendances / port

Dépend de `timescale_db` (`service_healthy`), `mongo_db` (`service_started`) et `minio-db`
(`service_healthy`). Port **8501** exposé sur l'hôte.
