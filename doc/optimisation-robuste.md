# V7 expérimentale — optimisation des PID sous incertitude

[Optimiseur](../scripts/robust.py) · [Banc de validation](../scripts/study_robust.py) · [Résultats détaillés](robust.csv) · [Tests](../tests/test_robust.py) · [Incertitude V6](incertitude.md) · [Identification différentielle V8](differentielle.md)

## Ce que le banc mesure

Le banc cherche un changement local de P, I et D sur un axe à la fois. Il compare deux décisions sur la même grille, puis les vérifie avec les mêmes scénarios sur des gestes réservés. Les vols fournissent les consignes, le feedforward, l'initialisation du gyro et de l'intégrale, les sorties moteur utilisées pour reconstruire les marges disponibles et les eRPM qui décrivent le contexte. Le rejeu simule les nouvelles vitesses en maintenant les autres axes à leur contribution enregistrée.

Les PID candidats restent internes au banc. Les journaux ne contiennent aucun essai contrôlé de ces candidats. Les résultats des rejeux donnent des variations **simulées**. Une vérification distincte confronte la prédiction du modèle aux variations effectivement enregistrées lors de changements de profil.

## Recherche et critères

1. Reprendre les fenêtres Acro sans CHIRP des sept journaux modernes et les blocs de deux secondes de la V6. Dans chaque cycle de cinq blocs, trois servent à identifier, le quatrième à choisir et le dernier à tester. Retenir en sélection et en test les fenêtres d'écart type de consigne ≥ 5 °/s. Exiger au moins trois fenêtres actives dans chaque lot.
2. Construire cinq modèles à partir de l'apprentissage seul. Les deux premiers sont la V4 et la V6 pondérée. Les trois suivants réestiment la chaîne en retirant successivement un tiers des blocs. Si les deux bornes du filtre D dynamique sont renseignées, ajouter les ajustements aux fréquences extrêmes. Rejeter un mélangeur incohérent, un ajustement non physique ou une boucle initiale de rayon spectral ≥ 1.
3. Pour chaque gain entier positif, explorer la valeur enregistrée et ses deux voisines à environ 5 % (arrondi à l'entier, au moins une unité). Écarter les variations dépassant 10 %. Les combinaisons admises donnent 8 ou 26 alternatives par cas sur le corpus. Le plafond de 10 % a été ajouté après un premier essai où un seul cran représentait 33 % d'un petit gain de lacet. Ce choix exploratoire reste à confirmer sur de nouveaux journaux.
4. Injecter une accélération synthétique dans la bande 5–45 Hz, normalisée fenêtre par fenêtre au RMS estimé par la V6. Les signes opposés d'un même tirage et le rejeu sans perturbation donnent trois scénarios par modèle en sélection (graine 7). Les candidats partagent chaque tirage. Le résidu V6 inclut aussi du bruit et des erreurs de modèle. Son injection constitue un test de sensibilité, sans prétendre reproduire le vent.
5. Mesurer la RMSE entre vitesse simulée et consigne après 100 ms dans chaque fenêtre. Pour chaque scénario, le gain de suivi vaut 100 × (1 − RMSE candidate / RMSE initiale). Exiger un gain d'au moins 0,1 %, aucune hausse de la fraction de saturation moteur et au plus 2 % de hausse du RMS de D. Les pôles de la boucle linéarisée doivent rester dans le cercle unité et conserver 90 % de leur distance radiale minimale initiale au cercle. Ces seuils sont des hypothèses du banc.
6. Le choix nominal maximise le gain sous ces contraintes sur la seule V4 sans perturbation. Le choix robuste maximise le gain minimal sur tous les scénarios admissibles simultanément. Conserver les PID initiaux quand aucun changement ne passe. Figer les deux choix avant de tester.

En test, quatre tirages supplémentaires (graines 17, 23, 31 et 43), leurs opposés et le rejeu sans perturbation donnent 45 ou 63 scénarios. Un second passage utilise la borne V6 à 80 % du résidu V4 lorsqu'elle existe. Sa calibration partage les blocs de sélection, sans intervenir dans le choix. Ce niveau de couverture du résidu ne représente pas une probabilité de stabilité des PID.

## Résultats sur les vols réels

Sur les 20 couples journal–axe du banc V6, trois ont trop peu de fenêtres actives en sélection ou en test. En tangage sur Apex5, l'une des réestimations donne un gain non positif. Le banc s'abstient sur ces quatre cas. Le lacet de `8.bbl` reste hors périmètre comme en V6.

| Sur les 16 cas évaluables | Nominal | Robuste |
|---|---:|---:|
| Changements sélectionnés | 16 | 11 |
| Changements satisfaisant tous les critères en test | 6 | 6 |
| Changements échouant en test | 10 | 5 |
| Changements avec borne disponible | 13 | 8 |
| Changements passant le test et la perturbation à la borne | 4 | 4 |

**La sélection robuste élimine cinq échecs et conserve les six mêmes succès simulés.** Les cinq autres échecs montrent la limite de la grille de scénarios. Sur le FlipMini du 8 septembre, le pire suivi en roulis se dégrade de 6,37 %. Sur AOS Mini du 18 septembre, journal 00, le suivi simulé progresse en roulis et tangage mais le taux de saturation augmente respectivement de 0,030 et 0,009 point. La contrainte de saturation suffit à rejeter ces deux cas.

Le premier test, avec le seul tirage 17 et son opposé, confirmait sept choix robustes. L'extension à quatre tirages fait échouer le roulis AOS Mini du 18 septembre, journal 01. Le pire gain simulé y passe de +0,57 % à −0,36 %. Les résultats définitifs utilisent les quatre tirages. Le plafond de 10 % sur les petits gains n'avait pas changé le nombre de succès lors du premier test.

| Cas robustes passant les deux tests | Gain minimal au RMS estimé | Gain minimal à la borne |
|---|---:|---:|
| FlipMini du 8 septembre, lacet | 2,64 % | 0,26 % |
| AOS Mini du 18 septembre, 01, lacet | 3,03 % | 1,60 % |
| 8.bbl, roulis | 1,10 % | 0,48 % |
| 8.bbl, tangage | 1,95 % | 0,67 % |

Deux autres choix, en lacet sur Apex5 et sur AOS Mini du 18 septembre 00, passent au RMS estimé. Le nombre de blocs de calibration est insuffisant pour tester leur borne. Une borne indisponible reste une information manquante.

### Même réglage de départ sur un autre vol

Le banc conserve les variations choisies sur la source et les rejoue sur les modèles et les gestes réservés de la cible. Il exige les mêmes identifiants de drone, carte et firmware, des PID identiques sur l'axe concerné et au moins trois fenêtres de test. L'ajustement des modèles sur la cible sert à changer de simulateur. Les choix restent figés.

Sur huit paires orientées AOS Mini, la méthode robuste s'abstient deux fois et cinq des six modifications passent le test. La méthode nominale en propose huit et cinq passent. Seules trois modifications robustes disposent d'une borne sur la cible. Une seule passe aussi à cette amplitude. Plusieurs comparaisons réutilisent les mêmes vols.

### Changement de profil réellement enregistré

Après avoir figé les choix Acro, le banc ouvre les CHIRP réservés des trois journaux AOS Mini. Il impose au modèle source les rapports des PID réellement enregistrés dans le journal cible, indépendamment du choix de l'optimiseur. Il compare la variation complexe de réponse prédite et la variation mesurée entre 5 et 60 Hz. La partie au-delà de 45 Hz est extrapolée. Le score est la norme de leur différence divisée par la norme de la variation mesurée, en pourcentage. Prédire une réponse inchangée donne 100 %.

Sur les huit comparaisons orientées avec changement simultané de six gains de roulis et tangage, la moyenne des réponses des modèles réduit l'erreur dans les huit cas. La médiane descend de 193,34 % pour la V4 à 175,80 % pour l'ensemble. **Aucune prédiction ne bat la variation nulle.** Les quatre comparaisons à profil identique donnent par construction 100 %. Le corpus ne valide donc ni la précision des gains simulés, ni le bénéfice en vol d'une modification retenue.

## Décision et reproduction

Conserver la V7 comme outil de recherche. Pour qualifier une recommandation, il manque une comparaison indépendante avec répétitions à réglage constant et changement isolé d'un gain. Le Tuning Advisor reste inchangé.

```bash
mkdir -p build
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_robust.py > build/robust.csv
cmp doc/robust.csv build/robust.csv
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_robust.py
```

Le [CSV](robust.csv) distingue les décisions locales (`evaluated`), les rejeux sur une autre cible (`transfer`) et les comparaisons fréquentielles (`changed profile`, `same profile`). Les colonnes `*_validation`, `*_test` et `*_stress` rapportent le gain minimal de suivi sur l'ensemble des scénarios, même pour le choix nominal. Les colonnes `*_d_pct` et `*_clip_pp` donnent les plus fortes variations de D en pourcentage et de saturation en points de pourcentage. Les colonnes `*_pass` exigent tous les critères. Les champs vides correspondent à une abstention ou une mesure indisponible.
