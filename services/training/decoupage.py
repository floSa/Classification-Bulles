# Séparation entraînement / validation, sans dépendance à PyTorch pour être testable
import random


def split_by_recording(samples: list, val_split: float, seed: int = 0) -> tuple[list, list]:
    """
    Indices (entraînement, validation) sans conduite partagée, ni enregistrement partagé quand la
    conduite est inconnue : deux écoutes de la même conduite se ressemblent, les séparer fausserait
    la validation. Une conduite passe par tous les niveaux ; sans conduite, chaque niveau donne la
    même part de ses enregistrements.
    """
    strates = {}
    for i, s in enumerate(samples):
        if s.get("conduite") is not None:
            strate, groupe = "conduites", s["conduite"]
        elif s.get("recording") is not None:
            strate, groupe = s["label"], s["recording"]
        else:  # bulle d'avant la colonne `recording` : regroupée par minute
            strate, groupe = s["label"], f"minute-{int(s['timestamp'].timestamp() // 60)}"
        strates.setdefault(strate, {}).setdefault(groupe, []).append(i)

    train, val = [], []
    rng = random.Random(seed)
    for strate in sorted(strates, key=str):
        groupes = [strates[strate][g] for g in sorted(strates[strate], key=str)]
        rng.shuffle(groupes)
        # Au moins un de chaque côté dès qu'il y en a deux
        n_val = min(max(1, round(len(groupes) * val_split)), len(groupes) - 1)
        val += [i for g in groupes[:n_val] for i in g]
        train += [i for g in groupes[n_val:] for i in g]
    return train, val
