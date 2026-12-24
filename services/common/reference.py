"""
Estimer le bouchage par comparaison avec la même conduite, écoutée propre.

Une fréquence seule ne dit rien : elle dépend de l'orifice, que personne ne connaît. L'écart
avec un enregistrement propre de la même conduite, si. La cadence et la durée des bulles ont
été essayées : elles n'ajoutent rien. NumPy seul : sert à la transformation, à l'entraînement
et à l'inférence.
"""

import numpy as np

from .config import CLOGGING_LEVELS

# En dessous, la médiane d'un enregistrement n'est pas fiable
MIN_BULLES = 5


def frequence_bulle(audio, fs: float) -> float:
    """Fréquence dominante (Hz) d'une bulle découpée par l'extraction."""
    x = np.asarray(audio, dtype=float)
    n = 8192  # complété par des zéros : pas de 0,5 Hz
    spectre = np.abs(np.fft.rfft(x * np.hanning(len(x)), n))
    frequences = np.fft.rfftfreq(n, 1 / fs)
    spectre[frequences < 250] = 0  # en bas, le bruit de fond domine
    return float(frequences[spectre.argmax()])


def ecart(bulles: list, recording) -> float | None:
    """
    Log du rapport entre la fréquence médiane de `recording` et celle des références.

    `bulles` : documents d'une même conduite. None s'il manque la référence ou des bulles.
    """
    ecoute = [b["frequence"] for b in bulles if b["recording"] == recording]
    propres = {}
    for b in bulles:
        if b.get("reference"):
            propres.setdefault(b["recording"], []).append(b["frequence"])
    propres = [np.median(f) for f in propres.values() if len(f) >= MIN_BULLES]
    if len(ecoute) < MIN_BULLES or not propres:
        return None
    return float(np.log(np.median(ecoute) / np.mean(propres)))


class ModeleEcart:
    """Pour chaque niveau de bouchage, la moyenne et l'écart-type de l'écart à la conduite propre."""

    def __init__(self, moyennes: list, ecarts_types: list):
        self.moyennes, self.ecarts_types = list(moyennes), list(ecarts_types)

    @classmethod
    def apprendre(cls, ecarts, niveaux) -> "ModeleEcart":
        ecarts, niveaux = np.asarray(ecarts, dtype=float), np.asarray(niveaux)
        groupes = [ecarts[niveaux == v] for v in CLOGGING_LEVELS]
        # Plancher : deux valeurs presque égales feraient un niveau infiniment étroit
        return cls([float(g.mean()) for g in groupes], [max(float(g.std(ddof=1)), 0.005) for g in groupes])

    def probabilites(self, ecarts) -> np.ndarray:
        """Probabilité de chaque niveau, supposés aussi fréquents les uns que les autres."""
        x = np.atleast_1d(np.asarray(ecarts, dtype=float))[:, None]
        s = np.array(self.ecarts_types)
        scores = -0.5 * ((x - np.array(self.moyennes)) / s) ** 2 - np.log(s)
        p = np.exp(scores - scores.max(1, keepdims=True))
        return p / p.sum(1, keepdims=True)

    def taux(self, ecarts) -> np.ndarray:
        """Taux de bouchage estimé (%) : moyenne des niveaux, pondérée par leur probabilité."""
        return self.probabilites(ecarts) @ np.array(CLOGGING_LEVELS, dtype=float)
