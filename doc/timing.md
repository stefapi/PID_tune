# V15 expérimentale — délais, télémétrie ESC et accélération prévisible

**Décision.** Sur les journaux AOS Mini, la principale amélioration du transfert vient de la calibration de l'amplitude d'un prédicteur fréquentiel. Le délai variable apporte un gain modeste au modèle physique. Les essais ne permettent pas d'identifier un filtre ESC matériel unique ni de prédire l'effet causal d'un changement de PID.

[Modèles](../scripts/timing.py) · [Banc](../scripts/study_timing.py) · [Audit](../scripts/audit_timing.py) · [Tests](../tests/test_timing.py) · [V14](temporal.md) · [Séparation de la boucle PID V16](separation.md)

## 1. Comparaisons

Le banc conserve les fenêtres de vol libre sans CHIRP et la mesure temporelle V14 sur la moitié centrale des fenêtres de Hann, entre 5 et 45 Hz. Le modèle V13 par régime, recalculé dans ce protocole, sert de référence. Les entrées V15 ne nécessitent aucune tension batterie. Le fichier 8.bbl redevient exploitable sur deux axes.

- **Groupes réservés.** Sept journaux, 20 couples journal–axe. Les groupes de deux secondes de reste 0, 1 ou 2 modulo 5 servent à l'ajustement, les autres au contrôle.
- **Vol entier réservé.** Trois journaux AOS Mini compatibles, six paires orientées sur trois axes. Chaque modèle est appris sur les seuls groupes d'apprentissage du vol source. Aucun délai ni coefficient du prédicteur ne dépend du gyroscope cible. Le test inverse le signe de ce dernier et vérifie que toutes les prédictions restent identiques.
- **Calibration exploratoire.** Une expérience distincte utilise le gyroscope du début de la cible. Les résultats se comparent uniquement sur la partie restante.

La métrique d'énergie expliquée vaut 100 × (1 − somme des erreurs au carré / somme des mesures au carré). Elle devient négative quand la prédiction est moins bonne que zéro. On moyenne les scores individuels à poids égal. La moyenne des erreurs relatives ne se déduit donc pas de la moyenne des énergies expliquées. Les 18 transferts partagent trois vols et ne sont pas indépendants.

## 2. Délais apparents

Les entrées sont les contrastes moteur signés selon le mélangeur identifié sur la source. On utilise les commandes moteur en pourcentage et les eRPM au carré. La sortie est la dérivée discrète du gyroscope. Le banc recherche un décalage fractionnaire par rotation de phase, avec un pas de 0,25 ms. Le gain réel positif est ajusté analytiquement à chaque point. Les délais explorés vont de 0 à 12 ms pour la commande et de −8 à 12 ms pour la télémétrie vers l'accélération. Les décalages négatifs sont permis pour le diagnostic hors ligne.

[Les 300 ajustements](delays.csv) couvrent cinq chemins et trois niveaux de commande (ensemble, bas et haut). Les deux régimes sont séparés par la médiane de la commande moyenne de la source. Les valeurs suivantes résument les 20 ajustements globaux de chaque chemin, en millisecondes.

| Chemin | Minimum | Médiane | Maximum | Largeur médiane de la plage proche |
|---|---:|---:|---:|---:|
| Commande → eRPM², deux pôles possibles | 0 | 2,50 | 5,25 | 2,63 |
| Couple issu des eRPM → accélération | 1,50 | 3,13 | 5,50 | 1,00 |
| Même chemin après compensation du pôle rapide | 1,50 | 3,25 | 6,25 | 1,00 |
| Commande → accélération, ajustement direct | 0 | 6,88 | 8,75 | 1,63 |

Les colonnes low et high encadrent les délais dont le score spectral d'apprentissage est à moins de 0,5 point du meilleur ajustement. Cette plage indique une ambiguïté du modèle. La finesse de la grille ne mesure pas la précision de l'horloge. Les délais des chemins ne s'additionnent pas directement car les modèles de dynamique diffèrent. Les chemins body et corrected conservent les termes de réaction et d'amortissement du modèle V13 en remplaçant son retard entier.

## 3. Filtrage et variation avec la charge

Le chemin commande → eRPM² comprend un passe-bas discret du premier ordre de constante 5 à 80 ms. La variante motor permet un second pôle de 1 à 5 ms ou sa désactivation. Le pôle rapide est une hypothèse sur le lissage de la télémétrie. Il peut aussi absorber une partie de la dynamique moteur. La compensation inverse n'agit que sur la bande étudiée. La variante variable réajuste conjointement gain, retard et pôles par régime sur la source.

