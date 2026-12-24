# Training

## Description générale

Entraîne un classifieur **MobileNetV2** (transfer learning) sur les spectrogrammes stockés
dans MinIO et sauvegarde le meilleur modèle. Service **GPU**, activé uniquement via le
profil Compose `training`.

## Structure du service

| Fichier | Rôle |
|---|---|
| `main.py` | Boucle d'entraînement PyTorch (AMP, sauvegarde du meilleur modèle) |
| `utils.py` | `BubbleDataset` (chargement des images depuis MinIO), `get_transforms()` |
| `decoupage.py` | `split_by_recording()` : aucune conduite des deux côtés |
| `ecart_conduite.py` | Modèle d'écart à la conduite propre, et sa marge d'erreur |
| `poids.py` | `attendre_poids()` : téléchargement des poids, avec délai et nouvel essai |
| `Dockerfile` | `pytorch/pytorch:2.1.0-cuda12.1-cudnn8-runtime` |
| `requirements.txt` | `torch==2.1.0`, `torchvision==0.16.0`, `psycopg2-binary`, `pymongo`, `minio`, `Pillow`, `numpy`, `python-dotenv` |

## Modèle et hyperparamètres (valeurs lues dans `main.py`)

| Paramètre | Valeur |
|---|---|
| Architecture | MobileNetV2 (`weights=MobileNet_V2_Weights.IMAGENET1K_V1`) |
| Classes | 5 (0/20/40/60/80 %) |
| `BATCH_SIZE` | 32 |
| `EPOCHS` | 10 |
| `LEARNING_RATE` | 0,001 (Adam) |
| `VAL_SPLIT` | 0,2 des **conduites** (`decoupage.py`), jamais des enregistrements isolés |
| Loss | CrossEntropyLoss |
| Mixed precision | `torch.amp.autocast("cuda")` + `torch.cuda.amp.GradScaler()` |

La sauvegarde ne conserve que le **meilleur modèle** selon la précision de validation
(`best_acc`). Il est écrit dans un fichier `.partiel`, puis publié à la fin de l'entraînement :
l'inférence et le tableau de bord ne voient jamais un modèle inachevé.

## Data augmentation

Voir `utils.py` (`get_transforms`). `RandomErasing` ne s'applique qu'à l'entraînement, pas à la validation. Le spectrogramme N&B est converti en RGB (MobileNet
attend 3 canaux) puis normalisé aux statistiques ImageNet. Le flip horizontal a été retiré
(il inverserait le temps du signal — voir [audit.md](../../audit.md)).

## Flux de données

- **Entrée** : métadonnées MongoDB (`bubbles`) → images depuis MinIO. Les bulles des écoutes de
  référence ne servent pas d'exemples : leur bouchage est connu.
- **Sortie** : `models/bubble_classifier_physique.pth`, ou `bubble_classifier.pth` avec `SIMULATEUR=ancien` (volume `./models`).
- À côté, un fichier `.json` du même nom : le modèle d'écart et les marges d'erreur, avec et sans référence.
  Il faut au moins 5 conduites entendues à chaque niveau, sinon l'estimation reste sans référence.

## Comportement

Au démarrage : si un modèle existe déjà, le service passe en veille ; sinon il attend la fin
de l'acquisition puis assez de spectrogrammes (95 % du nombre de secondes d'historique, soit
3 420 au premier lancement ; jamais moins de 3 000), entraîne, et se met en veille. L'extraction ne lit que le flux temps réel, pas
l'historique : comptez environ 40 minutes du premier lancement au modèle prêt
(mesuré : 4 d'historique, 34 d'attente à 1,7 bulle par seconde, 1 d'entraînement sur RTX 4060 Ti).

Le premier lancement télécharge les poids ImageNet de MobileNetV2 (14 Mo), avant d'attendre les
données. Sans Internet, le service l'écrit dans les logs et sur le tableau de bord, puis réessaie
toutes les minutes. Un réseau muet pendant 30 s compte comme une panne.
Ils restent dans le volume `torch_cache` : recréer le conteneur ne les retélécharge pas.

Pour réentraîner : supprimer `models/bubble_classifier_physique.pth`, puis
`docker compose --profile training restart training`. Un simple redémarrage garde le modèle.

## Lancement

```bash
docker compose --profile training up -d --build training
docker compose logs -f training
```

## Dépendances / port

Dépend de `mongo_db` (`service_started`) et `minio-db` (`service_healthy`). Réservation GPU
NVIDIA, `shm_size: 2gb`. Aucun port exposé.
