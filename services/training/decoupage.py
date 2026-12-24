# Séparation entraînement / validation, sans dépendance à PyTorch pour être testable
import random


def split_by_recording(samples: list, val_split: float, seed: int = 0) -> tuple[list, list]:
    """
    Indices (entraînement, validation) sans enregistrement partagé : deux bulles du même
    enregistrement ont le même bruit et la même conduite, les séparer fausserait la validation.
    Chaque niveau de bouchage donne la même part de ses enregistrements.
    """
    par_niveau = {}
    for i, s in enumerate(samples):
        rec = s.get("recording")
        if rec is None:  # bulle d'avant la colonne `recording` : regroupée par minute
            rec = f"minute-{int(s['timestamp'].timestamp() // 60)}"
        par_niveau.setdefault(s["label"], {}).setdefault(rec, []).append(i)

    train, val = [], []
    rng = random.Random(seed)
    for label in sorted(par_niveau):
        groupes = [par_niveau[label][r] for r in sorted(par_niveau[label], key=str)]
        rng.shuffle(groupes)
        # Au moins un de chaque côté dès qu'il y en a deux
        n_val = min(max(1, round(len(groupes) * val_split)), len(groupes) - 1)
        val += [i for g in groupes[:n_val] for i in g]
        train += [i for g in groupes[n_val:] for i in g]
    return train, val
