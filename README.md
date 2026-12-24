# The Bubble Project

**Architecture micro-services pour la détection de bouchage industriel via analyse acoustique en temps réel.**

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-2.1.0%20CUDA%2012.1-EE4C2C?logo=pytorch&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-inference%20API-009688?logo=fastapi&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-dashboard-FF4B4B?logo=streamlit&logoColor=white)

Le projet simule une usine, génère des données de capteurs (audio), les traite et les
visualise via un dashboard Streamlit temps réel avec prédictions ML (MobileNetV2).

![Démo temps réel](demo.gif)

*Démo enregistrée avant l'ajout de l'estimation par conduite et de sa marge d'erreur.*

## Architecture

Pipeline de **10 services** (4 d'infrastructure, 6 applicatifs) orchestrés par Docker
Compose sur un réseau bridge unique.

Infrastructure :
1. **TimescaleDB** (port hôte 5433) : séries temporelles (audio brut).
2. **MongoDB** (port hôte 27018) : feature store (métadonnées + prédictions).
3. **MinIO** (ports 9000/9001) : data lake (spectrogrammes), servi par Silo, la suite de MinIO.
4. **MinIO Init** : création du bucket `spectrograms`.

Services applicatifs (Python) :
5. **Acquisition** : génère les signaux audio simulés (5 niveaux de bouchage).
6. **Extraction** : détecte les bursts acoustiques et découpe l'audio.
7. **Transformation** : convertit l'audio en spectrogramme PNG 224×224.
8. **Training** : entraîne un MobileNetV2 sur GPU (PyTorch).
9. **Inference** : API REST FastAPI pour les prédictions temps réel.
10. **App** : dashboard Streamlit de visualisation.

```mermaid
flowchart LR
  subgraph Infra
    ts[(TimescaleDB)]
    mg[(MongoDB)]
    mo[(MinIO)]
  end
  subgraph Traitement
    acq[Acquisition] -->|audio| ts
    ts -->|batch| ext[Extraction]
    ext -->|events| mg
    mg -->|non traités| trf[Transformation]
    trf -->|PNG 224x224| mo
    mo -->|images| trn[Training]
    trn -->|modèle| inf[Inference]
    mo -->|images| inf
    inf -->|predictions| mg
  end
  subgraph Visu
    app[Dashboard]
  end
  mg --> app
  mo --> app
  app -->|demande une prédiction| inf
```

> Détails : [documentation/architecture.md](documentation/architecture.md).

## Documentation

| Document | Contenu |
|---|---|
| [architecture.md](documentation/architecture.md) | Services, flux, décisions, réseaux et volumes |
| [simulation.md](documentation/simulation.md) | Modèle physique des bulles, sources, hypothèses, résultats |
| [SECURITY.md](documentation/SECURITY.md) | Secrets, isolation réseau, dépendances, risques |
| [STORAGE.md](STORAGE.md) | Stockage polyglotte (TimescaleDB, MongoDB, MinIO) |
| [services/](documentation/services/) | Une fiche par service applicatif |
| [audit.md](audit.md) | Audit technique et historique des correctifs |

## Démarrage

**Prérequis**

- Linux / WSL2 (Ubuntu recommandé), et un accès Internet au premier lancement (images, poids du modèle).
- Docker et Docker Compose. Sous WSL2 : [Docker Desktop](https://www.docker.com/products/docker-desktop/) avec l'intégration WSL2.
- 4 Go+ de RAM alloués à Docker.
- GPU NVIDIA + CUDA pour Training/Inference. Sans GPU, ces deux conteneurs ne démarrent pas ; le reste fonctionne, sans prédictions. Sous WSL2 : [drivers NVIDIA pour WSL](https://developer.nvidia.com/cuda/wsl) ; sous Linux, le NVIDIA Container Toolkit. L'image PyTorch pèse environ 7 Go.

**Lancement**

```bash
cp .env.example .env        # renseigner les identifiants
docker compose --profile training up -d --build   # toute la chaîne
```

La première construction peut prendre quelques minutes. Ensuite, comptez environ 40 minutes avant que
le modèle soit prêt : jusque-là, le dashboard n'affiche que des barres de progression.

`docker compose up -d --build`, sans le profil, ne lance pas l'entraînement : à réserver au cas où un
modèle est déjà dans `models/`. Sans GPU, lancer le reste de la chaîne (le dashboard reste alors sur
les barres de progression, faute de modèle) :

```bash
docker compose up -d --build timescale_db mongo_db minio-db minio_init acquisition extraction transformation app
```

**Accès**

| Service | URL | Note |
|---|---|---|
| Dashboard Streamlit | http://localhost:8501 | Interface principale |
| API Inference | http://localhost:8000/health | Sonde de vie |
| MinIO Console | http://localhost:9001 | User `minioadmin` / Pass `minioadmin` |
| MongoDB | `mongodb://root:password@localhost:27018/` | Compass |
| TimescaleDB | `postgres://postgres:password@localhost:5433/bubble_db` | psql |

## Configuration

Variables lues dans [.env.example](.env.example). Les identifiants des stores
(`TIMESCALE_*`, `MONGO_*`, `MINIO_*`) y sont définis avec leurs défauts de démo.

| Variable | Défaut | Effet |
|---|---|---|
| `SIMULATEUR` | `physique` | `physique` ou `ancien`. Chacun a son modèle et ses bulles, jamais mélangés. |
| `LABEL_NOISE_RATE` | `0.0` | Probabilité par enregistrement de stocker un mauvais label (capteur imparfait). 0.03–0.05 = réaliste. |
| `FORCE_CLEAN` | `false` | Si `true`, supprime le modèle du simulateur choisi quand l'acquisition démarre sur une base vide. Sans effet sur une base déjà remplie. |

## API / Endpoints

Service `inference` (voir [documentation/services/inference.md](documentation/services/inference.md)).

| Méthode | Route | Rôle |
|---|---|---|
| `GET` | `/health` | État du service et du modèle |
| `GET` | `/predict/{bubble_id}` | Prédiction pour une bulle (met en cache le résultat dans MongoDB) |

La prédiction se fait à la demande : le dashboard appelle l'API pour la dernière bulle affichée.

## Tests

```bash
uv run --no-project --python 3.12 --with-requirements requirements-dev.txt python -m pytest tests/ -v
```

PyTorch et Streamlit ne sont pas dans `requirements-dev.txt` : les tests qui en ont besoin sont sautés.

## Structure du projet

```text
Classification-Bulles/
├── docker-compose.yml        # orchestration des 10 services
├── .env.example              # template de configuration
├── README.md                 # ce fichier
├── STORAGE.md                # stockage polyglotte
├── audit.md                  # audit technique
├── requirements-dev.txt      # dépendances des tests
├── init-scripts/             # SQL d'initialisation TimescaleDB
├── models/                   # modèle entraîné (volume partagé)
├── tests/                    # tests unitaires
├── documentation/            # architecture, sécurité, fiches services
└── services/
    ├── common/               # package partagé (config, connexions, simulateurs, référence)
    ├── acquisition/          # génération de signaux
    ├── extraction/           # détection d'événements
    ├── transformation/       # spectrogrammes + upload MinIO
    ├── training/             # entraînement ML (GPU)
    ├── inference/            # API FastAPI (GPU)
    └── app/                  # dashboard Streamlit
```

## Simulation

L'audio est simulé : du gaz sort bulle par bulle d'un orifice qui se bouche. Le bouchage change la
taille des bulles et le débit ; la fréquence, le volume et la cadence en découlent. Le bruit de
fond, le gain du capteur, la conduite, la pression et la température sont tirés au hasard, sans lien
avec le bouchage.

Chaque conduite est d'abord écoutée propre : c'est sa référence. Le bouchage est ensuite estimé par
l'écart de fréquence avec elle. Sans référence, l'application le dit et donne une estimation moins sûre.

Formules, sources, hypothèses et résultats : [documentation/simulation.md](documentation/simulation.md).
Le premier simulateur reste disponible avec `SIMULATEUR=ancien`.

## Détails techniques

- **Package `common`** : code partagé entre services (connexions DB, config, traitement du signal).
- **Temps réel** : acquisition et extraction traitent par blocs de **1,0 s** ; l'inférence se fait à la demande, avec un timeout court.
- **Optimisation** : audio en `float32` (`REAL` en base), spectrogrammes 224×224, décimation x11.
- **Rétention** : 24 h sur l'audio brut (TimescaleDB). MongoDB et MinIO ne sont jamais purgés.
- **GPU** : Training et Inference utilisent CUDA via les images PyTorch officielles.
- **Backpressure** : retry exponentiel sur MinIO pour absorber la surcharge.

## Licences & composants

Licences des composants tiers réellement utilisés (images Docker et dépendances Python des
services). Une licence non vérifiée avec certitude est marquée « à confirmer ».

### Stores (images Docker)

| Composant | Rôle | Licence |
|---|---|---|
| TimescaleDB (`timescale/timescaledb:latest-pg14`) | Base séries temporelles (audio brut) | Apache 2.0 (core) / Timescale License – TSL (fonctions community) |
| PostgreSQL 14 (base de TimescaleDB) | Moteur SQL sous-jacent | PostgreSQL License (BSD-like) |
| MongoDB (`mongo:8`) | Feature store (métadonnées + prédictions) | SSPL v1 (Server Side Public License) |
| Silo, suite de MinIO (`pgsty/silo:RELEASE.2026-08-06T00-00-00Z`) | Data lake objet (spectrogrammes) | GNU AGPL v3 |
| MinIO Client `mc` (`pgsty/silo:RELEASE.2026-08-06T00-00-00Z`) | Init des buckets | GNU AGPL v3 |

### Bibliothèques Python majeures

| Composant | Rôle | Licence |
|---|---|---|
| PyTorch (`torch`) | Entraînement / inférence ML (GPU) | BSD 3-Clause |
| torchvision | Modèle MobileNetV2 + transforms | BSD 3-Clause |
| FastAPI | API REST d'inférence | MIT |
| Uvicorn | Serveur ASGI de l'API | BSD 3-Clause |
| Streamlit | Dashboard temps réel | Apache 2.0 |
| streamlit-autorefresh | Rafraîchissement auto du dashboard | à confirmer (probable MIT) |
| pandas | Manipulation de données (dashboard) | BSD 3-Clause |
| NumPy | Calcul numérique | BSD 3-Clause |
| SciPy | Traitement du signal (extraction/DSP) | BSD 3-Clause |
| Pillow | Génération/lecture des spectrogrammes PNG | MIT-CMU (HPND) |
| psycopg2-binary | Client PostgreSQL/TimescaleDB | LGPL v3 (avec exception OpenSSL) |
| pymongo | Client MongoDB | Apache 2.0 |
| minio (client Python) | Client S3/MinIO | Apache 2.0 |
| requests | Client HTTP (dashboard → API) | Apache 2.0 |
| python-dotenv | Chargement des variables d'environnement | BSD 3-Clause |
| pytest / pytest-cov | Tests unitaires (dev) | MIT |

### Poids du modèle

| Composant | Rôle | Licence |
|---|---|---|
| Poids pré-entraînés MobileNetV2 (torchvision, ImageNet) | Initialisation du modèle | à confirmer (conditions torchvision / ImageNet) |

### Code du projet

MIT — Copyright (c) 2026 floSa. À confirmer : pas de fichier `LICENSE` dans le dépôt.
