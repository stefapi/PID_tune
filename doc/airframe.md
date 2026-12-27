# Des régimes moteur à l’accélération angulaire

## Décision pour le banc

L’amélioration la plus reproductible concerne le **lacet**. Pour représenter le couple de réaction, la variation du régime donne de meilleurs résultats que la variation de son carré. En **tangage**, l’estimation d’un coefficient par moteur apporte un gain plus faible. En **roulis**, conserver la projection symétrique de la troisième génération. Ces choix sont des hypothèses pour le prochain essai sur d’autres vols. Ils restent hors du Tuning Advisor.

[Modèle](../scripts/airframe.py) · [Banc de test](../scripts/study_airframe.py) · [Résultats par session et en boucle fermée](airframe.csv) · [Transfert sans CHIRP](airframe-transfer.csv) · [Tests](../tests/test_airframe.py) · [Référence de troisième génération](propulsion.md) · [Couplages et perturbations en V5](couplages.md)

## 1. Pourquoi isoler la cellule

La troisième génération décompose la commande en trois étages. Une erreur de prédiction du gyro peut venir du mélangeur, de l’évolution des régimes ou de la relation entre les régimes et la rotation du drone. Le nouveau test fournit au dernier étage les quatre eRPM **réellement enregistrés**. Le modèle doit prédire la variation du gyro sans accéder à la réponse mesurée de la fenêtre pour sa prédiction. On teste ensuite la chaîne complète avec les régimes simulés.

Ce test mesure la capacité de reconstruction conditionnelle à partir des eRPM. Le gyro sert au calcul de la cible et à l’ajustement sur les blocs d’apprentissage. Les régimes sont eux-mêmes influencés par le contrôleur. Une bonne reconstruction ne démontre donc pas une relation causale indépendante des perturbations.

## 2. Modèles

On note wⱼ le champ eRPM du moteur j divisé par 1 000, sⱼ le signe de sa contribution déterminé sur l’apprentissage et Y le gyro filtré en °/s. Les coefficients sont des gains effectifs dans les unités du journal. Ils ne mesurent ni la poussée en newtons ni l’inertie absolue du drone.

    Z₂ = Σ sⱼ wⱼ² / 4       Z₁ = Σ sⱼ wⱼ / 4
    q = retard d’une trame   Δ = fréquence enregistrée × (1 − q)
    A = ΔY
    A_prévue = q^l × Δ/(Δ + λ) × [Σ bⱼ φ(wⱼ) + c ΔZ₁]

Le terme λ représente un amortissement linéaire de la vitesse angulaire. Le modèle est résolu en fréquence pour éviter d’utiliser le gyro de test comme entrée de calcul de l’amortissement. La composante c ΔZ₁ représente le couple associé aux accélérations et décélérations des rotors en lacet. Sa valeur est contrainte à être positive ou nulle dans la convention de signe du mélangeur.

| Variante | Hypothèse testée |
|---|---|
| `v3` | Référence physique historique. Projection symétrique de w² et, en lacet, dérivée de Z₂. |
| `reaction` | Lacet seul. Projection symétrique de w², dérivée de Z₁ et amortissement imposé à zéro. |
| `damped` | Projection symétrique de w², dérivée de Z₁ en lacet, amortissement libre sur la grille. |
| `individual` | Même famille, avec quatre coefficients de w². La composante collective et les deux contrastes orthogonaux à l’axe captent des écarts de contribution entre moteurs. |
| `linear` | Même famille symétrique avec w au lieu de w² pour tester la sensibilité au régime de fonctionnement. |

L’ajustement minimise l’erreur complexe de 5 à 45 Hz sur des fenêtres de Hann centrées. Une grille explore le retard de 1 trame à environ 6 ms et λ parmi 0, 5, 10, 20, 40, 80 et 160 s⁻¹. Pour chaque couple, le banc résout une régression réelle sur les spectres complexes. Les termes supplémentaires sont régularisés à 2 % de leur énergie, avec une pénalité additionnelle de 10 % de l’énergie du contraste principal pour les écarts par moteur. Les coefficients qui inversent le signe d’un moteur sont rejetés. Les pénalités sont expérimentales. La comparaison `reaction`–`v3` fait varier à la fois la dérivée et la régularisation du terme de réaction.

Un diagnostic distinct recherche aussi le décalage qui maximise la corrélation sur l’apprentissage entre −6 et +6 ms. Aucun optimum négatif n’apparaît sur ces données. Seuls les retards positifs entrent dans la simulation. Une valeur en bord de grille ne permet pas de séparer la latence de télémétrie du retard gyro.

La projection locale dans le simulateur reprend le gain de l’axe en maintenant les autres contrastes fixes. Le passage de Z₂ à Z₁ utilise la pente locale 1/(2 × régime moyen d’apprentissage). Les écarts par moteur ne sont donc pas rejoués comme quatre propulseurs indépendants dans la boucle. L’amortissement est inclus dans la récurrence temporelle, la fonction de transfert et le calcul des pôles. À λ nul, le banc précédent reproduit son CSV à l’identique.

## 3. Protocole sur données réelles

Les sept journaux modernes donnent 20 couples vol–axe. Le lacet de `8.bbl` reste exclu car la colonne D est absente. La sélection des trames est celle du [banc précédent](propulsion.md). Le nouveau test conserve ainsi les fenêtres Acro sans saturation détectée, sans rupture d’horloge et sans recouvrement avec un balayage.

