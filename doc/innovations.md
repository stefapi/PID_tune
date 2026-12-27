# V35 expérimentale — innovations moteur, filtres temporels et risque

[Innovations](../scripts/innovations.py) · [Filtres](../scripts/temporal_notches.py) · [Risque](../scripts/pid_risk.py) · [Tests](../tests/test_innovations.py) · [V34](vibration.md) · [V36](transfer36.md)

**Décision.** La simulation temporelle améliore la reconstruction du gyro entre 60 et 300 Hz sur les 21 couples vol–axe. Les innovations moteur ajoutent peu de pouvoir prédictif à l’historique disponible. Aucun des 111 profils du front V34 ne satisfait le contrôle conjoint sur les gestes réservés. Le Tuning Advisor reste inchangé.

Les sept Blackbox sont découpées en fenêtres Acro disjointes de 1 024 points, hors CHIRP. Les groupes de deux secondes de reste 0 à 2 modulo cinq servent à apprendre. Les restes 3 et 4 servent au contrôle. Les gestes de contrôle proviennent des mêmes vols et ont déjà servi aux études précédentes.

## 1. Innovations moteur et ordre temporel

Le mixer appris sur les gestes d’apprentissage projette les carrés des vitesses mécaniques et les commandes moteur sur les trois axes. À chaque origine t, le prédicteur dispose de la consigne, des deux gyros et des commandes aux retards 0, 1, 2, 4, 8 et 16 échantillons, et des vitesses projetées aux mêmes retards sauf 0. Une régression régularisée prédit la variation des vitesses projetées entre t−1 et t. Son résidu est l’innovation moteur.

Une autre régression prédit la variation future du gyro depuis le même historique. Le banc mesure la réduction de l’erreur quadratique après prédiction du résidu par l’innovation. Le témoin décale les innovations d’une demi-série de fenêtres séparément dans chaque ensemble. Les prévisions avancent de deux échantillons sans franchir les fenêtres.

| Horizon | Gyro filtré, gain médian | Témoin décalé | Cas améliorés | Gyro avant filtrage, gain médian |
|---|---:|---:|---:|---:|
| 1 ms | +0,005 % | −0,006 % | 11/21 | −0,003 % |
| 3 ms | +0,046 % | −0,002 % | 15/21 | +0,006 % |
| 6 ms | +0,082 % | −0,003 % | 16/21 | +0,019 % |

La V34 mesurait la reconstruction d’une fenêtre entière à partir des consignes et des régimes observés. Ici la référence connaît déjà le gyro, les commandes et les régimes passés. Le gain supplémentaire est inférieur à 0,1 % en médiane. L’ordre temporel est respecté, mais la rétroaction et les perturbations communes empêchent d’attribuer une causalité physique à ces résidus.

[Prévisions et contrôles décalés](innovations.csv) · [Banc temporel](../scripts/study_innovations.py)

## 2. Reconstruction temporelle

Les journaux contiennent environ un échantillon pour deux mises à jour PID. Le banc interpole linéairement le gyro avant filtrage et les eRPM pour reconstituer les instants intermédiaires. Cette interpolation hors ligne dépend du point enregistré suivant. Les valeurs réelles manquantes et l’état initial du firmware sont inconnus.

Les régimes sont lissés par un PT1 à la coupure de l’en-tête. Les encoches RPM sont recalculées à chaque pas PID avec les poids, les harmoniques et la rampe d’activation configurés. Chaque biquad conserve ses deux dernières entrées et sorties. Le mélange pondéré intervient après le calcul de la sortie filtrée.

Après le RPM, un spectre de 256 points antérieurs est actualisé tous les 32 pas PID. Les pics dépassant deux fois la médiane de bande pilotent une ou deux encoches. Le modèle associe les pics aux centres précédents en minimisant les déplacements, puis lisse les centres et les poids à 15 Hz. Les états sont remis à zéro ou initialisés à la première valeur de chaque fenêtre. Le premier bloc de 128 points enregistrés est exclu. C’est une approximation du Dynamic Notch, dont les coefficients internes ne sont pas enregistrés.

| Bande | RPM V34 | RPM V35 | RPM + dynamique V34 | RPM + dynamique V35 | Cas améliorés |
|---|---:|---:|---:|---:|---:|
| 60–300 Hz | 60,17 % | 43,12 % | 46,47 % | 27,47 % | 21/21 |
| 300–600 Hz | 128,80 % | 121,78 % | 93,93 % | 104,77 % | 9/21 |

