# Documentation du Stockage (Storage)

Le Bubble Project utilise une architecture de stockage **polyglotte** pour répondre aux différents besoins de performance et de structure des données.

---

## 1. TimescaleDB (Séries Temporelles)

**Rôle** : Stockage des signaux acoustiques bruts décimés.

| Aspect | Détail |
|--------|--------|
| **Image Docker** | `timescale/timescaledb:latest-pg14` |
| **Port** | 5433 (externe) → 5432 (interne) |
| **Base** | `bubble_db` |
| **Table** | `audio_data` (hypertable) |

### Structure de la Table
```sql
CREATE TABLE audio_data (
    time        TIMESTAMPTZ NOT NULL,
    amplitude   REAL        NOT NULL,
    label       INTEGER     NOT NULL,
    recording   BIGINT      -- enregistrement d'origine
);
```

La table `recordings (recording, simulateur, conduite, reference)` note d'où vient chaque enregistrement :
quel simulateur, quelle conduite, et si la conduite était propre (`reference`).

### Politique de Rétention
```sql
SELECT create_hypertable('audio_data', 'time', chunk_time_interval => INTERVAL '1 hour');
SELECT add_retention_policy('audio_data', INTERVAL '24 hours');
```

La rétention supprime des tranches entières. Une base créée avant le 24/12/2026 a des
tranches de 7 jours, donc garde jusqu'à 8 jours de données. Pour la corriger, une fois :

```sql
SELECT set_chunk_time_interval('audio_data', INTERVAL '1 hour');
```

Seule `audio_data` est purgée : la table `recordings`, MongoDB et MinIO grossissent tant que les
volumes existent.

---

## 2. MongoDB (Document / Métadonnées)

**Rôle** : Feature Store pour les événements acoustiques et les prédictions.

| Aspect | Détail |
|--------|--------|
| **Image Docker** | `mongo:8` |
| **Port** | 27018 (externe) → 27017 (interne) |
| **Database** | `bubble_project` |

### Collections

| Collection | Contenu |
|------------|---------|
| `bubbles` | Événements audio + spectrogrammes + prédictions |
| `state_checkpoints` | Curseurs de position pour reprise (Gap detection) |

### Document Type (bubbles)
```json
{
    "_id": ObjectId("..."),
    "timestamp": ISODate("2026-12-24T12:00:00Z"),
    "label": 40,
    "recording": 1798113600,
    "simulateur": "physique",
    "conduite": 1798113540,
    "reference": false,
    "amplitude_max": 0.65,
    "duration_sec": 0.2,
    "sample_rate": 4009,
    "raw_audio": [...],
    "processed": true,
    "s3_bucket": "spectrograms",
    "s3_key": "2026/12/24/bubble_xxx.png",
    "s3_url": "http://minio-db:9000/spectrograms/...",
    "processed_at": ISODate("..."),
    "spectro_stats": { "min_db": -98.2, "max_db": -21.5 },
    "fft_data": { "frequencies": [...], "magnitudes": [...], "max_freq": 2000 },
    "frequence": 1042.5,
    "prediction": {
        "class": 2,
        "label": 40,
        "confidence": 0.92,
        "predicted_at": ISODate("..."),
        "model": "3f9a1c0b7d2e",
        "rate": 38.4,
        "recording_rate": 41.0,
        "recording_bubbles": 12
    }
}
```

---

## 3. MinIO (Stockage d'Objets S3-Compatible)

**Rôle** : Data Lake pour les spectrogrammes PNG.

| Aspect | Détail |
|--------|--------|
| **Image Docker** | `pgsty/silo:RELEASE.2026-08-06T00-00-00Z` |
| **Port API** | 9000 |
| **Port Console** | 9001 |
| **Bucket** | `spectrograms` |

### Organisation des Fichiers
```
spectrograms/
├── 2026/
│   └── 01/
│       └── 21/
│           ├── bubble_64a1b2c3.png
│           ├── bubble_64a1b2c4.png
│           └── ...
```

### Accès Console
- **URL** : http://localhost:9001
- **User** : `minioadmin`
- **Password** : `minioadmin`

---

## Schéma des Interactions (v2)

```mermaid
graph LR
    subgraph Capteurs
        ACQ[Acquisition]
    end
    
    subgraph Stockage
        TS[(TimescaleDB<br/>Port 5433)]
        MG[(MongoDB<br/>Port 27018)]
        MO[(MinIO<br/>Port 9000)]
    end
    
    subgraph Traitement
        EXT[Extraction]
        TRF[Transformation]
        TRN[Training]
        INF[Inference]
    end
    
    subgraph Visualisation
        APP[Dashboard<br/>Port 8501]
    end
    
    ACQ -->|"audio float32"| TS
    TS -->|"lecture batch"| EXT
    EXT -->|"snippets + labels"| MG
    MG -->|"read unprocessed"| TRF
    TRF -->|"PNG 224×224"| MO
    TRF -->|"update status"| MG
    MG -->|"labels"| TRN
    MO -->|"read images"| TRN
    MO -->|"read images"| INF
    TRN -->|"save model"| MODELS[/models/]
    MODELS -->|"load model"| INF
    INF -->|"write predictions"| MG
    MG -->|"events + preds"| APP
    APP -->|"demande une prédiction"| INF
    MO -->|"spectrograms"| APP
```

---

## Volumes Docker

Persistance des données entre redémarrages :

| Volume | Service | Chemin Interne |
|--------|---------|----------------|
| `timescale_data` | timescale_db | `/var/lib/postgresql/data` |
| `mongo_data` | mongo_db | `/data/db` |
| `minio_data` | minio-db | `/data` |
| `torch_cache` | training | `/cache/torch` |
| `./models` | acquisition, training, inference, app | `/app/models` |

---

## Chaînes de Connexion

### TimescaleDB
```bash
psql "postgres://postgres:password@localhost:5433/bubble_db"
```

### MongoDB
```bash
mongosh "mongodb://root:password@localhost:27018/"
```

### MinIO (mc client)
```bash
mc alias set myminio http://localhost:9000 minioadmin minioadmin
mc ls myminio/spectrograms/
```