L’erreur d’accélération publiée est **100 × ‖A_prévue − A‖₂ / ‖A‖₂** sur les coefficients spectraux de la bande, toutes les fenêtres du lot réunies. Plus bas est meilleur. 100 % équivaut en norme à prédire une accélération nulle. Ce chiffre n’est pas un taux de réussite. Les erreurs supérieures à 100 % sont conservées.

Trois mesures complètent la comparaison.

1. **Découpage historique.** Trois blocs sur cinq pour ajuster, un pour présélectionner, un pour tester. Les 160 fenêtres actives de test sont les mêmes qu’en troisième génération. La colonne `selected` indique le choix sur validation seule, avec repli sur la référence si moins de trois fenêtres de validation sont disponibles.
2. **Validation croisée par blocs.** Les cinq rôles de test tournent. À chaque tour, réajuster le modèle sur les quatre autres classes de blocs temporels de deux secondes. Chaque fenêtre active passe une fois en test. `cv_error` est la racine de la moyenne des erreurs relatives quadratiques par pli, multipliée par 100. `wins` compte les plis où la variante bat la référence. Les lots d’apprentissage se recouvrent.
3. **Transfert entre enregistrements.** Pour chaque paire de même nom, carte et firmware, appliquer les coefficients appris sur les trois blocs sur cinq du fichier source à toutes les fenêtres actives du fichier cible. Les eRPM de la cible suffisent pour la prédiction. Le gyro de la cible sert à la notation. Aucun balayage n’est analysé dans ce mode. Trois AOS Mini et deux FlipMini donnent huit directions de comparaison par axe. Le rapprochement des métadonnées ne certifie pas l’identité physique. L’ordre des rotors et le sens des axes sont supposés conservés.

## 4. Résultats

Les valeurs ci-dessous sont les médianes par axe. Les variantes par axe sont retenues après examen des résultats. Cette sélection reste exploratoire.

| Axe et variante | Erreur historique V3 → variante | Erreur croisée V3 → variante | Plis améliorés | Transfert V3 → variante | Transferts améliorés |
|---|---:|---:|---:|---:|---:|
| Roulis, coefficients individuels | 66,29 → 66,79 % | 64,21 → 64,19 % | 18/35 | 65,42 → 66,80 % | 3/8 |
| Tangage, coefficients individuels | 85,10 → 84,44 % | 73,67 → 71,55 % | 24/35 | 74,72 → 72,07 % | 7/8 |
| Lacet, réaction sans amortissement | 87,71 → 77,09 % | 91,21 → 81,73 % | 28/30 | 91,76 → 86,12 % | 8/8 |

En roulis, le modèle amorti symétrique retrouve la référence et les autres variantes ne donnent pas de gain reproductible. En tangage, le modèle individuel améliore cinq des sept résultats de validation croisée. En lacet, la variante sans amortissement améliore les six résultats. L’ajout de l’amortissement n’améliore pas la médiane croisée du lacet. Sur le transfert FlipMini du 8 vers le 7 septembre, le modèle de réaction reste à 103,39 % malgré son progrès.

### Détail du lacet

| Journal | Erreur croisée V3 | Réaction | Plis améliorés |
|---|---:|---:|---:|
| AOS Mini 07/09, 00 | 82,85 % | 78,15 % | 5/5 |
| Apex5 07/09 | 82,82 % | 67,18 % | 5/5 |
| FlipMini 07/09 | 92,36 % | 85,30 % | 5/5 |
| FlipMini 08/09 | 97,79 % | 94,36 % | 3/5 |
| AOS Mini 18/09, 00 | 108,83 % | 93,18 % | 5/5 |
| AOS Mini 18/09, 01 | 90,05 % | 74,79 % | 5/5 |

### Conséquence pour les réglages PID

Sur le lacet, l’erreur RMS médiane de rejeu temporel sur les fenêtres réservées passe de **3,58 à 2,35 °/s**. L’erreur médiane de suivi face au CHIRP réservé passe de **84,15 à 59,72 %**. Ces deux vérifications évaluent le réglage de départ. Le corpus ne fournit pas de changement isolé de PID lacet pour tester le bénéfice d’un autre réglage.

Sur les huit comparaisons AOS Mini avec changement simultané de six gains de roulis et tangage, seul le modèle symétrique amorti dépasse la prédiction de variation nulle dans deux cas. Les coefficients individuels ne gagnent aucun cas. Le choix automatique sur validation en gagne un seul. La variante instrumentale de troisième génération en gagnait trois, sur ce même corpus. Le gain de précision sur l’accélération ne suffit donc pas à valider un conseil de PID.

La vérification suivante devrait figer ces choix, mesurer la variabilité à réglage constant sur un nouvel appareil, puis comparer la variation prédite à la variation observée avec un seul gain modifié. Aucune valeur de réglage n’est activée par ce banc.

## 5. Reproduire les résultats

```bash
mkdir -p build
.venv/bin/python scripts/study_airframe.py > build/airframe.csv
.venv/bin/python scripts/study_airframe.py --transfer > build/airframe-transfer.csv
cmp doc/airframe.csv build/airframe.csv
cmp doc/airframe-transfer.csv build/airframe-transfer.csv
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_propulsion.py tests/test_airframe.py
```

Dans le premier CSV, garder les lignes `source == target` pour agréger les scores de l’accélération et du rejeu temporel. Les autres lignes réutilisent les coefficients source pour simuler un profil différent et noter la réponse face aux CHIRP réservés. Le second CSV mesure uniquement l’accélération prédite d’après les eRPM d’un autre enregistrement. Les deux fichiers ne mesurent donc pas la même chose.
