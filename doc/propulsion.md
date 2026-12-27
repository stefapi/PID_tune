# Troisième modèle PID · mélangeur, eRPM et boucle temporelle

**Décision.** Conserver ce modèle au banc. La variante instrumentale prédit mieux le changement de profil que le prédicteur de variation nulle dans 3 cas sur 8. Les trois succès ont la même source AOS Mini. Le modèle structuré précédent réussissait dans 2 cas sur 8. La progression ne démontre pas qu’un changement individuel de PID améliorera le vol.

[Identification et simulation](../scripts/propulsion.py) · [Évaluation du corpus](../scripts/study_propulsion.py) · [93 comparaisons](propulsion.csv) · [Tests](../tests/test_propulsion.py) · [Générations précédentes](identification-boucle-fermee.md)

Suite de l’expérience · [Relation entre eRPM et accélération angulaire, par axe et par moteur](airframe.md).

## 1. Protocole

Les sept journaux modernes du dépôt contiennent des périodes Acro libres et des balayages CHIRP. Le modèle utilise les premières pour ajuster ses paramètres et simuler le vol. Les secondes servent uniquement à mesurer l’erreur fréquentielle après ajustement. Les deux journaux historiques sans consigne directe restent hors périmètre. Sur 21 couples vol–axe, le lacet de `8.bbl` est exclu car D est nul et sa trace est absente.

- Le banc ouvre les colonnes natives avec `Traces`. Il vérifie l’absence de recouvrement entre les plages libres et les balayages. Il écarte les données non finies, les contacts avec les limites moteur, les eRPM manquants ou nuls et les fenêtres refusées par le contrôle d’horloge de Welch.
- Chaque fenêtre retenue contient 1 024 trames, environ 0,51 s. On retient une fenêtre sur deux parmi celles de Welch pour éviter leur recouvrement. On supprime celles qui traversent la frontière d’un bloc de deux secondes à la cadence mesurée.
- Dans chaque cycle de cinq blocs, les trois premiers servent à l’identification, le quatrième à la présélection et le dernier au test. En présélection et en test, l’écart-type de consigne sur la fenêtre doit atteindre 5 °/s. Pour les 20 couples, le modèle physique utilise 2 096 fenêtres d’ajustement, 166 de présélection et 160 de test. Plusieurs axes partagent des trames. Les blocs ne garantissent pas l’indépendance des gestes ou des vols.
- Les fenêtres de test servent à vérifier la prédiction de la vitesse angulaire au réglage enregistré. La comparaison intervol applique ensuite les rapports des PID inscrits dans B au modèle identifié sur A. Les deux balayages de chaque session doivent satisfaire les mêmes critères que dans le [banc précédent](identification-boucle-fermee.md). La bande de notation est de 5 à 60 Hz. Les fréquences au-dessus de 45 Hz sont extrapolées.

## 2. Identification

À chaque axe correspond une commande U, somme des contributions signées P, I, D et F. Les quatre sorties moteur sont converties en pourcentage. Après soustraction du niveau commun, on déduit le signe de chaque branche par covariance avec U. Deux signes positifs et deux négatifs sont nécessaires. La projection sur cette direction donne la commande moteur différentielle M. La même projection sur les carrés des eRPM divisés par 1 000 avant élévation au carré donne le signal Z. Les gains absorbent les unités et le facteur de conversion entre régimes électrique et mécanique. Z reste un indicateur de couple.

Avec q représentant un retard d’une trame, f la cadence enregistrée, Δ = f(1−q) et a = exp(−1/(fτ)), le modèle local s’écrit

    M = m U
    Z = k (1−a)/(1−a q) M
    ΔY = b q^l (1 + c Δ) Z

Le banc estime les gains réels par moindres carrés complexes de 5 à 45 Hz, sur des fenêtres centrées et pondérées par Hann. Il explore τ de 1 à 80 ms et un retard de 1 trame à environ 6 ms. En lacet, il autorise une contribution supplémentaire liée à la variation du régime. En roulis et tangage, c vaut zéro. Les délais de télémétrie et du gyro ne sont pas séparables ici. La constante ajustée ne mesure donc pas le moteur seul.

