# Architecture — The Bubble Project

## 1. Vue d'ensemble

Le projet est un pipeline **micro-services** qui simule une usine, génère des signaux
acoustiques de bulles pour **5 niveaux de bouchage** (0/20/40/60/80 %), les stocke, les
transforme en spectrogrammes, entraîne un classifieur **MobileNetV2** et affiche les
prédictions en temps réel dans un dashboard Streamlit. L'ensemble tourne sous **Docker
Compose** avec **10 services** (4 d'infrastructure, 6 applicatifs) sur un unique réseau
bridge.

Le flux principal est linéaire : **Acquisition → TimescaleDB → Extraction → MongoDB →
Transformation → MinIO → Training / Inference → MongoDB → Dashboard**.

---

## 2. Services / Composants

Les valeurs (images, ports) sont lues dans [docker-compose.yml](../docker-compose.yml) et
[.env.example](../.env.example). Les ports hôte des stores viennent des variables `.env`
(défauts ci-dessous).

| Service | Image / Build | Port interne | Port hôte | Rôle |
|---|---|---|---|---|
| `timescale_db` | `timescale/timescaledb:latest-pg14` | `5432` | `5433` | Séries temporelles (audio brut décimé) |
| `mongo_db` | `mongo:8` | `27017` | `27018` | Feature store (événements + prédictions) |
| `minio-db` | `pgsty/silo:RELEASE.2026-08-06T00-00-00Z` | `9000` / `9001` | `9000` / `9001` | Data lake objet (spectrogrammes PNG) |
| `minio_init` | `pgsty/silo:RELEASE.2026-08-06T00-00-00Z` | — | — | Crée et rend public le bucket `spectrograms`, puis s'arrête |
| `acquisition` | `services/acquisition/Dockerfile` (python:3.12-slim) | — | — | Génère les signaux et alimente TimescaleDB |
| `extraction` | `services/extraction/Dockerfile` (python:3.12-slim) | — | — | Détecte les bursts et écrit les événements dans MongoDB |
| `transformation` | `services/transformation/Dockerfile` (python:3.12-slim) | — | — | Audio → spectrogramme PNG 224×224 → MinIO |
| `training` | `services/training/Dockerfile` (pytorch:2.1.0-cuda12.1) | — | — | Entraîne MobileNetV2 sur GPU (profil `training`) |
| `inference` | `services/inference/Dockerfile` (pytorch:2.1.0-cuda12.1) | `8000` | `8000` | API FastAPI, prédiction à la demande |
| `app` | `services/app/Dockerfile` (python:3.12-slim) | `8501` | `8501` | Dashboard Streamlit temps réel |

Fiches détaillées des services applicatifs : [services/](services/). Détail des stores :
[STORAGE.md](../STORAGE.md).

---

## 3. Stack technologique

Versions lues dans les `Dockerfile` et `requirements.txt`. Les dépendances Python sont
bornées dans les `requirements.txt`.

| Couche | Technologie | Version |
|---|---|---|
| Séries temporelles | TimescaleDB (PostgreSQL 14) | `latest-pg14` |
| Document store | MongoDB | `8` |
| Object storage | Silo (suite de MinIO) | `RELEASE.2026-08-06T00-00-00Z` |
| Runtime services CPU | Python | 3.12-slim |
| Framework ML | PyTorch (image CUDA) | 2.1.0 / CUDA 12.1 / cuDNN 8 (image) ; `torch==2.1.0` (requirements) |
| Vision | torchvision | `0.16.0` |
| API d'inférence | FastAPI + Uvicorn | borné |
| Dashboard | Streamlit | borné |
| Traitement du signal | NumPy, SciPy | borné |
| Orchestration | Docker Compose | fichier sans clé `version` (schéma Compose récent) |

---

## 4. Flux de bout en bout

1. **Acquisition** génère l'audio (44 100 Hz), décime x11 (~4009 Hz) et insère
   `(time, amplitude, label, recording)` dans TimescaleDB (`audio_data`). La table `recordings` note
   la conduite de chaque enregistrement, et s'il est sa référence propre.
2. **Extraction** lit TimescaleDB par blocs de **1,0 s**, détecte les pics
   (`scipy.signal.find_peaks`, seuil `0.3`), découpe des snippets de **0,2 s** et les écrit
   dans MongoDB (`bubbles`, `processed=false`).
3. **Transformation** lit les bulles non traitées, calcule un spectrogramme
   (`nperseg=256`, `noverlap=128`), le convertit en PNG 224×224 (LANCZOS), l'envoie sur
   MinIO (bucket `spectrograms`), note la fréquence de la bulle et passe le document à
   `processed=true`.
4. **Training** (profil `training`) charge les images depuis MinIO, entraîne MobileNetV2 et
   écrit `models/bubble_classifier_physique.pth`. Il apprend aussi l'écart de fréquence entre une
   conduite bouchée et la même conduite propre (fichier `.json` à côté).
5. **Inference** charge le modèle et répond à `/predict/{bubble_id}`, avec une estimation par
   conduite et sa marge d'erreur ; la `prediction` est
   écrite dans le document pour ne pas être recalculée.
6. **Dashboard** lit MongoDB (dernière bulle) et MinIO (spectrogramme), et demande la
   prédiction à l'API. Avant qu'un modèle existe, il affiche la progression lue dans `models/`.

```mermaid
flowchart TD
  subgraph Infra
    ts[(TimescaleDB)]
    mg[(MongoDB)]
    mo[(MinIO)]
    md[/models volume/]
  end
  subgraph Applicatif
    acq[acquisition]
    ext[extraction]
    trf[transformation]
    trn[training]
    inf[inference]
    app[app dashboard]
  end
  acq -->|audio float32| ts
  ts -->|lecture batch 1s| ext
  ext -->|snippets + labels| mg
  mg -->|non traités| trf
  trf -->|PNG 224x224| mo
  trf -->|update status| mg
  mg -->|labels| trn
  mo -->|images| trn
  trn -->|.pth + .json| md
  md -->|load model| inf
  mo -->|images| inf
  inf -->|predictions| mg
  mg -->|events + preds| app
  mo -->|spectrogrammes| app
  app -->|/predict| inf
  md -->|progression| app
```

Le **package `common`** ([services/common/](../services/common/)) est importé par tous les
services applicatifs : constantes de traitement, simulateurs, comparaison à la référence,
classes de config DB et fonctions de connexion avec retry.

---

## 5. Réseaux & volumes

| Réseau | Services | Rôle |
|---|---|---|
| `bubble_net` (bridge) | tous | Réseau interne unique ; les services se joignent par nom DNS Docker (`timescale_db`, `mongo_db`, `minio-db`) |

| Volume | Monté par | Contenu |
|---|---|---|
| `timescale_data` | `timescale_db` | `/var/lib/postgresql/data` |
| `mongo_data` | `mongo_db` | `/data/db` |
| `minio_data` | `minio-db` | `/data` (objets) |
| `torch_cache` | `training` | `/cache/torch` : poids préentraînés de MobileNetV2 |
| `./models` (bind) | `acquisition`, `training`, `inference`, `app` | `/app/models` : modèle `.pth`, son fichier `.json`, fichiers de progression |

---

## 6. Décisions d'architecture

- **Stockage polyglotte** : TimescaleDB **plutôt qu'**une seule base généraliste, **parce
  que** l'ingestion massive horodatée et la politique de rétention 24 h sont natives ;
  MongoDB pour la souplesse de schéma des événements ; MinIO pour les binaires PNG que les
  bases relationnelles gèrent mal. *Limite* : trois stores à opérer au lieu d'un.
- **MongoDB comme file d'attente** : polling des documents `processed=false` **plutôt qu'**un broker (RabbitMQ/Kafka), **parce que** cela évite un composant de
  plus pour un pipeline mono-instance. *Limite* : latence liée à l'intervalle de polling,
  pas de garantie de livraison exactly-once.
- **Décimation x11 à l'acquisition** : ~4009 Hz stocké **plutôt que** 44 100 Hz, **parce
  que** Nyquist à 2000 Hz couvre presque toutes les bulles simulées et divise le volume par 11.
  *Limite* : perte des composantes hautes fréquences (non pertinentes ici).
- **MobileNetV2 pré-entraîné** : transfer learning **plutôt qu'**un CNN entraîné de zéro,
  **parce que** le jeu est petit et la convergence plus rapide. *Limite* : biais des poids
  ImageNet sur des spectrogrammes, hors distribution naturelle.
- **Simulation par la physique** : le son découle de la taille des bulles **plutôt que** de
  réglages par niveau, **parce que** ces réglages trahissaient la réponse (voir
  [simulation.md](simulation.md)). *Limite* : la scène simulée est une hypothèse, et le score baisse.
- **Référence propre par conduite** : un écart de fréquence **plutôt qu'**un réseau qui compare deux
  images, **parce que** la fréquence dépend d'abord de la conduite. *Limite* : une référence prise
  sur une conduite déjà bouchée fait sous-estimer le bouchage.
- **GPU réservé à Training et Inference** : réservation `nvidia` **plutôt que** CPU,
  **parce que** l'entraînement et l'inférence CNN en profitent ; les autres services restent
  en `python:3.12-slim`. *Limite* : nécessite les drivers NVIDIA (WSL) côté hôte.

---

## 7. Sécurité (récapitulatif)

Détail complet : [SECURITY.md](SECURITY.md).

| Durcissement | État |
|---|---|
| Secrets dans `.env` non versionné (`.gitignore`) | ✅ |
| Bucket `spectrograms` en accès anonyme public | ❌ (ouvert par conception démo) |
| Isolation réseau `bubble_net` (stores non exposés sauf ports mappés) | ✅ ports de dev mappés sur l'hôte |
| Conteneurs non-root | ❌ (images par défaut) |

---

## 8. Limites connues & pistes

Reprises de [audit.md](../audit.md).

| Aspect | Limitation / État | Recommandation |
|---|---|---|
| Observabilité | Non implémentée | Prometheus + Grafana |
| Gestion des secrets | Mots de passe en clair dans `.env` | Coffre (Vault) en production |
| CI/CD | Aucun | GitHub Actions |
| File de messages | Polling MongoDB | RabbitMQ / Kafka |
| Model registry | Aucun (fichier `.pth` sur volume) | MLflow |
| Dépendances Python | Bornées, sauf les indirectes | Lockfile |
