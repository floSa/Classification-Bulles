# Simulation du son des bulles

Les vraies données du projet sont perdues, et rien dans le dépôt ne décrit la conduite, le
capteur ou le fluide d'origine. Ce document décrit le simulateur qui les remplace : ce qu'il
calcule, d'où vient chaque formule, et ce qui reste une supposition.

Code : [simulation_physique.py](../services/common/simulation_physique.py).

## L'idée en une phrase

Du gaz sort bulle par bulle d'un orifice immergé ; quand l'orifice se bouche, les bulles
deviennent plus petites, donc plus aiguës.

**Cette scène est une hypothèse.** Elle a été retenue parce qu'elle colle à l'ancien simulateur,
seule trace des données d'origine : des bulles isolées, environ deux par seconde, dont la
fréquence montait de 31 % et la cadence de 114 % entre 0 et 80 % de bouchage. Un orifice bouché
à 80 % donne par le calcul 31 % et 124 %. Ce rapprochement n'est pas une preuve.

L'autre scène possible, de l'eau chargée de bulles qui traverse un rétrécissement, donnerait
des centaines de bulles à la fois : le découpage du projet, une bulle par image, n'aurait plus
de sens.

## Du bouchage au son

| Étape | Formule | Statut |
|---|---|---|
| Bouchage vers orifice | diamètre = diamètre propre × (section libre)^e, e entre 0,35 et 0,5 | **Hypothèse.** 0,5 : le trou reste rond. Moins : dépôt irrégulier, contour plus long |
| Orifice vers volume | V = π × diamètre × tension / (masse volumique × g), loi de Tate | **Établi** à faible débit [1] [2], avec une erreur connue (voir Limites) |
| Volume vers fréquence | f = √(3 γ P / ρ) / (2 π R), soit f × R = 3,26 m/s à 1 atm | **Établi** : Minnaert, 1933 [3] |
| Fréquence vers durée | amortissement = 0,043 f + 0,0014 f^1,5 par seconde | **Établi** en théorie [4]. Multiplié par 1 à 2 : l'amortissement mesuré va jusqu'au double [3] |
| Taille vers volume sonore | amplitude proportionnelle à P × R | **Établi** si l'excitation relative est constante [3] ; cette constance est une hypothèse de l'article |
| Bouchage vers débit | débit × (section libre)^m, m entre 0 et 1 | **Hypothèse.** 0 : débit imposé. 1 : débit proportionnel à la section |
| Débit vers cadence | bulles par seconde = débit / volume | Conservation du gaz |

Longuet-Higgins, Kerman et Lunde ont vérifié en laboratoire l'essentiel de cette chaîne : à
faible débit, le diamètre de la buse fixe la fréquence du son [1].

## Ce qui change d'un enregistrement à l'autre

Un enregistrement dure 20 s, avec un seul bouchage et une seule installation. L'installation est
tirée par `tirer_installation`, qui **ne reçoit pas le bouchage** : elle ne peut pas le trahir.

| Grandeur | Plage | Pourquoi cette plage |
|---|---|---|
| Diamètre propre de l'orifice | 3 à 5 mm | Choix : garde les bulles sous 2 kHz, la limite du projet |
| Tension de surface | 85 à 100 % de l'eau pure, de 10 à 40 °C | Eau pure : valeur connue. Baisse par les impuretés : choix |
| Profondeur | 0,2 à 3 m | Choix |
| Débit | 1 à 4 bulles de référence par seconde | Choix : reste à faible débit, où Tate est valable |
| Taille d'une bulle à l'autre | 2 à 6 % sur le rayon | Choix |
| Régularité de la cadence | 10 à 40 % | Choix |
| Gain du capteur | 0,4 à 0,9 de la pleine échelle | Choix |
| Bruit de fond | 2 à 7 % du gain, de blanc à brun | Choix |
| Résonances de la conduite et du capteur | 0 à 4, entre 200 et 1 900 Hz | Le phénomène est réel ; nombre et force : choix |

Ces plages ont été fixées avant toute mesure de score et n'ont pas été retouchées.

**Le bruit de fond n'est pas lié au bouchage.** Dans une conduite pleine d'eau en mouvement, un
obstacle modifie bien le son de l'écoulement, au point qu'on le reconnaît à l'écoute [5]. Mais
pour du gaz sortant dans une eau calme, aucune source trouvée ne donne ce lien. Dans l'ancien
simulateur, écouter le bruit entre deux bulles suffisait à donner la réponse.