| Prédiction du contraste eRPM² sur vol réservé | Erreur relative | Énergie expliquée |
|---|---:|---:|
| Un pôle global | 42,72 % | 81,04 % |
| Deux pôles possibles, globaux | 42,87 % | 80,88 % |
| Un pôle par régime | 38,90 % | 83,68 % |
| Deux pôles possibles par régime | 38,99 % | 83,58 % |

Un pôle par régime améliore 16 transferts sur 18 face au pôle global. Le second pôle ne procure pas de gain moyen sur cette tâche. Les données ne permettent pas d'attribuer le gain des régimes au seul délai.

## 4. Accélération prévisible sans calibration cible

Les [résultats détaillés](timing.csv) comprennent 532 comparaisons. Les prédicteurs de Wiener apprennent une réponse complexe par fréquence sur la source avec une régularisation de 0,02 après normalisation des colonnes. Ils utilisent le contraste eRPM², la commande, ou les deux. Ce sont des reconstructions hors ligne en boucle fermée. La commande dépend déjà du retour gyroscopique. Un bon score ne prouve donc pas que le modèle physique est juste ni que sa réponse persisterait après modification des PID.

| Accélération sur vol entier réservé | Erreur relative | Énergie expliquée | Corrélation |
|---|---:|---:|---:|
| V13 | 74,08 % | 44,15 % | 0,686 |
| Retard global réajusté | 74,12 % | 44,15 % | 0,683 |
| Retard par régime | 73,86 % | 44,56 % | 0,684 |
| Retard et compensation du filtre par régime | 73,65 % | 44,86 % | 0,686 |
| Wiener eRPM² | 69,07 % | 46,34 % | 0,776 |
| Wiener commande | 61,13 % | 52,61 % | 0,905 |
| Wiener conjoint | 58,86 % | 54,96 % | 0,915 |

Le prédicteur conjoint améliore 14 transferts sur 18 face à la référence physique. Il explique 86,66 % sur les groupes réservés du même journal mais seulement 54,96 % entre vols. Sur le pire transfert de tangage, la corrélation reste à 0,923 malgré une énergie expliquée de −70,27 %. Le diagnostic rétrospectif oracle_gain ajuste un scalaire positif sur toute la cible. Il rapporte 83,89 % en moyenne pour le modèle conjoint. Ce chiffre exploite les réponses du test et sert seulement à isoler l'erreur d'amplitude. Aucun de ces scores ne fixe un plafond théorique.

## 5. Calibration de l'amplitude en début de vol

Cette expérience a été ajoutée après examen des transferts. Pour chaque paire et axe, le premier tiers arrondi vers le bas des groupes de deux secondes présents dans la cible sert à ajuster un seul multiplicateur positif par moindres carrés. Le reste des groupes sert au test, sans recouvrement. Les filtres et délais restent gelés. Les [résultats appariés](calibration.csv) comparent les deux méthodes sur les mêmes fenêtres tardives.

| Modèle | Énergie expliquée sans ajustement | Avec calibration | Transferts améliorés |
|---|---:|---:|---:|
| V13 | 42,88 % | 42,16 % | 9/18 |
| Retard et filtre par régime | 43,87 % | 42,57 % | 9/18 |
| Wiener commande | 53,45 % | 81,64 % | 15/18 |
| Wiener conjoint | 56,04 % | 83,73 % | 14/18 |

Pour le prédicteur conjoint, l'erreur relative passe de 58,30 à 39,07 %. Sur les dix transferts à PID identiques pour l'axe, l'énergie expliquée passe de 83,28 à 83,51 %. Sur les huit transferts à PID différents, elle passe de 21,98 à 84,01 %. Ces huit transferts concernent tous le roulis ou le tangage du journal 20250918_aosmini_01.bbl. Les conditions propres à ce vol sont confondues avec le changement de profil. Pour distinguer ces effets, il faudrait des répétitions indépendantes des deux profils. Le Tuning Advisor reste inchangé.

## Reproduction

```bash
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_timing.py
for file in delays timing calibration; do cmp "build/$file.csv" "doc/$file.csv"; done
.venv/bin/python scripts/audit_timing.py
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_timing.py tests/test_temporal.py
```

Les constantes slow et fast et les décalages sont exprimés en millisecondes. Dans delays.csv, explained est une fraction spectrale d'apprentissage. Dans les deux autres fichiers, explained_pct est un pourcentage temporel de test. RMSE et MAE utilisent les unités de la sortie, en °/s² pour l'accélération, et en contraste des eRPM bruts divisés par 1 000 puis élevés au carré pour rpm_squared.
