# Synthèse du service d'acquisition

Le service simule le son de bulles dans des conduites plus ou moins bouchées (0, 20, 40, 60 et
80 %) et l'écrit dans TimescaleDB. Fiche complète :
[acquisition.md](../../documentation/services/acquisition.md).

## Ce qu'il écrit

- Un **enregistrement** dure 20 s : un niveau de bouchage, une conduite.
- Une **conduite** est d'abord écoutée propre, c'est sa **référence**, puis à chaque niveau dans le
  désordre. Entre deux écoutes, l'eau, la température, le débit, le gain et le bruit changent ;
  l'orifice, la profondeur et les résonances restent.
- Table `audio_data` : le son (44 100 Hz, réduit à 4 009 Hz). Table `recordings` : le simulateur,
  la conduite, et si l'écoute est une référence.

## Deux simulateurs

| `SIMULATEUR` | Modèle | Conduites et références |
|---|---|---|
| `physique` (défaut) | Du gaz sort d'un orifice qui se bouche : [simulation.md](../../documentation/simulation.md) | Oui |
| `ancien` | Des moyennes par niveau (`BUBBLE_PARAMS`) ; son bruit de fond trahit le bouchage | Non |

## Deux modes

| Mode | Quand | Comportement |
|---|---|---|
| Historique (`initial_population.py`) | Base vide | Remplit le passé sans pause, par lots de 50 000 points |
| Temps réel (`realtime_stream.py`) | Ensuite | Suit l'horloge du système |
