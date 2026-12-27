# V24 expérimentale — prévision du gyro avant sélection des PID

[Modèles](../scripts/forecast.py) · [Banc](../scripts/study_forecast.py) · [Tests](../tests/test_forecast.py) · [V23](aerodynamics.md) · [Identification fréquentielle et Kalman V25](observer.md)

**Décision.** Le modèle hybride prédit mieux le gyro que le maintien de la dernière mesure sur les 84 comparaisons locales. Le simulateur physique seul reste peu fiable à court terme. Aucun des sept choix locaux et des trois choix en transfert de la V23 ne satisfait le double contrôle proposé ici. Le Tuning Advisor reste inchangé.

## Protocole causal

Le banc utilise les plages de vol libre sans CHIRP des sept journaux. Les fenêtres de 1 024 points sont réparties par groupes temporels de deux secondes. Les restes 0 à 2 de la division du numéro de groupe par cinq servent à apprendre les modèles, le reste 3 à qualifier les candidats et le reste 4 au test local. Chaque vol AOS Mini sert aussi de cible entière aux modèles des deux autres vols. L’identification et la qualification en transfert utilisent les sources seules. Le profil de contrôle enregistré sur la cible est connu au moment de simuler sa trajectoire.

Chaque fenêtre démarre avec environ 100 ms d’historique. Une prévision part ensuite toutes les 5 ms jusqu’à la dernière origine qui permet de tester les quatre horizons. Les durées sont arrondies au nombre entier d’échantillons le plus proche. Les mesures après l’origine servent uniquement à calculer les erreurs ou à mettre à jour une prévision ultérieure. Un test modifie simultanément tous les canaux futurs et vérifie l’invariance des prévisions déjà émises. Les origines se recouvrent et ne sont pas des répétitions indépendantes.

La référence hold conserve le dernier gyro. La projection open_loop conserve les commandes moteur. La projection physics recalcule les commandes avec la rétroaction PID, le mixer et les quatre moteurs, à consigne et gaz constants. Les régimes futurs sont simulés avec les retards identifiés, ainsi que les deux contributions au lacet et la correction aérodynamique bornée de la V23. L’état des filtres D est amorcé sur les 20 dernières ms. Le ralenti, la tension et les facteurs TPA, Anti-Gravity et I-term Relax restent à leur valeur de départ. Le D utilise sa valeur de base. Le feedforward futur est nul sous l’hypothèse de consigne constante. Cette projection simplifie donc le firmware, notamment pour 8.bbl qui active D-Max.

## Identification locale et adaptation

Une régression ridge par axe prédit directement les variations du gyro aux quatre horizons. La variante signals utilise l’écart à la consigne, les variations de consigne et de gyro sur 5 et 20 ms, la somme PIDF, I, D et le gyro courant. Le modèle global ajoute les quatre projections physiques calculées à l’origine. Les entrées sont normalisées par leur norme sur l’apprentissage. La pénalité vaut 0,03.

La variante local ajuste les résidus du modèle global séparément par régime, avec une pénalité de 0,4. Elle revient au modèle global en dessous de 100 origines ou de trois groupes d’apprentissage distincts. Les catégories sont appliquées dans l’ordre suivant.

1. Un épisode compatible avec du propwash nécessite une baisse des gaz d’au moins cinq points par rapport à une des cinq mesures précédentes espacées de 20 ms, une vitesse angulaire inférieure à 200 °/s et une oscillation d’au moins 4 °/s. L’indicateur est la RMS des normes de quatre différences secondes du gyro espacées d’environ 2,5 ms. Il ne prouve pas la présence de propwash.
2. La rotation rapide commence à 200 °/s en norme sur les trois axes.
3. Le freinage et l’accélération correspondent à une variation de cette norme d’au moins 8 °/s en 20 ms. En dessous de ce seuil, une variation des gaz de deux points suffit à classer la phase selon son signe.
4. Le régime stable regroupe les autres origines.

La variante adaptive suit par axe l’écart entre la variation mesurée et la prévision physique à 5 ms qui vient d’arriver à échéance. Elle utilise l’écart courant et deux moyennes exponentielles de constantes de temps 15 et 60 ms pour corriger les quatre horizons. La pénalité ridge vaut 0,1. Les états sont remis à zéro à chaque fenêtre. Les coefficients sont appris hors ligne. Les écarts incluent aussi les erreurs de modèle, le bruit et les gestes non anticipés. Le modèle combined additionne les corrections locale et adaptative au modèle global.

