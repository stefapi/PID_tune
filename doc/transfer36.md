# V36 expérimentale — transfert entre vols et robustesse aux gestes

[V35](innovations.md) · [Identification et filtres](../scripts/study_transfer36.py) · [Optimisation](../scripts/study_gestures.py) · [Tests](../tests/test_transfer36.py)

**Décision.** Aucun des 111 profils PID et filtres ne passe le contrôle conjoint sur les gestes réservés. Le Tuning Advisor reste inchangé. Les trois expériences sont séparées pour isoler leurs effets. Le classement conserve le simulateur V35.

Les sept enregistrements réels fournissent des fenêtres Acro de 1 024 points hors CHIRP. Dans chaque bloc de cinq groupes temporels, les trois premiers servent à l’apprentissage et les deux derniers au contrôle. Les PID alternatifs sont évalués par simulation sur des modèles réidentifiés. Les logs ne mesurent pas la réponse physique aux modifications proposées. Ce corpus a déjà servi aux études précédentes.

## Sensibilité du classement à la répartition des gestes

Le pic absolu de consigne roll ou pitch au-dessus de la médiane d’apprentissage distingue les rotations. L’axe dominant les répartit en deux classes. Pour les autres fenêtres, la médiane de l’excursion de gaz distingue variations et vol calme. Ces indicateurs relatifs ne garantissent ni figure complète ni accélération mesurée. Ils ignorent le yaw dans la classification.

On conserve toutes les fenêtres puis on répète à poids égal celles d’une classe pour ajouter environ un effectif d’apprentissage. Chaque vol fournit la distribution initiale et quatre variantes. Une classe de moins de trois fenêtres interdirait la validation complète. Ces répétitions modifient les poids sans augmenter le nombre de mesures indépendantes.

Sur le front V34 figé, on réajuste le modèle pour chaque distribution avec 50 scénarios. Le classement privilégie le nombre de distributions satisfaisant les critères V35, dont le coût vibratoire sans hausse. Il départage ensuite les profils par leur pire gain de suivi. Seul un succès sur les cinq distributions permettrait de retenir un profil. On refait le calcul sur la seule distribution nominale pour isoler l’effet de la pondération. Le contrôle utilise 210 scénarios et les fenêtres réservées sans répétition.

| Pire gain de suivi simulé sur les fenêtres réservées (%) | V35 | Nominal | Robuste |
|---|---:|---:|---:|
| AOS Mini 07/09 | 0,88 | 0,91 | 0,91 |
| Apex 5 | 0,44 | 0,64 | 0,47 |
| Flip Mini 07/09 | 0,00 | 0,00 | 0,00 |
| Flip Mini 08/09 | 0,88 | 0,97 | 0,97 |
| AOS Mini 18/09 00 | −17,78 | −3,03 | −2,59 |
| AOS Mini 18/09 01 | 0,60 | 0,60 | 0,60 |
| 8.bbl | 0,88 | 1,43 | 1,35 |

Le changement de classement explique l’essentiel du progrès sur le cas critique. La pondération seule apporte 0,44 point sur ce vol, coûte 0,17 et 0,08 point sur deux autres et laisse quatre choix inchangés. La médiane passe de 0,64 à 0,60 %. Sur le cas critique, même le pire gain prévu sur les cinq distributions reste positif (+1,07 %). Ces variations ne reproduisent donc pas le changement observé. Aucun profil n’est admissible à l’apprentissage et aucun ne passe en contrôle.

[Effectifs et seuils](gesture_mixes.csv) · [Profils](gesture_profiles.csv) · [Référence V35](risk_profiles.csv)

## Paramètres moteur transférables

Une réponse du premier ordre avec retard relie les variations de commande en pourcentage aux variations de vitesse en Hz déduites des eRPM. Les quatre moteurs partagent les paramètres. On minimise l’énergie de l’erreur complexe après centrage et fenêtrage de Hann, normalisée par l’énergie mesurée dans chaque bande de chaque vol. La constante de temps varie de 1 à 80 ms par pas de 1 ms et le retard de 0 à 6 ms par pas de 0,125 ms. Le gain positif est ajusté analytiquement. Le retard effectif inclut la télémétrie.

Sur les trois AOS Mini, les ajustements locaux large bande donnent 28 à 31 ms, 2 à 2,25 ms et 6,42 à 6,62 Hz par point de commande. Pour chaque cible, le modèle partagé utilise uniquement les deux autres vols AOS. Les autres appareils ne disposent pas de deux sources comparables.

| Erreur relative entre 5 et 60 Hz | Local large bande | Deux autres vols |
|---|---:|---:|
| AOS Mini 07/09 | 32,03 % | 32,62 % |
| AOS Mini 18/09 00 | 35,35 % | 35,72 % |
| AOS Mini 18/09 01 | 25,63 % | 25,29 % |

Les paramètres se transfèrent avec moins de 0,6 point d’écart sur ces trois vols. Cette proximité reste à vérifier sur d’autres machines. Sur sept vols, passer de l’ajustement 5–60 Hz à trois bandes de poids égal donne des erreurs médianes de 25,63 %, 95,35 % et 99,98 % contre 25,60 %, 95,70 % et 100,00 %. À 100 %, prédire une fluctuation nulle donne la même erreur. La vitesse haute fréquence reste inexpliquée.

[Paramètres, transferts individuels et erreurs par bande](motor_transfer36.csv)

## Reconstruction temporelle des filtres

Pour le gyro brut et les eRPM, une interpolation sinc à 16 coefficients avec fenêtre de Kaiser (β = 7) remplace la moyenne linéaire entre deux points. Elle préserve les échantillons enregistrés, réfléchit les bords de chaque fenêtre et utilise des points futurs. Elle réduit l’atténuation de l’interpolation sur la grille PID à fréquence double. Elle ne récupère pas les fréquences déjà repliées dans la Blackbox.

On rejoue les notchs RPM et dynamiques V35. L’erreur est la norme des écarts d’amplitude spectrale rapportée à la norme du gyro filtré enregistré, par blocs de 128 points après exclusion du premier bloc.

| Bande | Médiane linéaire | Médiane sinc | Couples améliorés |
|---|---:|---:|---:|
| 60–300 Hz | 27,47 % | 27,73 % | 17/21 |
| 300–600 Hz | 104,77 % | 68,63 % | 19/21 |

La médiane des erreurs peut augmenter même quand une majorité des différences appariées est favorable. La phase reste à évaluer.

[Erreurs par vol et axe](filter_transfer36.csv)

## Reproduction depuis la racine

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python -W error::RuntimeWarning scripts/study_transfer36.py
OPENBLAS_NUM_THREADS=1 .venv/bin/python -W error::RuntimeWarning scripts/study_gestures.py
OPENBLAS_NUM_THREADS=1 PIDCORE_CORPUS=1 .venv/bin/pytest -q -W error::RuntimeWarning tests/test_transfer36.py
```

Les scripts écrivent dans build/. Les tests relisent les quatre références de doc/ et vérifient également les erreurs linéaires et les gains de contrôle contre les archives V35.
