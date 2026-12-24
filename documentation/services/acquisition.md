# Acquisition

## Description générale

Point d'entrée du pipeline. Le service simule les signaux acoustiques d'une tuyauterie
industrielle pour **5 niveaux de bouchage** (0/20/40/60/80 %) et alimente TimescaleDB.
Il fonctionne en deux temps : une **population initiale** (turbo) qui remplit l'historique,
puis un **flux temps réel** synchronisé sur l'horloge.
Si la base coupe pendant l'historique, le service s'arrête ; au redémarrage il reprend après la
dernière mesure enregistrée.

## Structure du service

| Fichier | Rôle |
|---|---|
| `main.py` | Orchestrateur : lance `initial_population` puis `realtime_stream` |
| `initial_population.py` | Remplissage turbo par lots de **50 000** points ; purge conditionnelle (`FORCE_CLEAN`) |
| `realtime_stream.py` | Génération continue synchronisée sur l'horloge système |
| `Dockerfile` | `python:3.12-slim` + copie du package `common` |
| `requirements.txt` | `psycopg2-binary`, `pymongo`, `minio`, `numpy`, `python-dotenv` |

Imports partagés : `common.config` (`SAMPLE_RATE`, `DECIMATE_FACTOR`, `CHUNK_DURATION`,
`CLOGGING_LEVELS`, `RECORDING_DURATION`, `LABEL_NOISE_RATE`), `common.signal_processing`
(`programme`, `enregistrement`, `lignes_audio`, `insert_batch`), `common.db_connections`.

## Modèle de signal

Un **enregistrement** dure 20 s (`RECORDING_DURATION`) : un seul niveau de bouchage et une seule
conduite. Chaque **conduite** est d'abord écoutée propre, c'est sa **référence**, puis à chaque niveau
dans le désordre, soit six enregistrements (2 min). Entre deux écoutes, l'eau, la température, le
débit, le gain et le bruit changent. L'ancien simulateur n'a ni conduite ni référence : ses niveaux se
suivent à tour de rôle.
Le simulateur est choisi par `SIMULATEUR` :

- `physique` (défaut) : une sortie de gaz qui se bouche, voir [simulation.md](../simulation.md) ;
- `ancien` : des gaussiennes par niveau (`BUBBLE_PARAMS`). Son bruit de fond dépend du niveau.

- Échantillonnage natif : **44 100 Hz**, décimation **x11** → ~**4009 Hz** stocké.
- Bruit de label optionnel : `LABEL_NOISE_RATE` (défaut `0.0`) stocke volontairement un
  mauvais label sur une fraction des enregistrements.

## Flux de données

- **Entrée** : constantes de `common.config`.
- **Sortie** : table `audio_data` de TimescaleDB — colonnes `(time, amplitude, label, recording)` — et table
  `recordings (recording, simulateur, conduite, reference)`.

## Variables d'environnement

| Variable | Rôle | Défaut |
|---|---|---|
| `SIMULATEUR` | `physique` ou `ancien` | `physique` |
| `LABEL_NOISE_RATE` | Fraction d'enregistrements au label volontairement faux | `0.0` |
| `FORCE_CLEAN` | Si `true`, purge `audio_data` et supprime le modèle, mais seulement si `audio_data` est vide au démarrage : sans effet sur une base déjà remplie | `false` |
| `TIMESCALE_HOST` / `TIMESCALE_PORT` / `TIMESCALE_USER` / `TIMESCALE_PASSWORD` / `TIMESCALE_DB` | Connexion TimescaleDB | voir `.env.example` |

## Lancement

```bash
docker compose up -d acquisition
docker compose logs -f acquisition
```

## Dépendances / port

Dépend de `timescale_db` (condition `service_healthy`). Aucun port exposé. Monte `./models`
pour la suppression du modèle en mode `FORCE_CLEAN`.
