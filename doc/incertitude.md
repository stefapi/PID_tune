# V6 expérimentale — incertitude et pondération des fenêtres Acro

**Décision.** Conserver la dynamique [V4](airframe.md) comme référence et lui associer l'estimation d'erreur V6 à titre diagnostique. Sur un autre vol, l'estimation tenant compte des régimes moteur bat celle fondée sur les consignes seules dans les 24 comparaisons. Pondérer l'identification améliore 12 comparaisons sur 24. Ces résultats ne justifient pas de modifier les conseils PID.

[Modèle](../scripts/uncertainty.py) · [Banc](../scripts/study_uncertainty.py) · [Résultats par axe](uncertainty.csv) · [Tests](../tests/test_uncertainty.py) · [Étude V5](couplages.md) · [Optimisation robuste V7](optimisation-robuste.md)

## 1. La pondération améliore-t-elle la dynamique ?

Le banc reprend les plages Acro sans CHIRP des sept journaux du banc V5. Le D du lacet manque dans `8.bbl`, ce qui laisse 20 couples journal–axe et six journaux complets en rejeu à trois axes. Les transferts utilisent les paires orientées compatibles des trois journaux AOS Mini et des deux FlipMini. Les répétitions par axe, par source et par cible partagent des données.

| Mesure médiane, plus faible si meilleure | V4 uniforme | V6 pondérée | Comparaisons gagnées |
|---|---:|---:|---:|
| Erreur d'accélération sur le test historique | 78,37 % | 79,09 % | 9/20 |
| Erreur d'accélération en validation croisée | 71,21 % | 71,12 % | 15/20 |
| Erreur d'accélération sur un autre vol | 73,86 % | 75,30 % | 12/24 |
| RMSE de vitesse en rejeu simultané | 6,00 °/s | 6,04 °/s | 9/18 |

Dans les cinq plis par journal et axe, le modèle pondéré gagne 22 fois sur 35 en roulis, 19 sur 35 en tangage et 19 sur 30 en lacet. Les gains sont modestes et certaines dégradations importantes. En tangage sur AOS Mini du 18 septembre, journal 00, l'erreur augmente de 12,29 points sur le test historique. Une fenêtre très dynamique peut cumuler une erreur absolue élevée et une forte information sur le gain moteur.

### Protocole

- Les fenêtres disjointes restent dans leur bloc de deux secondes. Les blocs numérotés modulo cinq servent à apprendre (0 à 2), calibrer (3) et tester (4). La calibration et le test retiennent les fenêtres dont la consigne de l'axe a un écart type d'au moins 5 °/s. Les 2 096 fenêtres–axes d'apprentissage incluent aussi les phases calmes. Le test historique compte 160 fenêtres–axes.
- La validation croisée indépendante de la calibration réapprend toute la pondération sur quatre groupes et teste le cinquième, par rotation. Le score est la moyenne quadratique des cinq erreurs relatives. Pour les transferts, on fige le modèle historique et la calibration du journal source avant de traiter toutes les fenêtres actives du journal cible.
- Les erreurs de dynamique sont **toujours non pondérées** sur les mêmes fenêtres pour les deux variantes. On mesure le rapport des normes spectrales du résidu et de l'accélération observée entre 5 et 45 Hz. Le rejeu V5 sans corrections supplémentaires mesure la vitesse après 100 ms. Il conserve les consignes, le feedforward et le collectif enregistrés. Cette expérience vérifie le réglage de départ.

### Calcul des poids

1. Reprendre le modèle V4 par axe. Au sein du seul apprentissage, répartir les blocs par rotation en trois sous-ensembles. Réestimer la dynamique sur deux et mesurer sur le troisième le RMS du résidu d'accélération en °/s², corrigé de l'énergie de la fenêtre de Hann. Seuls la cadence et les signes moteur du modèle global interviennent dans ces réestimations.
2. Ajuster sur ces résidus hors échantillon une régression régularisée de `log(1 + RMS)`. Les six entrées V5 sont la moyenne et l'écart type du régime collectif, les deux pics d'écart à son lissage causal à 60 ms et les RMS des consignes et de leurs différences. Une seconde régression se limite aux consignes. La référence constante est la médiane des résidus transformés.
3. Noter p la prédiction logarithmique ramenée à zéro si négative et m sa médiane d'apprentissage. Le poids vaut `clip(exp(2 × (m − p)), 0,25, 4)`. Cette approximation d'une pondération par l'inverse de la variance limite le rapport des poids à 16. Aucune fenêtre éligible n'est supprimée.
4. Multiplier chaque spectre explicatif et sa cible par la racine du poids avant d'ajuster gain, retard et paramètres de cellule propres à l'axe. Les modèles du mélangeur, de la propulsion en amont et des PID restent identiques. L'effectif pondéré `(Σw)² / Σ(w²)` représente en médiane 69,9 % du nombre initial de fenêtres. Il mesure la concentration des poids, sans corriger la corrélation temporelle.

