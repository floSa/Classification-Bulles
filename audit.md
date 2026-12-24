# 🔍 Audit du Projet "The Bubble Project"

**Version** : Architecture v2.2 (simulation physique + conduite de référence)

Mis à jour le 24 décembre 2026

## ✅ Problèmes Résolus (mai à décembre 2026)

### 1. Le signal simulé donnait la réponse
*   **Avant mai 2026** : un point fixe par niveau (fréquence, cadence, bruit). Chaque mesure seule séparait les 5 niveaux.
*   **De mai à décembre 2026** : des distributions gaussiennes par niveau. Les bulles se chevauchaient, mais le **bruit de fond dépendait encore du bouchage** : l'écouter sans aucune bulle suffisait à trouver le niveau d'un enregistrement (100 %). Ce simulateur reste disponible avec `SIMULATEUR=ancien`.
*   **Aujourd'hui** (`SIMULATEUR=physique`, par défaut) : du gaz sort d'un orifice qui se bouche, et le son découle de la taille des bulles. Le bruit seul ne dit plus rien (19,8 %, hasard 20 %). La scène reste une hypothèse : voir [simulation.md](documentation/simulation.md).

### 2. Cache des prédictions
*   **Problème**: Le dashboard appelait l'API inference à chaque refresh (1 s), qui refaisait chaque fois le calcul.
*   **Solution**: L'API garde la prédiction dans MongoDB avec l'empreinte du modèle, et la refait si le modèle change. Le dashboard passe toujours par l'API.

### 3. Auto-reload du modèle dans l'inference
*   **Problème**: Le modèle était chargé une seule fois au boot. Si Inference démarrait avant la fin du Training, il restait en mode dégradé indéfiniment.
*   **Solution**: Watcher asynchrone qui surveille le `mtime` du `.pth` toutes les 5 s et recharge à chaud.

### 4. Bugs PyTorch / data augmentation
*   `torch.cuda.amp.GradScaler()` / `torch.cuda.amp.autocast()` → `torch.amp.autocast("cuda")`. `GradScaler` reste celui de `torch.cuda.amp` : `torch.amp.GradScaler` n'existe pas dans PyTorch 2.1.
*   Suppression de `RandomHorizontalFlip` sur les spectrogrammes : flip horizontal = inverser le temps, ce qui transforme une attaque exponentielle en queue exponentielle (signal physiquement impossible).
*   `BubbleDataset.__getitem__` retournait silencieusement `(zeros, label=0)` en cas d'erreur S3, polluant le training. Remplacé par un skip vers l'échantillon suivant.

### 5. Stabilité Flux Temps Réel (correctif antérieur)
*   Trou dans l'audio : l'extraction reprend à la première mesure qui suit.
*   Démarrage sans checkpoint : `NOW - 30s` au lieu de scanner l'historique.

### 6. Performance Dashboard (correctif antérieur)
*   `BATCH_DURATION` extraction : 10 s → 1 s.
*   Timeout API Inference : 5 s → 0.5 s.

### 7. Conduite inconnue
*   **Problème**: Une fréquence ne dit rien sans connaître l'orifice : deux conduites différentes donnent le même son à deux niveaux différents.
*   **Solution**: Chaque conduite est d'abord écoutée propre ; l'estimation porte sur l'écart à cette référence. Sans référence, l'application le dit et donne sa marge d'erreur.

---

## 📋 Table des Matières

