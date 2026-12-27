# V5 expérimentale — couplages et perturbations en vol Acro

**Décision.** Conserver la [V4](airframe.md) comme référence pour la dynamique. Les nouveaux termes dégradent la prédiction médiane sur un autre vol. En revanche, les variations du régime collectif aident à estimer l'amplitude de l'erreur sur une fenêtre. Cette information pourrait signaler les manœuvres où la simulation est peu fiable. Le Tuning Advisor reste inchangé.

[Modèle](../scripts/coupled.py) · [Banc](../scripts/study_coupled.py) · [Résultats détaillés](coupled.csv) · [Tests](../tests/test_coupled.py) · [Incertitude et pondération en V6](incertitude.md)

## Comparaison sur les vols du dépôt

Le banc utilise les plages de vol libre des sept journaux de `data/blackbox/chirp`. Il vérifie l'absence de recouvrement avec les CHIRP. Le canal D du lacet manque dans `8.bbl`. Son D configuré à zéro permet de reconstruire le mélangeur pour les deux autres axes. La qualification du lacet reste exclue comme en V4. On obtient 20 couples vol–axe et six journaux complets pour le rejeu simultané.

| Variante | Test historique | Validation croisée | Plis gagnés contre V4 | Autre vol | Transferts gagnés | Rejeu en °/s |
|---|---:|---:|---:|---:|---:|---:|
| V4 | 78,37 % | 71,21 % | — | 73,86 % | — | 6,00 |
| Couplages seuls | 78,59 % | 72,09 % | 29/100 | 74,65 % | 7/24 | 6,01 |
| Aérodynamique seule | 78,25 % | 72,16 % | 54/100 | 75,16 % | 11/24 | 6,17 |
| Ensemble | 77,43 % | 72,36 % | 37/100 | 75,29 % | 10/24 | 6,50 |

Les erreurs indiquées sont des médianes. Une erreur plus faible est préférable. Le modèle complet améliore six transferts sur huit en lacet (86,12 à 83,81 %), trois en tangage et un en roulis. En lacet il ne gagne que 9 plis sur 30 au sein des vols. Le choix de la variante par validation interne donne 76,71 % sur le test historique. Cette sélection n'a pas été qualifiée sur de nouveaux appareils.

- **Accélération** — norme de l'erreur spectrale divisée par celle de l'accélération issue du gyro, en pourcentage, de 5 à 45 Hz après centrage et fenêtrage de Hann. Les fenêtres actives ont un écart type de consigne d'au moins 5 °/s sur l'axe évalué. Les fenêtres Acro disjointes restent entièrement dans un bloc de deux secondes. Les blocs numérotés modulo cinq servent à l'apprentissage (0 à 2), à la sélection (3, minimum trois fenêtres actives, sinon V4) et au test (4).
- **Validation croisée** — réapprentissage sur quatre groupes et évaluation du cinquième, par rotation. La colonne `cv` est la racine de la moyenne des erreurs relatives au carré des cinq plis. Les 100 plis partagent des données d'apprentissage et des drones.
- **Transfert** — chaque modèle historique est figé puis évalué sur toutes les fenêtres actives d'un autre journal compatible en nom de drone, carte, firmware, signes du mélangeur et cadence (écart maximal de 0,02 %). Trois enregistrements AOS Mini et deux FlipMini donnent huit paires orientées par axe. Le calcul à la cadence source diffère de la référence de transfert V4 d'au plus 0,007 point. Les tests internes et les scores croisés V4 sont reproduits à la précision du CSV.
- **Rejeu** — RMSE de vitesse après 100 ms sur les fenêtres de test actives de chaque axe. Les quatre variantes partagent le même simulateur à trois axes. Le modèle complet gagne 7 des 18 comparaisons. Sur AOS Mini du 18 septembre, journal 00, un moteur au moins atteint la limite simulée sur 10,8 % des échantillons des fenêtres actives en lacet. Le maximum V4 tous journaux et axes confondus vaut 0,165 %.

### Les corrections aident-elles pendant les manœuvres ciblées ?

Les sous-groupes sont exploratoires. Ils sont définis sans le gyro et peuvent se recouvrir. Le CSV indique le nombre de fenêtres de chaque sous-groupe pour repérer les estimations peu étayées.

- **Plusieurs axes sollicités** (`multi`) — au moins deux consignes ont un écart type de 5 °/s ou plus sur la même fenêtre. En transfert, les couplages seuls portent l'erreur médiane de 73,65 à 74,45 % et gagnent 8 fois sur 24. Le modèle complet atteint 76,64 %.
- **Baisse rapide du régime** (`drop`) — le pic de baisse du régime moyen par rapport à son lissage à 60 ms dépasse le troisième quartile des pics des fenêtres actives d'apprentissage du vol source. En interne, les termes aérodynamiques seuls réduisent l'erreur de 76,34 à 75,46 % sur les 19 cas disponibles. En transfert, elle passe de 74,53 à 78,77 % avec 8 gains sur 24. Une baisse rapide ne suffit donc pas pour décider d'activer cette correction.

## Modèle de la dynamique