Trois variantes sont conservées pour rendre les résultats négatifs visibles.

| Variante | Différence |
|---|---|
| `physical` | Ajustement direct des trois étages sur les fenêtres d’apprentissage |
| `instrumental` | Pour la dynamique de cellule, projection de Z et de l’accélération sur la consigne à chaque fréquence avant ajustement. Trois lacets refusés pour gain non positif. La réaction du pilote peut biaiser l’instrument. |
| `regime` | Ajustement physique sur la classe active la plus fréquente en apprentissage. Classes de commande moteur moyenne découpées à 20, 40 et 60 %, puis de dispersion de consigne à 5 et 50 °/s. Le test reste commun à toutes les variantes. |

Les classes sont une première approximation du régime. Elles ne constituent pas encore un appariement par geste, sens, tension et état initial. Les coefficients `mix_fit`, `rotor_fit` et `body_fit` représentent la part d’énergie expliquée sur les données utilisées pour l’ajustement. Avec la variante instrumentale, `body_fit` porte sur les projections.

## 3. Simulation et recherche locale

Le banc ajuste P sur l’erreur, la variation de I sur l’erreur et D sur la dérivée négative du gyro passée dans les étages PT du D. Les étages sont discrétisés à la cadence du journal. Pour le filtre dynamique de `8.bbl`, l’ajustement nominal utilise le milieu de la plage de coupure et le test de sensibilité ajoute ses deux extrêmes. La voie F enregistrée est rejouée pour les manœuvres libres. La réponse à l’injection simulée n’excite pas F.

La simulation temporelle recalcule à chaque trame le gyro, l’erreur, l’intégrale, la dérivée filtrée, le mélange et l’état du moteur. Elle initialise la vitesse et I avec la première trame et les autres états à zéro. Les 100 premières millisecondes ne comptent pas dans le score. La commande admissible est l’intersection des intervalles autorisés par les quatre moteurs, en conservant le résidu des commandes enregistrées après retrait de l’axe étudié. Cette approximation est conditionnée par le vol observé. Elle ne modélise pas la redistribution complète du mélangeur.

Le rayon spectral est calculé à partir du polynôme caractéristique de la boucle discrète linéarisée. Les tests comparent la solution fréquentielle à la récurrence temporelle, vérifient un cas instable, la saturation et la récupération d’un mélangeur et d’une constante moteur synthétiques. Un rayon inférieur à un indique uniquement la stabilité du modèle linéaire ajusté.

Pour chaque cas disposant des trois variantes et d’au moins trois fenêtres de présélection, le banc essaie chaque voisin entier de P, I et D séparément. Il exige sur tous les modèles une baisse de l’erreur RMS de suivi, sans hausse du taux de limitation ni du RMS de D, et un rayon spectral inférieur à un. Il maximise ensuite la plus petite amélioration relative parmi les variantes. Le meilleur voisin est rejoué sur les fenêtres de test sans nouvelle sélection. Les valeurs de réglage ne sont pas exportées comme conseils.

## 4. Résultats

| Variante | Couples évalués | Erreur médiane de G | Erreur médiane de suivi CHIRP | Meilleur que la consigne retardée en test libre | Meilleur que variation nulle en intervol |
|---|---:|---:|---:|---:|---:|
| Modèle structuré précédent | 20 | 41,1 % | 57,4 % | non mesuré | 2/8 |
| Physique | 20 | 52,5 % | 72,3 % | 7/20 | 0/8 |
| Instrumentale | 17 | 39,5 % | 55,0 % | 9/17 | 3/8 |
| Par régime | 20 | 47,9 % | 67,9 % | 9/20 | 0/8 |

Les erreurs fréquentielles sont les médianes par couple de l’erreur complexe relative, puis la médiane des couples. Sur les **mêmes 17 couples** que la variante instrumentale, l’erreur de suivi du modèle structuré précédent est de **62,2 %**. La première méthode non paramétrique de l’étude précédente n’avait aucune prédiction exploitable avec changement de profil sur AOS Mini.

