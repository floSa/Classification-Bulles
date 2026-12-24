# Taux de bouchage d'un enregistrement, comparé à sa conduite propre quand c'est possible
import json

from common.reference import ModeleEcart, ecart


def charger_references(chemin: str) -> dict:
    """Modèle d'écart et marges d'erreur écrits par l'entraînement ; vide s'il ne l'a pas encore fait."""
    try:
        with open(chemin) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def estimer(doc: dict, bulles: list, references: dict, taux_image: float | None) -> dict:
    """
    `bulles` : celles de la conduite de `doc` ; `taux_image` : estimation du réseau, sans référence.

    `margin` est l'erreur moyenne, en points, mesurée sur des conduites jamais apprises.
    """
    sans = {"pipe": doc.get("conduite"), "pipe_rate": taux_image, "margin": references.get("marge_sans_reference")}
    if doc.get("reference"):
        return {**sans, "pipe_rate": None, "margin": None, "method": "reference",
                "note": "Écoute de référence : la conduite est supposée propre."}
    if doc.get("conduite") is None:
        return {**sans, "method": "sans_reference", "note": "Conduite inconnue, donc sans référence propre."}
    if not any(b.get("reference") for b in bulles):
        return {**sans, "method": "sans_reference", "note": "Pas de référence propre pour cette conduite."}
    modele = references.get("ecarts")
    if modele is None:
        return {**sans, "method": "sans_reference", "note": "Trop peu de conduites apprises pour utiliser la référence."}
    x = ecart(bulles, doc["recording"])
    if x is None:
        return {**sans, "method": "sans_reference", "note": "Trop peu de bulles pour comparer à la référence."}
    taux = ModeleEcart(modele["moyennes"], modele["ecarts_types"]).taux([x])[0]
    return {"pipe": doc["conduite"], "pipe_rate": float(taux), "margin": modele["marge"], "method": "ecart",
            "note": "Comparé à la conduite propre."}
