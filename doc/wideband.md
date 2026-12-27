# V33 expérimentale — identification jusqu’à 300 Hz et recherche conjointe PID–filtres

[Modèle](../scripts/wideband.py) · [Banc](../scripts/study_wideband.py) · [Tests](../tests/test_wideband.py) · [V32](loop_margins.md) · [Vibrations et Pareto V34](vibration.md)

**Décision.** Sur sept journaux, les hautes fréquences éclairent le comportement du filtre D et des commandes moteur. L’excitation pilote reste trop faible pour étendre de façon fiable les conclusions de stabilité jusqu’à 300 Hz. Aucun changement de filtre n’est retenu. Le seul candidat PID sélectionné régresse en basse fréquence sur les gestes réservés. Le Tuning Advisor reste inchangé.

## 1. Jusqu’où peut-on identifier le drone ?

Le banc sépare les fenêtres Acro hors CHIRP par groupes de deux secondes. Les restes 0 à 2 modulo cinq servent à apprendre, les restes 3 et 4 à contrôler. Les transformées sur 1 024 points sont centrées et pondérées par Hann. La limite vaut le minimum entre 300 Hz et 40 % de la cadence mesurée.

À chaque fréquence et sur chaque axe, on estime H1 du différentiel moteur vers la vitesse gyro. Un point est répétable si la cohérence quadratique atteint 0,5 dans les deux ensembles et si les estimations diffèrent d’au plus 3 dB et 30°. L’appui de la consigne exige en plus une cohérence consigne–commande de 0,2 à l’apprentissage et un score de prédiction hors échantillon de 0,1. Ce score vaut un moins le rapport de l’énergie résiduelle à celle de la commande. Ces seuils sont expérimentaux.

| Bande | Points vol × axe × fréquence | Répétables | Répétables avec appui de la consigne |
|---|---:|---:|---:|
| 5–60 Hz | 588 | 472 | 130 |
| >60–100 Hz | 438 | 430 | 12 |
| >100–200 Hz | 1 071 | 1 035 | 8 |
| >200–300 Hz | 1 071 | 952 | 4 |

La rétroaction du PID peut produire une relation moteur–gyro répétable même lorsque le pilote excite peu le drone. Ces points ne sont pas indépendants. La stabilité et le suivi restent évalués sur les modèles 5–60 Hz de la V32. L’analyse étendue sert au diagnostic et à l’estimation de l’effort haute fréquence. [Couverture et mesures par bande](wideband_support.csv).

## 2. Séparer les contributions des filtres

La V33 reprend les réponses discrètes de [la chaîne Betaflight](../src/pid_tune/analysis/chain.py) aux cadences des étages. Les sept journaux disposent d’un second passe-bas gyro à 8 kHz et d’un second passe-bas D à 4 kHz. Pour le profil AOS Mini, à 100 Hz, le PT1 gyro réglé à 800 Hz apporte −7,08° et le PT3 D réglé à 120 Hz apporte −66,80°. Les retards de phase correspondants sont 0,197 et 1,856 ms. Les deux filtres agissent sur des chemins distincts.

- Le diagnostic divise H1 par la réponse gyro LPF2. Le résidu conserve notamment le châssis, les autres filtres et le biais de boucle fermée. Il ne faut pas l’interpréter comme un modèle mécanique isolé.
- Pour chaque candidat, le modèle multiplie G par le rapport nouveau/ancien du filtre gyro et la contribution D par le rapport nouveau/ancien du filtre D. Cela évite de filtrer deux fois les traces. Les filtres RPM, encoches, passe-bas dynamiques et autres paramètres restent dans la réponse observée.
- Sur les gestes réservés, le banc compare la réponse gyro vers D enregistrée au produit du dérivateur discret, du gain D nominal et du LPF2, pour une cohérence d’au moins 0,8. Sur les trois AOS et deux Flip Mini en roulis et tangage au-dessus de 60 Hz, la médiane des médianes par bande et axe atteint 1,17 dB et 0,60° d’écart absolu. La comparaison simplifiée ne reconstruit pas le TPA. L’Apex possède une encoche D supplémentaire et 8.bbl utilise un premier passe-bas D dynamique et D-Max.

[Atténuations, phases et retards nominaux](wideband_filters.csv).

## 3. Recherche conjointe

