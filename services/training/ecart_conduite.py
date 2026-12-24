# Apprentissage du modèle d'écart à la conduite propre, sans dépendance à PyTorch
import random
from collections import Counter

import numpy as np

from common.config import CLOGGING_LEVELS
from common.reference import ModeleEcart, ecart

# Conduites à avoir entendues à chaque niveau ; en dessous, moyennes et marge n'ont pas de sens
MIN_CONDUITES = 5


def ecarts_par_conduite(bulles: list) -> dict:
    """Conduite -> liste de (écart à sa référence, niveau), un par enregistrement à estimer."""
    par_conduite = {}
    for b in bulles:
        par_conduite.setdefault(b["conduite"], []).append(b)
    resultat = {}
    for conduite, siennes in par_conduite.items():
        niveaux = {b["recording"]: b["label"] for b in siennes if not b.get("reference")}
        paires = [(ecart(siennes, rec), niveau) for rec, niveau in niveaux.items()]
        paires = [p for p in paires if p[0] is not None]
        if paires:
            resultat[conduite] = paires
    return resultat


def apprendre_ecarts(bulles: list, val_split: float, seed: int = 0) -> dict | None:
    """
    Modèle et marge d'erreur, ou None s'il y a trop peu de conduites avec référence.

    La marge est l'erreur moyenne, en points de bouchage, sur des conduites entières mises de côté.
    Le modèle rendu apprend ensuite sur toutes.
    """
    par_conduite = ecarts_par_conduite(bulles)
    vus = Counter(n for paires in par_conduite.values() for n in {n for _, n in paires})
    if min(vus[n] for n in CLOGGING_LEVELS) < MIN_CONDUITES:
        return None
    conduites = sorted(par_conduite)
    random.Random(seed).shuffle(conduites)
    n_val = max(1, round(len(conduites) * val_split))

    def modele(choisies):
        return ModeleEcart.apprendre(*zip(*(p for c in choisies for p in par_conduite[c])))

    x, y = zip(*(p for c in conduites[:n_val] for p in par_conduite[c]))
    marge = float(np.abs(modele(conduites[n_val:]).taux(x) - np.array(y)).mean())
    final = modele(conduites)
    return {"moyennes": final.moyennes, "ecarts_types": final.ecarts_types,
            "marge": marge, "conduites": len(conduites)}