La référence associe la projection V3 en roulis, les coefficients individuels amortis en tangage et la réaction des rotors en lacet. On régresse ensemble les quatre commandes moteur différentielles sur les trois sommes P + I + D + F. Les trois lignes de signes doivent être équilibrées et orthogonales. Le calcul utilise uniquement les blocs d'apprentissage.

Soient Ω les trois consignes lissées à 10 ms pour approcher les vitesses sans introduire le gyro de test, w les eRPM divisés par 1 000, L leur moyenne, H = L − passe-bas à 60 ms de L. Les deux filtres sont causaux et réinitialisés à chaque fenêtre. T est la projection de w² sur chaque ligne de signes divisée par quatre et S celle de w sur le lacet. Pour l'axe j et ses deux suivants k et l dans l'ordre cyclique, les coefficients du CSV suivent cet ordre.

| Terme | Variable | Hypothèse testée |
|---|---|---|
| euler | rad(Ωₖ) Ωₗ | Couplage inertiel des rotations |
| spin | S Ω tangage, −S Ω roulis, 0 | Effet gyroscopique des rotors sur roulis et tangage |
| cross1, cross2 | Tₖ, Tₗ | Projection d'un effort moteur sur les autres axes |
| drag, quadratic | −L Ωⱼ, −rad(Ωⱼ absolu) Ωⱼ | Amortissement lié au régime et à la vitesse |
| wake, loading | H Ωⱼ, H Tⱼ | Effet transitoire d'une variation de charge collective |

Les deux premières hypothèses s'inspirent des équations du [modèle de dynamique du quadrirotor](https://www.cal-tek.eu/proceedings/i3m/2019/imaaca/007/pdf.pdf#page=3). Les gains effectifs ne donnent pas les inerties physiques. Les projections croisées peuvent aussi absorber une asymétrie déjà représentée en tangage.

Le banc ajuste les corrections au résidu V4 par régression réelle sur spectres complexes, avec pénalité de 0,25 après normalisation des colonnes à énergie unitaire. Les coefficients d'amortissement négatifs sont éliminés et le coefficient d'Euler est borné entre −1 et 1. Les projections de couple et le terme de charge suivent le retard moteur de l'axe récepteur. Toutes les corrections passent par le facteur d'amortissement V4.

Le rejeu remplace les consignes lissées par les vitesses simulées pour les couplages et les projections mesurées par les efforts rotor simulés. Il conserve la projection locale V4 pour chaque axe et approche S par T lacet / (2 L). Les quatre moteurs partagent une saturation à 0–100 %. Le gyro et l'intégrale initialisent chaque fenêtre. Les consignes, le feedforward, la commande collective et le régime moyen restent enregistrés. Cette simulation conditionnelle ne prédit donc pas comment le collectif changerait avec de nouveaux PID.

## Amplitude des perturbations

On estime séparément pour chaque variante le logarithme naturel de 1 + RMS du résidu d'accélération en °/s², corrigé de l'énergie de la fenêtre de Hann. Chaque ligne du tableau donne la médiane des erreurs absolues moyennes sur les fenêtres. Les scores sont en unités logarithmiques. Les gains sont comptés face aux consignes seules.

| Résidu et évaluation | Médiane constante | Consignes seules | Consignes et régimes | Gains |
|---|---:|---:|---:|---:|
| V4, test | 0,616 | 0,569 | 0,428 | 18/20 |
| V4, transfert | 0,648 | 0,630 | 0,567 | 22/24 |
| Ensemble, test | 0,636 | 0,604 | 0,425 | 18/20 |
| Ensemble, transfert | 0,656 | 0,638 | 0,545 | 23/24 |

Les trois estimateurs apprennent sur les fenêtres actives d'entraînement. La constante est la médiane du résidu transformé. Le modèle pilote utilise les RMS des consignes et de leurs différences successives sur les trois axes. Le modèle complet ajoute la moyenne et l'écart type de L ainsi que les pics positif et négatif de H. Les deux régressions utilisent une pénalité de 0,25 sur l'erreur quadratique moyenne et des variables standardisées sur l'apprentissage, limitées à quatre écarts types.

Ces grandeurs décrivent une fenêtre déjà enregistrée. Elles ne prévoient pas une rafale à venir. Le résidu mélange perturbations, erreurs du modèle, bruit de mesure et effets du contrôleur. Aucune mesure indépendante du vent ou du sillage ne permet d'attribuer l'erreur au propwash. Avant de pondérer les conseils PID, il faudrait vérifier la calibration des amplitudes sur un drone entièrement réservé et sur des manœuvres répétées à réglage constant.

## Reproduction

```bash
mkdir -p build
OPENBLAS_NUM_THREADS=1 .venv/bin/python scripts/study_coupled.py > build/coupled.csv
cmp doc/coupled.csv build/coupled.csv
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_coupled.py
```

Dans le CSV, filtrer sur `source == target` pour les tests internes, puis sur `variant` pour les médianes. Les colonnes `context`, `pilot` et `constant` concernent le résidu de la variante de la ligne. Les champs vides indiquent une mesure non effectuée.
