# Inference

## Description générale

Moteur de décision temps réel. Le service expose une **API REST FastAPI**, prédit
le niveau de bouchage d'une bulle à la demande et
recharge le modèle à chaud quand Training en produit un nouveau. Service **GPU**.

## Structure du service

| Fichier | Rôle |
|---|---|
| `main.py` | Application FastAPI, watcher de modèle |
| `conduite.py` | Estimation par comparaison avec la conduite propre |
| `utils.py` | `load_model()`, `preprocess_image()` |
| `Dockerfile` | `pytorch/pytorch:2.1.0-cuda12.1-cudnn8-runtime` ; `uvicorn main:app --host 0.0.0.0 --port 8000` |
| `requirements.txt` | `fastapi`, `uvicorn[standard]`, `torch==2.1.0`, `torchvision==0.16.0`, `pymongo`, `minio`, `Pillow`, `numpy`, `python-dotenv`, `psycopg2-binary` |

## API / interface

| Méthode | Route | Rôle |
|---|---|---|
| `GET` | `/health` | État du service et du modèle (`model_loaded`, `device`) |
| `GET` | `/predict/{bubble_id}` | Prédiction à la demande pour un document MongoDB |

`/predict/{bubble_id}` écrit la prédiction dans MongoDB avec l'empreinte du modèle. Au prochain
appel, elle est relue telle quelle, ou recalculée si le modèle a changé. Le dashboard passe
toujours par l'API.

Refus : **400** (identifiant invalide, ou spectrogramme pas encore prêt), **404** (bulle inconnue),
**409** (bulle d'un autre simulateur que celui du modèle), **503** (pas encore de modèle).

La réponse contient la classe, mais aussi `rate`, le taux moyen selon les probabilités, et
`recording_rate`, ce taux moyenné sur les `recording_bubbles` bulles du même enregistrement déjà
prédites au moment du calcul (la valeur est gardée avec la prédiction).

### Estimation par conduite

| Champ | Contenu |
|---|---|
| `pipe` | Identifiant de la conduite |
| `pipe_rate` | Taux de bouchage estimé pour l'enregistrement |
| `margin` | Erreur moyenne, en points, sur des conduites simulées jamais apprises et des enregistrements entiers |
| `method` | `ecart` : comparé à la conduite propre. `sans_reference` : réseau d'images seul. `reference` : écoute de référence, rien à estimer |
| `note` | La même chose en clair |

Il faut 5 bulles dans la référence et 5 dans l'enregistrement. Le calcul est refait à chaque appel :
la référence ou des bulles peuvent arriver après la première prédiction.

## Rechargement à chaud

Un watcher surveille toutes les 5 s le `mtime` de `models/bubble_classifier_physique.pth` (ou
`bubble_classifier.pth` avec `SIMULATEUR=ancien`) et recharge le modèle sans redémarrer le
conteneur — utile quand Inference démarre avant la fin du Training.

## Flux de données

- **Entrée** : images MinIO + métadonnées MongoDB ; modèle `models/bubble_classifier_physique.pth`.
- **Sortie** : champ `prediction` des documents `bubbles` (MongoDB) ; réponses HTTP.

## Lancement

```bash
docker compose up -d inference
curl http://localhost:8000/health
docker compose logs -f inference
```

## Dépendances / port

Dépend de `mongo_db` (`service_started`) et `minio-db` (`service_healthy`). Réservation GPU
NVIDIA, `shm_size: 2gb`. Port **8000** exposé sur l'hôte.