Le mélangeur physique explique 99,3 % de l’énergie différentielle en médiane sur l’apprentissage, la réponse des rotors 78,7 % et celle de la cellule 51,9 %. L’erreur s’accumule après le mélangeur. Les 20 modèles physiques sont linéairement stables au réglage de départ, mais deux constantes moteur atteignent la borne supérieure de 80 ms. En tangage sur le FlipMini du 7 septembre, le rejeu instrumental donne une erreur RMS de 98,2 °/s contre 3,9 °/s pour une simple consigne retardée. Les erreurs individuelles comptent autant que la médiane.

### Changement de profil sur AOS Mini

A7 et A18 sont les deux fichiers 00 des 7 et 18 septembre, B18 le fichier 01 du 18 septembre. L’erreur de variation compare la différence des réponses complexes simulées à celle des références CHIRP, en norme euclidienne sur les points communs. Une prédiction sans changement donne 100 %. Plus bas est meilleur.

| Source → cible | Axe | Physique | Instrumentale | Par régime |
|---|---|---:|---:|---:|
| A7 → B18 | Roulis | 419,65 % | 330,32 % | 261,72 % |
| A7 → B18 | Tangage | 189,88 % | 172,93 % | 206,21 % |
| A18 → B18 | Roulis | 259,27 % | 479,62 % | 178,98 % |
| A18 → B18 | Tangage | 200,58 % | 246,45 % | 191,39 % |
| B18 → A7 | Roulis | 199,46 % | 63,58 % | 171,60 % |
| B18 → A18 | Roulis | 181,89 % | 60,53 % | 155,28 % |
| B18 → A7 | Tangage | 228,17 % | 100,56 % | 186,98 % |
| B18 → A18 | Tangage | 209,73 % | 92,50 % | 169,99 % |

Les trois succès partent de B18. Les essais ne sont donc pas indépendants. Six gains varient ensemble et les conditions réelles ne sont pas identiques. Les références du corpus ont déjà servi à explorer plusieurs variantes et ne constituent plus une validation aveugle.

### Présélection des changements individuels

Sur 16 couples éligibles, 13 conservent au moins un voisin commun aux modèles, soit 21 voisins sur 96 essais. Pour le meilleur voisin de chaque couple, le bénéfice simulé minimal médian en présélection est de 1,029 %. Sur les 12 couples avec assez de fenêtres de test, 11 conservent les trois critères temporels en simulation. **Aucun de ces 11 résultats ne mesure l’effet d’un changement effectivement réalisé en vol.** La prédiction intervol est le contrôle le plus discriminant ici.

## 5. Limites et suite

Le banc ne reproduit pas toutes les non-linéarités de Betaflight. La limite I est absente des sept journaux. Le TPA, l’Anti-Gravity, D Max, les filtres adaptatifs et la réaction du pilote sont absorbés partiellement par les coefficients moyens. La bande du modèle n’autorise pas à conclure sur le bruit D à haute fréquence. Le classement expérimental ne mesure ni les températures ni la robustesse réelle aux perturbations.

La priorité est de dissocier le délai de télémétrie du délai physique, de vérifier le lien entre accélération et régime sur des gestes comparables, puis de mesurer la variabilité à réglage constant. Avant de qualifier un seul cran, confronter le modèle à des vols réservés où seul ce gain change, avec tension, matériel, profil et régime documentés. Le registre de production demeure vide.

## Reproduction et lecture du CSV

```bash
.venv/bin/python scripts/study_propulsion.py > build/propulsion.csv
cmp doc/propulsion.csv build/propulsion.csv
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_propulsion.py
```

Chaque ligne décrit une source, une cible, un axe et une variante. Les colonnes de rejeu temporel concernent toujours la source. Pour les agréger, garder seulement les lignes avec source et cible identiques. Le comparateur `delay_rmse` choisit son retard entre 0 et 50 ms sur l’apprentissage. Les colonnes `screened`, `best_gain_pct` et `simulated_repeat` sont communes aux variantes du même couple et ne doivent être comptées qu’une fois. Une case vide indique un résultat indisponible. Les refus d’identification sont signalés sur la sortie d’erreur.
