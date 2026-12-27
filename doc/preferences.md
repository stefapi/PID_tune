# V18 expérimentale — préférences, confiance et transfert des PID

**Décision.** Les préférences modifient utilement la sélection locale. La confiance estimée sur des portions du même vol se généralise mal à un vol entier. Garder les probabilités et les réglages dans le banc de recherche. Aucun changement dans le Tuning Advisor.

[Modèles et calibration](../scripts/preferences.py) · [Banc](../scripts/study_preferences.py) · [Audit](../scripts/audit_preferences.py) · [145 décisions](preferences.csv) · [Tests](../tests/test_preferences.py) · [V17](fusion.md) · [Mixer et réserve V19](reserve.md)

## 1. Optimisation selon le style et les préférences

Le banc conserve les modèles V17 et les contraintes de stabilité, de saturation, d'effort D et de suivi temporel. Aux trois mesures de la V17 s'ajoutent le temps de montée à 90 %, le dépassement et l'erreur tardive de l'échelon V11. Tous les gains sont orientés dans le sens favorable. Le délai de montée est exprimé en variation relative. Le dépassement et l'erreur tardive sont mesurés en points d'amplitude.

| Profil | Injection | Suivi pilote | Résidu | Montée | Dépassement | Erreur tardive |
|---|---:|---:|---:|---:|---:|---:|
| Précision | 30 % | 45 % | 10 % | 5 % | 5 % | 5 % |
| Réactivité | 10 % | 25 % | 5 % | 50 % | 5 % | 5 % |
| Amortissement | 5 % | 10 % | 25 % | 5 % | 30 % | 25 % |
| Équilibre | 20 % | 25 % | 20 % | 15 % | 10 % | 10 % |

Le profil automatique interpole entre précision et réactivité. L'activité est calculée par axe sur les fenêtres actives d'apprentissage. On mesure la vitesse de variation RMS de la consigne sur 20 ms, puis le 90e percentile q de ces valeurs. Le poids de la réactivité vaut q / (q + 300 °/s²). En transfert, les sources ont le même poids. Cette mesure décrit la rapidité des gestes. Elle ne permet pas de déduire la préférence personnelle du pilote. Un premier essai comptait les fenêtres dépassant 1 000 °/s² et donnait une activité nulle pour la plupart des journaux. Le choix de la fonction continue est exploratoire.

Un candidat ne doit perdre plus de 2 % sur aucun des quatre critères relatifs ni plus d'un point sur les deux autres. Un point compte comme deux unités dans la moyenne pondérée. Les réponses aux échelons retiennent le pire gain de l'ensemble physique. La sélection exige un score d'au moins 0,1 dans chaque réplique fréquentielle de chaque source et maximise le plus mauvais score. Les pondérations et limites sont des hypothèses de recherche.

## 2. Contrôle local sur sept journaux

Les groupes de deux secondes de reste 0, 1 ou 2 modulo 5 servent à identifier, ceux de reste 3 à sélectionner et ceux de reste 4 à tester. Les modèles d'échelon sont conservés en test local. Les gestes et les perturbations de test sont distincts. La réponse initiale est recalée sur les CHIRP après gel des choix. Les gains candidats restent simulés.

Les 20 couples vol–axe donnent 100 décisions. Le tangage de l'Apex5 reste indisponible faute d'ensemble physique valide. Le banc réévalue également les choix V17 avec les six critères V18 sur les mêmes gestes. Ce changement de notation explique l'écart avec le bilan historique de la V17.

| Profil | V17 réussis / proposés avec critères V18 | V18 réussis / proposés |
|---|---:|---:|
| Précision | 10/15 | 14/16 |
| Réactivité | 9/15 | 12/13 |
| Amortissement | 8/15 | 13/16 |
| Équilibre | 10/15 | 14/16 |
| Automatique | 10/15 | 12/13 |
| Total des décisions avec changement | 47/75 | 65/74 |

Sur neuf couples sur vingt, au moins deux préférences conduisent à des décisions différentes, abstentions comprises. Plusieurs profils choisissent le même candidat. Après déduplication par vol, axe et indice, 18 variations sur 21 réussissent pour au moins un profil. Les lignes ne sont donc pas des essais indépendants. Le mode automatique et le mode réactivité ont les mêmes décomptes sur ce corpus.

## 3. Validation sur un vol entier réservé

Seuls les trois journaux AOS Mini offrent deux autres sources compatibles. Les filtres différents des FlipMini excluent leur regroupement. Chaque journal AOS Mini joue successivement le rôle de cible. La sélection de transfert utilise son en-tête et les deux autres vols. Aucun signal cible n'intervient dans le choix ou dans son estimation de confiance.