## Limites

- **Le débit peut masquer le bouchage.** Au-dessus de 50 mL/min, un mémoire de recherche mesure une fréquence
  qui dépend surtout du débit et presque pas du diamètre [6]. Une autre étude trouve le même
  ordre d'importance entre 2 et 10 L/min [7]. Le simulateur reste sous 25 mL/min environ.
- **Des mesures ne suivent pas Tate.** Pour des buses de 2,5, 4 et 6 mm, l'étude [7] trouve des
  rayons de 0,65, 0,43 et 0,51 mm : bien plus petits que prévu, et sans ordre.
- **Tate surestime le volume** de 19 à 34 % selon l'orifice [2]. La fréquence simulée est donc
  trop basse de 6 à 10 %, et l'effet du bouchage un peu exagéré.
- Bulles sphériques, sans rebond, fusion ni fragmentation. L'influence d'une paroi ou d'une bulle
  voisine sur la fréquence est ignorée.
- Bouchage constant pendant 20 s, eau calme, gaz assimilé à de l'air.
- **Un score obtenu ici ne dit rien d'une vraie conduite.** Il dit seulement si la méthode
  retrouve le bouchage quand la physique ci-dessus est vraie.

## Résultats

Mesures du 24 décembre 2026. Partout, le test porte sur des **enregistrements entiers jamais vus**.

### Le bruit de fond donne-t-il la réponse ?

