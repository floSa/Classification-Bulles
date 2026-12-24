"""
Simulateur physique : une sortie de gaz immergée qui se bouche.

Le bouchage n'agit que sur deux grandeurs : le périmètre de l'orifice, qui fixe la taille
des bulles (loi de Tate), et le débit de gaz. La fréquence, l'amplitude et la cadence en
découlent. Tout le reste est tiré par `tirer_installation`, qui ne reçoit pas le bouchage :
il ne peut donc pas le trahir. Sources et hypothèses : documentation/simulation.md.
"""

from dataclasses import dataclass, replace

import numpy as np

RHO = 998.0          # masse volumique de l'eau (kg/m3)
G = 9.81             # pesanteur (m/s2)
P_ATM = 101325.0     # pression atmosphérique (Pa)
GAMMA = 1.4          # air, compression adiabatique
D_REF = 4e-3         # orifice de référence, pour exprimer débit et gain en unités lisibles (m)
SIGMA_REF = 0.0728   # tension de surface de l'eau pure à 20 °C (N/m)
F_COUPURE = (1850.0, 2000.0)  # filtre anti-repliement du capteur, avant la décimation à 4 kHz (Hz)


@dataclass(frozen=True)
class Installation:
    """Ce qui change d'un enregistrement à l'autre, sans rapport avec le bouchage."""
    diametre: float           # orifice propre (m)
    tension: float            # tension de surface (N/m)
    pression: float           # pression autour de la bulle (Pa)
    cadence_ref: float        # débit de gaz, en bulles de référence par seconde
    alimentation: float       # 0 = débit imposé, 1 = débit proportionnel à la section libre
    forme_depot: float        # exposant section -> périmètre ; 0,5 = trou resté rond
    dispersion_rayon: float   # d'une bulle à l'autre (fraction)
    irregularite: float       # du temps entre deux bulles (fraction)
    amortissement: float      # multiplie l'amortissement théorique
    gain: float               # amplitude lue pour une bulle de référence (1 = saturation)
    bruit: float              # bruit de fond, en fraction du gain
    pente_bruit: float        # 0 = blanc, 1 = rose, 2 = brun
    modes: tuple              # résonances de la conduite et du capteur : (Hz, qualité, gain)


def tirer_installation(rng: np.random.Generator) -> Installation:
    """Tire une installation au hasard. Ne reçoit volontairement pas le bouchage."""
    def log_uniforme(bas, haut):
        return float(np.exp(rng.uniform(np.log(bas), np.log(haut))))

    temperature = rng.uniform(10, 40)
    proprete = rng.uniform(0.85, 1.0)  # une eau chargée a une tension de surface plus basse
    return Installation(
        diametre=rng.uniform(3e-3, 5e-3),
        tension=(SIGMA_REF - 1.5e-4 * (temperature - 20)) * proprete,
        pression=P_ATM + RHO * G * rng.uniform(0.2, 3.0),
        cadence_ref=log_uniforme(1.0, 4.0),
        alimentation=rng.uniform(0, 1),
        forme_depot=rng.uniform(0.35, 0.5),
        dispersion_rayon=rng.uniform(0.02, 0.06),
        irregularite=rng.uniform(0.1, 0.4),
        amortissement=rng.uniform(1, 2),
        gain=log_uniforme(0.4, 0.9),
        bruit=log_uniforme(0.02, 0.07),
        pente_bruit=rng.uniform(0, 2),
        modes=tuple(
            (rng.uniform(200, 1900), rng.uniform(5, 30), rng.uniform(0.2, 1.0))
            for _ in range(rng.integers(0, 5))
        ),
    )


# Ce qui change d'un jour à l'autre dans la même conduite : eau, température, débit, capteur
CONDITIONS = ("tension", "cadence_ref", "gain", "bruit", "pente_bruit")