Pour chaque source, on ramène les trois gains du contrôleur au profil de départ de la cible. Si L est la réponse en boucle fermée à l'effort et ΔK la variation du retour, la nouvelle réponse V8 vaut L / (1 + LΔK). La V16 conserve la dynamique physique et applique les nouveaux coefficients. Les modèles temporels sont également remis à l'échelle. Un dénominateur de module inférieur à 0,1 entraîne une abstention, comme pour le roulis du 18 septembre 01. Le même voisin entier du profil cible doit satisfaire les deux ensembles de contraintes et de scores. La grille ne dépend pas du choix de la source.

Après sélection, les deux ensembles rejouent les fenêtres actives de la totalité du journal réservé. Les échelons sont réestimés sur ses modèles physiques de base et pondéré. Le balayage cible recale la réponse initiale. Un échec sur un seul ensemble invalide le candidat.

| Profil | Réussis / proposés | Abstentions sur 9 |
|---|---:|---:|
| Précision | 2/5 | 4 |
| Réactivité | 1/3 | 6 |
| Amortissement | 3/5 | 4 |
| Équilibre | 2/5 | 4 |
| Automatique | 1/3 | 6 |
| Total | 9/21 | 24 |

Trois des six variations distinctes passent le test. Les deux choix du 7 septembre réussissent en roulis et lacet. Sur le lacet du 18 septembre 01, seul le candidat 7 retenu pour l'amortissement réussit. Les trois autres variations augmentent la saturation simulée, ce qui viole la contrainte V17 même lorsque l'écart est faible.

| Vol et axe | Candidat | Hausse maximale de saturation en points |
|---|---:|---:|
| 18 septembre 00, roulis | 3 | 0,002247 |
| 18 septembre 00, lacet | 8 | 0,003467 |
| 18 septembre 01, lacet | 8 | 0,014278 |

## 4. Calibration de la confiance

Le banc estime la fréquence de réussite simulée par préférence en excluant toutes les lignes du journal cible, y compris les autres axes. Les exemples de calibration proviennent des décisions locales des autres journaux testées sans CHIRP. On sépare les scores minimaux de sélection inférieurs à 1 et ceux d'au moins 1. Chaque vol contribue sa proportion de réussites dans la catégorie, quelle que soit sa longueur. Avec n journaux, le taux lissé vaut (1 + somme des proportions) / (2 + n). Sans exemple, il vaut 0,5. Le témoin regroupe les deux catégories.

En transfert, une autre estimation utilise les deux rejeux croisés entre sources. Chaque modèle reçoit les gestes actifs de l'autre vol avec deux nouveaux tirages de perturbations. Un succès apporte une voix. Le taux lissé vaut (1 + voix) / 4. Ce contrôle supplémentaire ne change pas la sélection initiale. Il a été introduit après constat de la surestimation en transfert.

Le score de Brier est la moyenne des erreurs quadratiques de probabilité par décision avec changement. Plus il est faible, meilleure est la prévision. Le test utilise les références CHIRP, alors que la calibration est entièrement basée sur des gestes ordinaires.

| Protocole | Prévision moyenne | Réussite observée | Brier | Brier du témoin groupé |
|---|---:|---:|---:|---:|
| Local, par catégorie | 78,7 % | 87,8 % | 0,1252 | 0,1210 |
| Transfert, par catégorie | 78,6 % | 42,9 % | 0,3729 | 0,3788 |
| Transfert, rejeu croisé | 59,5 % | 42,9 % | 0,3452 | 0,3788 |

Le rejeu croisé réduit la surestimation mais fait moins bien qu'une prévision constante de 50 % (Brier de 0,25). Une seule des huit décisions unanimes réussit sur la cible. La confiance ne peut donc pas servir de seuil de publication. Les sept journaux ont déjà servi au développement. Il faut des vols indépendants avec répétitions des mêmes profils et des manœuvres proches de la saturation pour confirmer les tendances.

## 5. Reproduction et lecture des données

```bash
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_preferences.py --free-only
.venv/bin/python scripts/study_preferences.py
cmp build/preferences.csv doc/preferences.csv
.venv/bin/python scripts/audit_preferences.py
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_preferences.py tests/test_fusion.py
```

Le premier appel calcule les choix et la confiance sans ouvrir les références CHIRP. Le second ajoute les tests réservés. La colonne candidate vaut zéro en cas d'abstention. Les indices sont locaux à la grille du profil cible. Les colonnes margin et test_score donnent les scores minimaux. free_pass nourrit la calibration, test_pass vérifie les limites physiques et le bénéfice pondéré. confidence, pooled et cross_confidence sont les trois estimations. Les champs vides indiquent une donnée non applicable ou non mesurée.