Les erreurs sont les médianes des normes des écarts d’amplitude spectrale rapportées à la norme du gyro filtré enregistré. Au-dessus de 300 Hz, la V35 sous-estime l’atténuation médiane (−16,54 dB contre −20,32 dB). Une amélioration sur la bande basse ne justifie donc pas le remplacement systématique de la V34.

[Reconstruction par axe](temporal_notches.csv)

## 3. Optimisation probabiliste

Le banc reprend les 111 configurations du front V34, avec leurs PID et leurs coupures LPF2. Il effectue 24 tirages avec remise de groupes entiers de deux secondes par vol, soit 168 réidentifications. Les candidats et la référence partagent chaque tirage. La grille de sélection comporte 50 scénarios V30, celle du contrôle 210. Le calcul du bruit utilise le gyro filtré enregistré et la variation du coût P+D de 60 à 600 Hz sur le pire axe. La reconstruction temporelle n’est pas utilisée pour ce coût en raison de sa dégradation en bande haute.

Les événements sont définis sur les modèles simulés. L’amélioration exige un pire gain de suivi supérieur à 0,1 %, la dégradation un gain inférieur à −0,1 %. Le risque moteur désigne une hausse du coût vibratoire et le risque de sensibilité une hausse du pic supérieure à 2 %. Le succès conjoint impose les critères multibandes V31 et l’absence de hausse du coût vibratoire. Il ne remplace pas les vérifications de marges V33.

Le classement privilégie la fréquence du succès conjoint, puis celle du gain, les risques croissants et enfin le dixième percentile du gain. Le banc distingue le premier du classement et l’admissibilité. Il exige au moins 80 % de succès conjoints et au plus 10 % pour chacun des trois risques. Les seuils sont exploratoires. Les fréquences ont une résolution de 1/24 et restent conditionnelles au modèle, aux gestes et aux candidats présélectionnés.

| Événement | Fréquence prévue moyenne | Cas sur les gestes réservés | Score de Brier |
|---|---:|---:|---:|
| Amélioration du suivi | 72,1 % | 74/111 | 0,203 |
| Dégradation du suivi | 21,6 % | 31/111 | 0,230 |
| Hausse du coût vibratoire | 73,0 % | 81/111 | 0,000 |
| Dépassement du seuil de sensibilité | 31,3 % | 40/111 | 0,270 |
| Succès conjoint | 0,38 % | 0/111 | 0,001 |

Le score de Brier est la moyenne des carrés des écarts entre fréquence prévue et événement de contrôle. Les profils d’un vol sont corrélés. Le score nul sur le coût moteur reflète la concordance de deux évaluations du même indicateur spectral. Il ne mesure pas la température moteur. L’absence de succès conjoint empêche de valider la calibration des cas favorables.

### Cas critique sur AOS Mini du 18 septembre, suffixe 00

Le premier profil du classement améliore le suivi dans 24 tirages sur 24, mais ne satisfait le critère conjoint dans aucun. En réajustant le modèle sur les gestes réservés, le pire gain passe de +0,71 % à −17,78 %. Ce résultat se reproduit avec 50 et 210 scénarios. Le pic de sensibilité augmente de 40,35 % sur les gestes réservés. Le changement de données d’identification explique ici l’écart entre les deux simulations. Aucun de ces profils n’a été testé physiquement.

[Profils et risques](risk_profiles.csv) · [Calibration par vol](risk_calibration.csv) · [Contrôle de résolution](risk_resolution.csv) · [Banc probabiliste](../scripts/study_pid_risk.py)

## Reproduction depuis la racine

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python -W error::RuntimeWarning scripts/study_innovations.py
OPENBLAS_NUM_THREADS=1 .venv/bin/python -W error::RuntimeWarning scripts/study_pid_risk.py
OPENBLAS_NUM_THREADS=1 .venv/bin/python -W error::RuntimeWarning scripts/check_pid_risk.py
OPENBLAS_NUM_THREADS=1 PIDCORE_CORPUS=1 .venv/bin/pytest -q -W error::RuntimeWarning tests/test_innovations.py
```

Les CSV sont produits dans build/. Le banc probabiliste lit le front V34 archivé dans doc/. Le contrôle de résolution lit les premiers profils de doc/risk_profiles.csv et vérifie leur gain sur les gestes réservés. Les tests comparent les calculs aux références archivées, y compris les erreurs spectrales de la V34.
