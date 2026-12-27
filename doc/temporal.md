# V14 expérimentale — accélération angulaire dans le domaine temporel

**Décision.** Conserver la V13 comme référence physique. Les corrections non linéaires par régime moteur méritent un contrôle sur d'autres appareils, surtout en tangage. Les corrections de tension, traînée et sillage n'apportent pas de gain moyen supplémentaire entre vols. Aucune nouvelle optimisation PID ni modification du Tuning Advisor.

[Modèle](../scripts/temporal.py) · [Banc](../scripts/study_temporal.py) · [Audit](../scripts/audit_temporal.py) · [360 mesures agrégées](temporal.csv) · [Tests](../tests/test_temporal.py) · [V13](risk.md) · [Délais et prédictibilité V15](timing.md)

## Protocole

Six des sept fichiers du dossier Blackbox fournissent les quatre eRPM et le canal batterie. Le fichier 8.bbl n'a pas de tension. Chaque fichier retenu permet une comparaison sur trois axes entre groupes disjoints de deux secondes. Les groupes de reste 0, 1 ou 2 modulo 5 servent à l'apprentissage, les autres au contrôle interne. Les fenêtres de vol libre excluent les CHIRP et exigent une marge moteur positive.

Pour le transfert, chaque modèle source prédit séparément les fenêtres de chaque autre vol compatible, sans réajustement. Seuls les trois journaux AOS Mini ont des homologues de même appareil, firmware, filtrage et cadence compatible. Cela donne six paires orientées et trois axes, donc 18 comparaisons corrélées. Les vols FlipMini ont des filtrages différents et l'Apex5 est isolé.

La référence V13 utilise les deux modèles locaux ajustés par niveau de commande moteur. La V14 régresse leur erreur temporelle par moindres carrés régularisés sur des termes ajoutés successivement. Chaque terme est normalisé par sa norme sur l'apprentissage. La pénalité vaut 0,25 et les coefficients de traînée sont contraints à être dissipatifs.

| Variante | Termes ajoutés |
|---|---|
| rpm | Contraste signé des eRPM au cube et produit du contraste quadratique par le régime moyen instantané |
| voltage | Contrastes linéaire et quadratique multipliés par la variation relative de tension |
| aero | Traînée proportionnelle au régime et traînée quadratique, avec la consigne filtrée à 10 ms comme approximation de la vitesse |
| v14 | Interactions du couple avec la chute de régime, puis du couple et de la consigne avec la reprise en présence d'un sillage résiduel |

Le décodeur indique une unité brute pour vbatLatest. La variable utilisée vaut la mesure divisée par la médiane de l'apprentissage, moins un. Une sensibilité résiduelle à la tension après prise en compte des eRPM ne prouverait pas une causalité électrique.

L'indicateur de sillage multiplie deux termes positifs. Le premier mémorise sur 120 ms le déficit de régime par rapport à un lissage de 80 ms. Le second mesure la remontée au-dessus du lissage de 20 ms. Les filtres repartent à chaque fenêtre. Le sous-ensemble « reprise » dépasse le 75e percentile des maxima centraux de l'apprentissage. Il ne dispose d'aucune annotation indépendante de propwash.

## Comparaison temporelle

L'accélération observée est la différence première du gyroscope multipliée par la cadence. Mesures et prédictions utilisent la même bande 5–45 Hz, le même fenêtrage de Hann et une reconstruction temporelle par transformée inverse. La moitié centrale est corrigée du poids de Hann pour limiter les effets de bord. Aucun décalage n'est optimisé sur la cible. Le délai et l'amortissement viennent du modèle source. Cette reconstruction hors ligne dépend des eRPM mesurés et de la commande enregistrée. Elle ne prédit pas les futurs eRPM d'un réglage PID différent.

![Comparaison temporelle des accélérations](temporal.svg)

Illustration en tangage pour la première paire compatible, sur la fenêtre de plus forte reprise choisie par télémétrie moteur. Les statistiques suivantes utilisent toutes les fenêtres et pondèrent également les comparaisons. L'erreur relative est le rapport des normes euclidiennes de l'erreur et de la mesure. La V13 est recalculée sur les mêmes échantillons, ce qui explique l'écart avec son ancien score spectral.

| Variante | Erreur relative | RMSE en °/s² | MAE en °/s² | Corrélation | Gains face à V13 |
|---|---:|---:|---:|---:|---:|
| V13 | 74,08 % | 213,15 | 97,27 | 0,686 | — |
| rpm | 73,97 % | 212,89 | 97,12 | 0,687 | 10/18 |
| voltage | 74,12 % | 213,37 | 97,60 | 0,686 | 10/18 |
| aero | 75,52 % | 217,55 | 99,04 | 0,673 | 9/18 |
| V14 complète | 75,67 % | 218,56 | 99,88 | 0,671 | 8/18 |

| Erreur relative | V13 | rpm | V14 complète |
|---|---:|---:|---:|
| Roulis | 63,90 % | 64,37 % | 65,39 % |
| Tangage | 74,76 % | 73,75 % | 78,28 % |
| Lacet | 83,60 % | 83,78 % | 83,34 % |
| Reprises, tous axes | 77,46 % | 77,08 % | 78,72 % |
| Contrôle interne aux six journaux | 72,42 % | 72,41 % | 74,84 % |

En tangage, la variante rpm améliore cinq transferts sur six. L'ajout des termes de traînée dégrade particulièrement cet axe. La consigne filtrée peut mal représenter la vitesse réelle pendant les manœuvres.

## Intensité des perturbations

Un contrôle exploratoire supplémentaire prédit la valeur RMS de l'erreur V13 par fenêtre. Deux régressions sur le logarithme de cette amplitude emploient le contexte V5, la seconde y ajoute le maximum de l'indicateur de sillage. L'erreur absolue moyenne entre vols passe de 69,49 à 69,82 °/s², et de 79,43 à 79,60 °/s² sur les reprises. Les colonnes context_mae et wake_mae se répètent par variante car elles décrivent le même résidu V13. Ce résultat porte sur cet indicateur indirect et ce corpus restreint.

## Reproduction

```bash
mkdir -p build
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_temporal.py > build/temporal.csv
cmp doc/temporal.csv build/temporal.csv
.venv/bin/python scripts/audit_temporal.py
.venv/bin/python scripts/plot_temporal.py > build/temporal.svg
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_temporal.py tests/test_flight_risk.py
```