## 2. Peut-on estimer l'erreur sur une nouvelle fenêtre ?

La prédiction décrit l'amplitude de l'erreur de reconstruction sur une fenêtre enregistrée. Elle utilise les consignes et les eRPM de cette fenêtre, sans son gyro. Le gyro sert à mesurer l'erreur réalisée. Les valeurs ci-dessous sont les médianes des erreurs absolues moyennes sur l'échelle logarithmique. Les deux dynamiques utilisent le même estimateur de contexte.

| Résidu évalué | Constante | Consignes | Consignes et régimes | Gains face aux consignes |
|---|---:|---:|---:|---:|
| V4, test | 0,590 | 0,607 | 0,448 | 18/20 |
| V6, test | 0,615 | 0,616 | 0,436 | 18/20 |
| V4, transfert | 0,697 | 0,640 | 0,546 | 24/24 |
| V6, transfert | 0,694 | 0,646 | 0,544 | 24/24 |

## 3. Que couvre la borne supérieure ?

L'objectif est de couvrir simultanément toutes les fenêtres actives d'un bloc dans 80 % des blocs. Pour chacune des deux dynamiques, prendre le maximum par bloc de calibration de l'écart entre résidu logarithmique observé et prédiction p. Sur B blocs, retenir la valeur de rang `ceil(0,8 × (B + 1))` dans les maxima triés, en commençant à 1. Ajouter cet écart à p, borner à zéro puis revenir en °/s² avec `expm1`. La borne fixe suit la même procédure avec p nul.

Sous quatre blocs de calibration actifs, le rang dépasse l'effectif disponible. Le banc laisse alors la borne vide. Il reste 14 cas internes sur 20 et 17 transferts sur 24. La couverture agrège les occurrences de blocs par axe et par paire. Les cibles réutilisées comptent plusieurs fois.

| Dynamique et évaluation | Blocs couverts, fixe | Blocs couverts, adaptative | Perte fixe | Perte adaptative |
|---|---:|---:|---:|---:|
| V4, test | 65/86 | 69/86 | 0,361 | 0,227 |
| V6, test | 66/86 | 69/86 | 0,366 | 0,241 |
| V4, transfert | 433/535 | 447/535 | 0,310 | 0,248 |
| V6, transfert | 432/535 | 448/535 | 0,316 | 0,251 |

La perte de quantile pénalise les dépassements et les bornes excessives. Pour chaque bloc, d est le maximum des différences logarithmiques entre observation et borne. La perte vaut `max(0,8 d, −0,2 d)`, moyennée par cas puis résumée par la médiane. Sur les transferts V6, la borne adaptative améliore cette perte dans 15 cas sur 17.

**Limite importante.** Les 83,7 % de couverture en transfert V6 masquent 158/204 en roulis, 240/279 en tangage et 50/52 en lacet. En roulis, du journal AOS Mini 01 du 18 septembre vers le 00 du 7 septembre, seuls 7 blocs sur 18 sont couverts. Les conditions de pilotage et de charge peuvent changer entre vols. La couverture observée ne garantit aucun niveau sur un nouvel appareil. Cette borne porte sur le RMS du résidu, sans quantifier l'incertitude d'un gain PID ni la stabilité d'un réglage modifié.

## 4. Reproduction et inspection des fenêtres

```bash
mkdir -p build
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_uncertainty.py > build/uncertainty.csv
cmp doc/uncertainty.csv build/uncertainty.csv
.venv/bin/python scripts/study_uncertainty.py --windows > build/windows6.csv
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_uncertainty.py
```

Le CSV principal distingue test interne (`source == target`) et transfert. Les colonnes `*_limit` donnent la médiane des bornes en °/s², `*_covered` le nombre de blocs entièrement couverts et `groups` le dénominateur. Le second export contient une ligne par fenêtre et axe du découpage historique. `block` repère le bloc de deux secondes dans le journal. `weight` apparaît uniquement à l'apprentissage, `*_upper` uniquement en test si la calibration est disponible. Les valeurs `*_observed` servent au diagnostic a posteriori.