## Résultats

[Prévisions par source, cible, axe et horizon](forecast.csv). Chaque valeur du tableau est la médiane des erreurs RMS en °/s des 21 couples vol–axe du test local. Les médianes sont calculées séparément.

| Horizon | Dernier gyro | Moteurs constants | Boucle fermée | Signaux seuls | Global | Local | Adaptatif | Combiné |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 5 ms | 3,38 | 3,81 | 3,80 | 1,57 | 1,75 | 1,68 | 1,74 | 1,68 |
| 10 ms | 6,29 | 7,10 | 6,73 | 2,70 | 2,69 | 2,64 | 2,69 | 2,65 |
| 20 ms | 10,97 | 13,06 | 9,31 | 3,77 | 3,71 | 3,74 | 3,68 | 3,75 |
| 50 ms | 22,62 | 30,19 | 18,02 | 9,86 | 9,67 | 10,19 | 9,68 | 10,19 |

La boucle fermée améliore la projection à commandes constantes dans 83 cas sur 84. Elle bat le dernier gyro dans 41 cas. La correction locale améliore le modèle global dans 62 cas, l’adaptation seule dans 48 et leur combinaison dans 59. À 50 ms, le modèle global obtient une meilleure médiane que la combinaison. Les signaux seuls sont déjà très prédictifs à 5 ms. La précision du modèle combiné ne démontre donc pas que la simulation des moteurs est correcte.

[Diagnostics par régime](regime_forecast.csv). À 10 ms, en rotation rapide, la médiane des RMS calculées sur les trois axes passe de 5,37 °/s avec le modèle global à 4,09 avec le modèle local. En freinage elle passe de 5,87 à 5,94. Sur 20 148 origines locales, seules 85 correspondent au critère de propwash. Cinq journaux en contiennent dans le test local et un seul dispose d’assez d’exemples pour un ajustement spécifique. L’amélioration sur ces épisodes reste à démontrer.

## Qualification des candidats

[Décisions et motifs de refus](forecast_gate.csv). Les dix candidats sont les choix pondérés figés de la V23. La V24 ne relance pas leur optimisation. Le contrôle proposé exige sur chaque axe modifié et à chacun des quatre horizons une baisse d’au moins 5 % de la RMS face au dernier gyro et un gain dans une majorité stricte des groupes temporels, avec au moins trois groupes. Les deux sources doivent satisfaire séparément les conditions en transfert. Ces seuils sont expérimentaux.

Le premier contrôle porte sur le prédicteur hybride. Après comparaison des modèles, un second contrôle a été ajouté sur la boucle physique seule pour éviter qu’une régression sur les traces ne masque ses erreurs. Les deux doivent réussir sur les groupes de sélection. Cette règle a été élaborée sur ce corpus et devra être confirmée sur de nouveaux journaux.

| Test réservé | Hybride | Physique |
|---|---:|---:|
| Local, 7 vols × 3 axes × 4 horizons | 81/84 | 7/84 |
| Transfert, 6 paires orientées × 3 axes × 4 horizons | 60/72 | 2/72 |

Sur les groupes de sélection, le contrôle hybride seul laisserait passer quatre candidats locaux et un transfert. Aucun ne passe aussi le contrôle physique complet. Sur le test local, la boucle physique passe 0, 0, 1 et 6 contrôles sur 21 à respectivement 5, 10, 20 et 50 ms. Les manœuvres rares et amples peuvent améliorer la RMS globale sans améliorer la majorité des groupes. À 50 ms, 15 couples atteignent la baisse de 5 %, mais seulement six satisfont aussi la condition de majorité.

Les colonnes hybrid et physical décrivent la sélection. Les colonnes hybrid_test et forecast_test décrivent respectivement le contrôle hybride et le double contrôle sur les données réservées. La colonne v23_simulation rappelle le résultat simulé antérieur et n’intervient pas dans la sélection. Un indice nul conserve le réglage initial. Même une bonne prévision du gyro avec les PID enregistrés ne vérifie pas l’effet d’autres gains. Aucun nouveau PID n’a été testé en vol.

## Reproduction

```bash
export OPENBLAS_NUM_THREADS=1
.venv/bin/python -W error::RuntimeWarning scripts/study_forecast.py
for file in forecast_gate forecast regime_forecast; do cmp build/$file.csv doc/$file.csv; done
PIDCORE_CORPUS=1 .venv/bin/pytest -q -W error::RuntimeWarning tests/test_forecast.py
```