Les coupures des deux LPF2 varient indépendamment de −10 %, 0 ou +10 %. Pour chaque paire, le banc essaie les PID actuels, la grille V30 et des triplets indépendants en roulis et tangage dans les bornes V31. Il conserve par axe les trois premières options selon la borne diagonale et jusqu’à trois autres compatibles avec le critère de bruit. Le lacet conserve ses gains et participe aux contrôles. Cette présélection limite le coût de calcul et ne garantit pas l’optimum global.

Le bruit est approché par la variation de norme des commandes moteur différentielles entre 60 et 300 Hz. En gardant la trajectoire gyro et la consigne enregistrées, on ajoute à la commande mesurée la différence complexe entre contributions PID candidates et initiales. Le calcul conserve le résidu et le feedforward. Cette estimation n’est ni une mesure acoustique ni une prédiction de température. Elle ne modélise pas la réaction du drone au changement dans cette bande.

Les contrôles V31 portent sur le suivi par bande, le lacet, l’effort et le pic de sensibilité. La V33 exige en plus que la commande haute fréquence n’augmente sur aucun axe. Les baisses tolérées des marges minimales comparables sont de 0,5 dB, 2° et 0,2 ms. Le nombre de points où les croisements sont observables ne doit pas diminuer. Ces critères exploratoires ne certifient pas la stabilité. Le raffinement continu V32 utilise des modèles distincts pour les filtres de référence et les filtres candidats.

| Étape | Résultat |
|---|---:|
| Configurations simulées, références comprises | 2 028 |
| Contrôles de suivi, effort et sensibilité réussis | 90 |
| Parmi ces 90, configurations modifiant au moins un filtre | 61 |
| Configurations passant aussi bruit, marges et raffinement | 6 |
| Vols avec un candidat sélectionné | 1/7 |
| Candidats validés sur les gestes réservés | 0/1 |

Les six configurations admissibles concernent le même AOS Mini du 18 septembre suffixé 01 et conservent les deux coupures initiales. Le meilleur pire gain global simulé vaut +0,730 % en apprentissage puis +0,599 % sur les gestes réservés. Le suivi de 5 à 20 Hz régresse de 0,262 % dans le pire cas réservé. Aucune conclusion de supériorité des coupures d’origine ne découle de cet échec.

[Grille et motifs numériques](wideband_search.csv) · [Contrôle sur gestes réservés](wideband_validation.csv). Les champs de marge vides indiquent une étape non évaluée ou un croisement indisponible. Le champ refined identifie les évaluations continues. Les neuf nombres du profil sont les triplets PID roulis, tangage et lacet.

## 4. Changement historique sur Flip Mini

Entre les deux journaux Flip Mini, le LPF2 D passe de 120 à 140 Hz et les gains changent aussi. Le banc ajuste les modèles locaux sur les gestes ordinaires de chaque source et simule les deux directions avec les paramètres de la cible. Les prédictions sont figées avant lecture des balayages CHIRP. L’erreur sur ΔH est la norme de la différence entre les variations complexes prédite et mesurée, divisée par celle de la variation mesurée. Prédire zéro donne 100 %.

| Modèle | Erreur médiane sur les six cas | Meilleur que zéro | Sens du suivi correct |
|---|---:|---:|---:|
| Changement PID seul | 80,26 % | 3/6 | 6/6 |
| Changement PID et LPF2 D | 98,37 % | 3/6 | 6/6 |

L’ajout du filtre améliore les deux cas de lacet et dégrade les quatre cas de roulis et tangage. Les fréquences communes valides sont au nombre de 27, 13 et 28 respectivement en roulis, tangage et lacet. Les six cas réutilisent une seule paire de vols. Ils ne permettent pas d’isoler l’effet causal du filtre. Les nouveaux candidats de la recherche n’ont pas été essayés physiquement.

[Comparaison aux CHIRP réservés](wideband_changes.csv).

## Reproduction depuis la racine

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python -W error::RuntimeWarning scripts/study_wideband.py
OPENBLAS_NUM_THREADS=1 PIDCORE_CORPUS=1 .venv/bin/pytest -q -W error::RuntimeWarning tests/test_wideband.py tests/test_loop_margins.py
```

Le banc écrit les cinq CSV dans build/. Les tests recalculent les tableaux, vérifient l’identité à coupures constantes et comparent la projection spectrale du bruit au calcul direct sur les fenêtres.