1. [Résumé Exécutif](#résumé-exécutif)
2. [Architecture Globale](#architecture-globale)
3. [Analyse par Service](#analyse-par-service)
4. [Qualité du Code](#qualité-du-code)
5. [Points Forts](#-points-forts)
6. [Axes d'Amélioration](#️-axes-damélioration)

---

## Résumé Exécutif

Le **Bubble Project** est une architecture micro-services pour la **détection de taux de bouchage industriel** via l'analyse acoustique de bulles simulées.

| Critère | Évaluation | Commentaire |
|---------|------------|-------------|
| **Maturité** | ⭐⭐⭐⭐☆ | Services ML fonctionnels |
| **Architecture** | ⭐⭐⭐⭐⭐ | Package common centralisé |
| **Qualité Code** | ⭐⭐⭐⭐☆ | Code commun dans `common/` |
| **MLOps** | ⭐⭐⭐☆☆ | API Inference + GPU |
| **Production-Ready** | ⭐⭐⭐☆☆ | Tests unitaires présents |

---

## Architecture Globale

### Diagramme des Services

```mermaid
flowchart TB
    subgraph Infrastructure["🗄️ Infrastructure (Stockage)"]
        TS[(TimescaleDB<br/>Port 5433)]
        MG[(MongoDB<br/>Port 27018)]
        MO[(MinIO<br/>Port 9000/9001)]
    end
    
    subgraph Common["📦 Package Partagé"]
        CFG[config.py]
        DBC[db_connections.py]
        SIG[signal_processing.py]
        SIM[simulation_physique.py]
        REF[reference.py]
    end
    
    subgraph Services["⚙️ Services Applicatifs"]
        ACQ[Acquisition]
        EXT[Extraction]
        TRF[Transformation]
        TRN[Training<br/>GPU CUDA]
        INF[Inference<br/>API FastAPI<br/>Port 8000]
        APP[Dashboard<br/>Streamlit<br/>Port 8501]
    end
    
    Common -.->|import| ACQ
    Common -.->|import| EXT
    Common -.->|import| TRF
    Common -.->|import| TRN
    Common -.->|import| INF
    Common -.->|import| APP
    
    ACQ -->|"float32 audio"| TS
    TS -->|"lecture batch"| EXT
    EXT -->|"snippets + labels"| MG
    MG -->|"read unprocessed"| TRF
    TRF -->|"PNG 224x224"| MO
    TRF -->|"update status"| MG
    MO -->|"read images"| TRN
    MO -->|"read images"| INF
    TRN -->|"modèle (models/)"| INF
    APP -->|"demande une prédiction"| INF
    INF -->|"write predictions"| MG
    MG -->|"read events + preds"| APP
    MO -->|"display spectro"| APP
```

### Stack Technologique

| Couche | Technologie | Version |
|--------|-------------|---------|
| **Séries Temporelles** | TimescaleDB | latest-pg14 |
| **Document Store** | MongoDB | 8 |
| **Object Storage** | Silo (suite de MinIO) | 2026-08-06 |
| **ML Framework** | PyTorch | 2.1.0 + CUDA 12.1 |
| **API Inference** | FastAPI | via uvicorn |
| **Dashboard** | Streamlit | 1.69 |
| **Orchestration** | Docker Compose | sans clé `version` |

---

## Analyse par Service

### 1. Package Common (`services/common/`)

Centralise le code partagé entre tous les services.

| Module | Contenu |
|--------|---------|
| `config.py` | Constantes (SAMPLE_RATE, IMG_SIZE), `SIMULATEUR`, `LABEL_NOISE_RATE`, classes de config DB ; `BUBBLE_PARAMS` pour l'ancien simulateur seulement |
| `db_connections.py` | Fonctions de connexion avec retry et backoff |
| `simulation_physique.py` | Simulateur par défaut : du bouchage au son |
| `signal_processing.py` | `programme()` (ordre des écoutes), `enregistrement()`, `insert_batch()` ; `generate_signal()`, l'ancien simulateur |
| `reference.py` | Écart à la conduite propre |

---

### 2. Service Acquisition

**Fichiers** : `main.py`, `initial_population.py`, `realtime_stream.py`, `Dockerfile`, `requirements.txt`

**Fonctionnalités** :
- Génération de signaux audio simulés (5 niveaux de bouchage)
- Insertion en batch dans TimescaleDB
- Utilisation du package `common` pour les constantes et connexions

---

### 3. Service Extraction

**Fichiers** : `main.py`, `Dockerfile`, `requirements.txt`

**Fonctionnalités** :
- Détection de bursts acoustiques dans le flux audio
- Découpage et extraction des snippets
- Stockage des événements dans MongoDB

---

### 4. Service Transformation

**Fichiers** : `main.py`, `utils.py`, `Dockerfile`, `requirements.txt`

**Fonctionnalités** :
- Conversion audio → spectrogramme PNG (224×224)
- Upload vers MinIO avec backpressure (retry exponentiel)
- Mise à jour du statut dans MongoDB

---

### 5. Service Training

**Fichiers** : `main.py`, `utils.py`, `decoupage.py`, `ecart_conduite.py`, `poids.py`, `Dockerfile`, `requirements.txt`

**Fonctionnalités** :
- Entraînement MobileNetV2 sur GPU CUDA
- Image Docker `pytorch/pytorch:2.1.0-cuda12.1-cudnn8-runtime`
- API PyTorch 2.x (`torch.amp.autocast("cuda")`)
- Dataset personnalisé `BubbleDataset` avec transforms
- Validation sur des conduites entières mises de côté
- Modèle d'écart à la conduite propre

---

### 6. Service Inference

**Fichiers** : `main.py`, `conduite.py`, `utils.py`, `Dockerfile`, `requirements.txt`

API REST pour les prédictions en temps réel.

| Endpoint | Description |
|----------|-------------|
| `GET /health` | État du service et du modèle |
| `GET /predict/{bubble_id}` | Prédiction on-demand |

**Fonctionnalités** :
- Chargement du modèle au démarrage, puis à chaque changement du fichier
- Prédiction à la demande, mise en cache dans MongoDB
- Support GPU CUDA

---

### 7. Service App (Dashboard)

**Fichiers** : `main.py`, `utils.py`, `Dockerfile`, `requirements.txt`

**Fonctionnalités** :
- Signal et FFT de la dernière bulle détectée
- Affichage des spectrogrammes depuis MinIO
- Prédiction à côté du label réel, estimation par conduite avec sa marge d'erreur

---

## Qualité du Code

| Métrique | État |
|----------|------|
| **Duplication** | ⚠️ `_noisy_label` écrit deux fois dans `acquisition/` |
| **Package partagé** | ✅ `common/` |
| **Tests unitaires** | ✅ dossier `tests/` |
| **Services ML** | ✅ Fonctionnels |
| **API REST** | ✅ FastAPI |

---

## ✅ Points Forts

1. **Package Common** : Code centralisé, maintenance simplifiée
2. **API Inference** : FastAPI + watcher de modèle + cache MongoDB des prédictions
3. **GPU Support** : Training et Inference optimisés CUDA
4. **Backpressure** : Retry exponentiel sur MinIO
5. **Tests** : Couverture des fonctions critiques de signal et de spectrogramme
6. **Signal fondé sur des lois physiques** : formules sourcées, hypothèses écrites. Aucune vraie donnée ne l'a confirmé

---

## ⚠️ Axes d'Amélioration

| Aspect | État Actuel | Recommandation |
|--------|-------------|----------------|
| Observabilité | Non implémentée | Prometheus + Grafana |
| Sécurité | Mots de passe en .env | HashiCorp Vault |
| CI/CD | Aucun | GitHub Actions |
| Message Queue | Polling DB | RabbitMQ/Kafka |
| Model Registry | Aucun | MLflow |

---

## Structure du Projet

```
Classification-Bulles/
├── .env                          # Variables d'environnement (NON versionné)
├── .env.example                  # Template (versionné)
├── docker-compose.yml            # Orchestration 10 services (4 infra + 6 apps)
├── README.md                     # Documentation principale
├── STORAGE.md                    # Documentation stockage
├── audit.md                      # [CE FICHIER]
├── requirements-dev.txt          # Dépendances tests
├── documentation/                # Architecture, simulation, sécurité, fiches
├── models/                       # Modèles entraînés (volume)
├── tests/                        # Tests unitaires
├── init-scripts/
│   └── timescale_init.sql
└── services/
    ├── common/                   # Package partagé
    │   ├── __init__.py
    │   ├── config.py
    │   ├── db_connections.py
    │   ├── signal_processing.py
    │   ├── simulation_physique.py
    │   └── reference.py
    ├── acquisition/              # Générateur de signaux
    ├── extraction/               # Détection de pics
    ├── transformation/           # Spectrogrammes
    ├── training/                 # Entraînement ML (GPU)
    ├── inference/                # API FastAPI
    └── app/                      # Dashboard Streamlit
```
