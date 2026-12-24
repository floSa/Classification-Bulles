# Transformation

## Description générale

Convertit les événements audio bruts en **spectrogrammes PNG 224×224** prêts pour le CNN,
et les envoie sur MinIO. Gère la surcharge de MinIO par un **retry à backoff exponentiel**.

## Structure du service

| Fichier | Rôle |
|---|---|
| `main.py` | Boucle de traitement des bulles non traitées, par lots de 50 |
| `utils.py` | `create_spectrogram_image`, `upload_to_minio`, décorateur `retry_with_backoff`, `compute_fft_for_storage` |
| `Dockerfile` | `python:3.12-slim` + package `common` |
| `requirements.txt` | `psycopg2-binary`, `numpy`, `scipy`, `Pillow`, `pymongo`, `minio`, `python-dotenv` |

Imports partagés : `common.config` (`IMG_SIZE`, `MinIOConfig`), `common.db_connections`,
`common.reference` (`frequence_bulle`).

## Pipeline (valeurs lues dans `utils.py`)

1. `scipy.signal.spectrogram(signal, fs, nperseg=256, noverlap=128)`.
2. Conversion en dB (`10·log10(Sxx + ε)`) puis normalisation min-max sur 0–255.
3. Flip vertical (basses fréquences en bas), image Pillow mode `L`.
4. Redimensionnement à `IMG_SIZE` = **(224, 224)** avec `Image.Resampling.LANCZOS`.
5. Encodage PNG en mémoire (`io.BytesIO`) et upload MinIO.

## Backpressure

`retry_with_backoff(max_attempts=3, initial_delay=1.0, max_delay=10.0)` : trois essais, séparés
de 1 s puis 2 s, pour absorber une surcharge de MinIO. Si le stockage reste en panne, la
bulle garde `processed=false` et repart à son retour. Une bulle qui échoue pour une autre raison
passe à `processed="error"` et n'est pas reprise.

## Flux de données

- **Entrée** : documents `bubbles` avec `processed=false` (MongoDB).
- **Sortie** : PNG dans le bucket `spectrograms` (MinIO), partitionné `AAAA/MM/JJ/bubble_<id>.png` ;
  document MongoDB enrichi (`processed=true`, `s3_bucket`, `s3_key`, `s3_url`, `processed_at`,
  `spectro_stats`, `fft_data`, et `frequence`, la fréquence dominante de la bulle au-dessus de
  250 Hz).

## Lancement

```bash
docker compose up -d transformation
docker compose logs -f transformation
```

## Dépendances / port

Dépend de `mongo_db` (`service_started`) et `minio-db` (`service_healthy`). Aucun port
exposé.
