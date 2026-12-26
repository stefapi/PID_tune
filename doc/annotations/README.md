# Relecture indépendante des événements

Ces sept fiches vierges couvrent 52 plages continues en Acro libre, soit 1 998 983 trames. Elles ne contiennent aucune prédiction. Le protocole porte sur les gestes de la consigne. La confirmation d’un défaut mécanique, d’un rebond autonome ou du propwash demande des preuves supplémentaires.

## Constituer les jeux

1. Réserver avant calibration tous les journaux d’une même machine pour l’évaluation finale. L’Apex 5 peut servir de réserve si les identités physiques sont confirmées. Les règles actuelles ont déjà été examinées sur le corpus. Prévoir aussi des vols inédits pour une évaluation réellement indépendante.
2. Donner à chaque lecteur une copie distincte de la fiche et du journal. Fournir les mêmes consignes de lecture. Ne pas partager entre lecteurs les notes locales, les diagnostics ou le rapport de détection. Conserver les originaux des deux lectures et le journal d’arbitrage séparément.
3. Inscrire un pseudonyme différent dans chaque champ `reviewer`. Dans **Courbes**, afficher les trois consignes d’axe et les gaz du mélangeur. Ne pas consulter le gyro pour choisir les gestes. Parcourir **toutes** les sections, même sans manœuvre. Les curseurs affichent l’indice natif de trame et le temps du journal.
4. Ajouter les événements dans la liste `events` de chaque section. Les trames sont numérotées à partir de zéro dans la session entière. La borne `first` est incluse et `stop` est exclue. Les champs `start_us` et `end_us` donnent les temps des première et dernière trames incluses. Ne modifier aucune borne.
5. Passer `reviewed` à `true` après la lecture de chaque section. Une liste vide atteste une section négative uniquement après cette étape. Aucun événement ne peut traverser une coupure.

Exemple fictif d’entrée dans `events`

```json
{"frame": 15342, "kind": "stop", "axis": "roll", "direction": 1, "regime": "low"}
```

| Geste | Axe et sens | Trame à relever |
|---|---|---|
| `stop` | `roll`, `pitch` ou `yaw`, signe initial −1 ou 1 | Retour au neutre durable après rotation rapide |
| `reverse` | Même convention | Premier franchissement du zéro lors d’une inversion franche sans maintien au neutre |
| `throttle` | `gas`, 1 pour hausse et −1 pour baisse | Premier franchissement d’une variation de 20 points en 200 ms, une fois par mouvement continu |

Pour harmoniser la lecture, prendre comme repères de rotation rapide 150 °/s et de neutre ±40 °/s pendant 60 ms. Qualifier les gaz dans les 150 ms de part et d’autre de l’ancre. Utiliser `low` si le minimum atteint 5 % ou moins, sinon `held` si l’étendue reste sous 10 points, sinon `variable`. Utiliser `unknown` si la donnée manque. Signaler les hésitations dans un champ libre `note` sur l’événement. Elles seront arbitrées manuellement.

## Comparer puis arbitrer

Dans l’environnement du projet, pour un nouveau journal, générer une fiche avec la commande suivante. Un fichier existant est protégé contre l’écrasement.

```sh
python scripts/review_events.py vol.bbl --session 1 --prepare vierge.json
```

Mesurer les désaccords sur les lectures indépendantes. Comparer plusieurs tolérances temporelles exploratoires. La valeur de 10 ms ci-dessous illustre la syntaxe.

```sh
python scripts/review_events.py vol.bbl --agreement A.json B.json --tolerance-us 10000 > accord.json
```

Les entrées `only_a` et `only_b` sont des désaccords à examiner sur les signaux. Une différence de famille, de sens ou de régime donne deux entrées. Examiner également les gestes appariés ambigus. Rédiger une troisième fiche complète avec les décisions d’arbitrage et leur justification. Fixer la tolérance et le rappel minimal avant de dépouiller la réserve. Conserver les critères et la répartition par machine avec le rapport.

```sh
python scripts/review_events.py vol.bbl --score arbitrage.json --tolerance-us 10000 > score.json
```

Le calcul compare la détection brute à l’arbitrage sans lire les décisions SQLite. L’appariement est chronologique, un à un dans chaque plage, à famille, axe, sens et régime identiques. La première paire admissible est retenue. Cela maximise le nombre de paires à tolérance fixée sans minimiser nécessairement les écarts de temps. Le rapport donne l’écart absolu médian des paires, les trames manquées et les faux positifs. Les scores globaux et par famille, axe et régime indiquent les effectifs, la précision et le rappel avec intervalles de Wilson à 95 %. Une proportion sans dénominateur reste indéterminée (`null`). Ces intervalles descriptifs ignorent les corrélations entre gestes d’un même vol. Publier séparément les résultats de chaque appareil.