def nouvelles_conditions(inst: Installation, rng: np.random.Generator) -> Installation:
    """La même conduite, écoutée un autre jour."""
    autre = tirer_installation(rng)
    return replace(inst, **{c: getattr(autre, c) for c in CONDITIONS})


def volume_tate(diametre: float, tension: float) -> float:
    """Volume (m3) auquel la poussée d'Archimède arrache la bulle de l'orifice."""
    return np.pi * diametre * tension / (RHO * G)


def rayon(volume: float) -> float:
    return (3 * volume / (4 * np.pi)) ** (1 / 3)


def frequence_minnaert(r, pression: float):
    """Fréquence propre (Hz) d'une bulle de rayon r (m)."""
    return np.sqrt(3 * GAMMA * pression / RHO) / (2 * np.pi * r)


def taux_amortissement(f):
    """Amortissement thermique et acoustique (1/s) d'une bulle de fréquence f (Hz)."""
    return 0.043 * f + 0.0014 * f ** 1.5


def rayon_et_cadence(bouchage: float, inst: Installation) -> tuple[float, float]:
    """Rayon moyen (m) et bulles par seconde pour un bouchage en % : le seul effet de la classe."""
    section_libre = 1 - bouchage / 100
    diametre = inst.diametre * section_libre ** inst.forme_depot
    volume = volume_tate(diametre, inst.tension)
    debit = inst.cadence_ref * volume_tate(D_REF, SIGMA_REF) * section_libre ** inst.alimentation
    return rayon(volume), debit / volume


def _reponse(f: np.ndarray, modes: tuple) -> np.ndarray:
    """Réponse de la conduite et du capteur, puis filtre anti-repliement."""
    h = np.ones(len(f), dtype=complex)
    for f0, qualite, gain in modes:
        bande = 1j * f * f0 / qualite
        h += gain * bande / (f0 ** 2 - f ** 2 + bande)
    bas, haut = F_COUPURE
    return h * np.clip((haut - f) / (haut - bas), 0, 1)


def generer(bouchage: float, duree: float, fs: int, rng: np.random.Generator,
            inst: Installation | None = None) -> np.ndarray:
    """Un enregistrement entier : une seule installation, donc un appel par enregistrement."""
    inst = inst or tirer_installation(rng)
    n = int(fs * duree)
    r_moyen, cadence = rayon_et_cadence(bouchage, inst)
    r_ref = rayon(volume_tate(D_REF, SIGMA_REF))

    bulles = np.zeros(n)
    t = rng.uniform(0, 1 / cadence)
    while t < duree:
        r = r_moyen * np.exp(rng.normal(0, inst.dispersion_rayon))
        f = frequence_minnaert(r, inst.pression)
        amorti = taux_amortissement(f) * inst.amortissement
        # Pression émise proportionnelle à pression x rayon, pour une excitation relative constante
        amplitude = (inst.gain * (r / r_ref) * (inst.pression / P_ATM)
                     * np.exp(rng.normal(0, 0.25)))
        debut = int(t * fs)
        temps = np.arange(min(int(6 / amorti * fs), n - debut)) / fs
        bulles[debut:debut + len(temps)] += (
            amplitude * np.exp(-amorti * temps) * np.sin(2 * np.pi * f * temps))
        t += max(0.1, rng.normal(1, inst.irregularite)) / cadence

    f = np.fft.rfftfreq(n, 1 / fs)
    passe = _reponse(f, inst.modes)
    signal = np.fft.irfft(np.fft.rfft(bulles) * passe, n)

    # Le bruit est ramené au niveau voulu après le filtre : c'est ce que lit le capteur
    spectre = np.fft.rfft(rng.normal(size=n)) * np.maximum(f, 20.0) ** (-inst.pente_bruit / 2)
    spectre[0] = 0
    bruit = np.fft.irfft(spectre * passe, n)
    signal += bruit / bruit.std() * inst.bruit * inst.gain
    return np.clip(signal, -1, 1)