Petit classifieur (forêt d'arbres), 1 000 enregistrements, écoute du bruit juste avant chaque bulle :

| Ce qu'il écoute | Ancien simulateur | Simulateur physique |
|---|---|---|
| Bruit seul, moyenne d'un enregistrement | **100 %** | **19,8 %** (hasard : 20 %) |
| Volume seul, par bulle | 31,8 % | 22,9 % |
| Une bulle | 73,5 % | 39,1 % |
| Toutes les bulles d'un enregistrement | 100 % | 45,1 % |
| Fréquence médiane seule | 65,2 % | 43,3 % |

Le volume garde un léger lien avec le bouchage, voulu : une petite bulle sonne moins fort.

### La vraie chaîne

Conteneurs, GPU, 3 graines, poids préentraînés. 540 enregistrements (3 h) pour apprendre, 180 (1 h)
pour le test.

| Simulateur | Décision | Exact, par graine | Moyenne | À un niveau près | Erreur moyenne |
|---|---|---|---|---|---|
| Ancien | par bulle | 51,6 / 52,6 / 51,6 | 52,0 % | 89,5 % | 12,2 points |
| Ancien | par enregistrement | 80,6 / 78,9 / 73,3 | 77,6 % | 99,8 % | 7,5 points |
| Physique | par bulle | 37,7 / 34,0 / 37,7 | **36,5 %** | 75,3 % | 17,9 points |
| Physique | par enregistrement | 41,1 / 37,8 / 43,9 | **40,9 %** | 77,2 % | 16,9 points |

Repère : toujours répondre 40 % se trompe de 23,4 points en moyenne et tombe à un niveau près 61 %
du temps.

- **Le score baisse parce que le raccourci a disparu.** Le réseau ne fait pas mieux que la fréquence
  médiane seule (43,3 %, mesurée sur d'autres enregistrements).
- **Écouter plusieurs bulles aide peu ici** : elles viennent toutes de la même conduite, et c'est la
  conduite qu'on ne connaît pas.
- **Les poids préentraînés n'apportent rien de mesurable** : 36,5 % avec, 37,1 % sans.
- **Un premier lancement** apprend sur environ 84 enregistrements : 32,7 % par bulle en moyenne, et de 27 à 36 % selon la
  graine. Laisser tourner plus longtemps avant de réentraîner est utile.

### Ce qui ferait vraiment progresser

Une fréquence ne veut rien dire sans connaître l'orifice. Avec **un enregistrement de la même
conduite propre** comme référence (petit classifieur, 750 cas) :

| Entrée | Exact | À un niveau près |
|---|---|---|
| Sans référence | 44,8 % | 85,1 % |
| Écart à la référence ; eau, température, débit, gain et bruit ont changé depuis | **68,4 %** | 97,3 % |
| Écart à la référence ; rien n'a changé | 90,8 % | 100 % |

Ce n'est pas encore dans le projet.

## Jeux de vraies données

Aucun jeu public trouvé ne donne le son de bulles avec un taux de bouchage. Les plus proches
(rien n'a été téléchargé) :

| Jeu | Contenu | Taille | Licence |
|---|---|---|---|
| [Suintements de méthane, Oregon](https://data.mendeley.com/datasets/myh44wnjms) | Vidéo et hydrophone sur de vraies bulles, en mer. Aucune taille ni cadence annoncée | Non affichée | CC BY 4.0 |
| [Wolfset](https://doi.org/10.1038/s41597-025-05564-x) | Hydrophone en bassin ; bulles d'air comprimé, mais comme bruit de fond de moteurs de bateau | 1,5 Go, 168 fichiers WAV | À vérifier |
| [Écoulement diphasique, Unicamp](https://redu.unicamp.br/dataset.xhtml?persistentId=doi:10.25824/redu/ISMWP4) | Conduite air-eau : vibrations, pression, taux de vide. Pas de son, pas de bouchage | 388 ko affichés sur cette page | CC BY-NC 4.0 |
| [Ébullition en microcanal, Dryad](https://doi.org/10.5061/dryad.kwh70rzm3) | Micro et émission acoustique ; deux essais seulement | 520 Mo | Non affichée |

Le premier peut servir à vérifier la forme d'une bulle (fréquence, durée), pas le bouchage.
Quelques heures d'enregistrement avec un bulleur d'aquarium dont on réduit l'orifice en
apprendraient plus.

## Choisir le simulateur

`SIMULATEUR=physique` (défaut) ou `SIMULATEUR=ancien` dans `.env`. Les deux ne se mélangent jamais :

- chaque bulle porte le nom de son simulateur ; sans mention, elle vient de l'ancien ;
- chacun a son fichier : `bubble_classifier_physique.pth`, et `bubble_classifier.pth` pour l'ancien ;
- l'entraînement ne lit que les bulles du simulateur choisi ;
- l'API refuse (409) de prédire une bulle de l'autre simulateur.

Après une mise à jour, l'ancien modèle reste donc en place, intact et inutilisé. Il faut en
entraîner un nouveau : `docker compose --profile training up -d --build`.

## Sources

1. Longuet-Higgins, Kerman, Lunde, 1991, *The release of air bubbles from an underwater nozzle*,
   J. Fluid Mech. 230, 365-390. [Résumé](https://www.cambridge.org/core/journals/journal-of-fluid-mechanics/article/abs/release-of-air-bubbles-from-an-underwater-nozzle/FBB388C4861ED36411256097FDE18FA0) (seul le résumé a été lu).
2. Simmons, Sprittles, Shikhmurzaev, 2015, *The formation of a bubble from a submerged orifice*,
   [arXiv 1501.03517](https://arxiv.org/abs/1501.03517).
   La loi y est attribuée à Fritz (1935).
3. Leighton, White, 2012, *Quantification of undersea gas leaks*, Proc. R. Soc. A, équations 2.5 et
   2.6. [PDF](https://resource.isvr.soton.ac.uk/staff/pubs/PubPDFs/2012_Leighton_White_(PRS)_Quantification_of_undersea_gas_leaks.pdf)
4. van den Doel, 2005, *Physically-based models for liquid sounds*, équations 2 à 5.
   [PDF](http://persianney.com/kvdoelcsubc/publications/tap05.pdf)
5. Baronti, Castellani, Hefft, Alberini, 2021, réseau de neurones et écoute passive d'une conduite
   d'eau obstruée. [Page](https://research.birmingham.ac.uk/en/publications/neural-network-identification-of-water-pipe-blockage-from-smart-e)
   (lu seulement par les extraits d'un moteur de recherche).
6. Macpherson, 2010, *A passive and active acoustic study of bubbles related to bioprocess
   monitoring*, mémoire de recherche, université de Strathclyde, section 5.3.2.
   [PDF](https://stax.strath.ac.uk/downloads/mp48sd06m?locale=fr)
7. Hubert, Padovese, 2021, *Estimating the radii of air bubbles in water using passive acoustic
   monitoring*, [arXiv 2102.02143](https://arxiv.org/abs/2102.02143).
