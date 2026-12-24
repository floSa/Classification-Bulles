# Apprentissage du modèle d'écart à la conduite propre, sans dépendance à PyTorch
import random

import numpy as np

from common.reference import ModeleEcart, ecart

# En dessous, une validation sur des conduites entières n'a plus de sens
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
    # Une conduite écoutée à tous les niveaux compte ; une conduite entamée attend la suite
    completes = {c: p for c, p in par_conduite.items() if len({n for _, n in p}) == 5}
    if len(completes) < MIN_CONDUITES:
        return None
    conduites = sorted(completes)
    random.Random(seed).shuffle(conduites)
    n_val = min(max(1, round(len(conduites) * val_split)), len(conduites) - 2)

    def modele(choisies):
        return ModeleEcart.apprendre(*zip(*(p for c in choisies for p in completes[c])))

    x, y = zip(*(p for c in conduites[:n_val] for p in completes[c]))
    marge = float(np.abs(modele(conduites[n_val:]).taux(x) - np.array(y)).mean())
    final = modele(conduites)
    return {"moyennes": final.moyennes, "ecarts_types": final.ecarts_types,
            "marge": marge, "conduites": len(conduites)}
