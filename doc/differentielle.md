# V8 expérimentale — prédire la variation de réponse en boucle fermée

**Résultat.** Sur les trois journaux AOS Mini, la courbe de consensus prédit mieux la variation de réponse que l'hypothèse d'une réponse inchangée dans huit comparaisons orientées sur huit. L'erreur médiane vaut 53,56 % de la variation mesurée. Le résultat le plus fragile atteint 99,03 %. Les huit comparaisons réutilisent les mêmes vols et les mêmes deux profils. Cette expérience justifie de poursuivre l'identification différentielle. Elle ne valide pas de nouvelles valeurs de PID dans le Tuning Advisor.

[Identification](../scripts/differential.py) · [Banc](../scripts/study_differential.py) · [Résultats](differential.csv) · [Tests](../tests/test_differential.py) · [Optimisation V7](optimisation-robuste.md) · [Optimisation hybride V9](hybride.md) · [Étude initiale](identification-boucle-fermee.md)

## 1. Question et protocole

À partir du vol A et des rapports de gains configurés entre A et B, prévoir la différence complexe de réponse à la consigne entre les deux profils. Les mesures de B ne servent ni à l'ajustement de A ni au choix de la courbe prédite. Les balayages CHIRP servent exclusivement à la notation. Les modèles et variantes ont été développés sur ce corpus déjà étudié. Il faudra une validation externe sur de nouveaux vols.

Le banc reprend les plages Acro sans saturation des sept journaux modernes, les contrôles d'horloge et les fenêtres disjointes de 1 024 trames des expériences précédentes. Le lacet de `8.bbl` reste exclu, son canal D étant absent. Les eRPM interviennent dans la sélection des fenêtres communes aux bancs. La régression utilise seulement consigne, gyro et contributions P, I, D et F.

- **Découpage historique.** Numéroter les blocs de deux secondes modulo cinq. Les groupes 0, 1 et 2 servent à identifier, soit 2 096 fenêtres–axes pour 20 couples journal–axe. Le groupe 4 sert à vérifier le réglage de départ sur les fenêtres dont la consigne présente au moins 5 °/s d'écart type.
- **Rotations.** Décaler circulairement les trois groupes d'apprentissage quatre fois. Chaque modèle utilise environ 60 % des fenêtres. Le consensus a donc accès collectivement à toutes les plages Acro du vol source. Un ajustement unique sur 100 % des fenêtres sert de contrôle. Seul le découpage historique reçoit un score de prédiction Acro sur le groupe 4.
- **Références indépendantes de l'ajustement.** Contrôler les deux balayages de chaque journal avec le même traitement que la V7. Noter les écarts sur les fréquences communes entre 5 et 60 Hz. Pour les changements de profil, il reste 25 fréquences en roulis et 28 en tangage. Les fréquences exclues par le contrôle CHIRP ne participent pas à la note. La sélection du consensus emploie la bande source entière.

## 2. Modèle différentiel

Après centrage et fenêtre de Hann, noter R la consigne, Y le gyro, E = R − Y et F le feedforward enregistré. À chaque fréquence, projeter les contributions P et I sur E, et −D sur Y. On obtient les coefficients complexes P₀, I₀ et B. Le signe de B tient compte de la dérivation de la mesure. Poser C = P₀ + I₀ et G la chaîne physique inconnue.

    Y = G [C (R − Y) − B Y + F] + perturbations
    W = C R + F
    L = G / [1 + G (C + B)]
    Y ≈ L W
    H = L C

L est estimé directement par Σ conj(W)Y / Σ |W|². H décrit le suivi d'une injection qui ne passe pas par le feedforward RC. On conserve une variante instrumentale, Σ conj(R)Y / Σ conj(R)W. Les deux coïncident si F est nul. Une perturbation corrélée aux commandes du pilote peut biaiser les deux estimations.

Pour des variations relatives p, i, d des trois gains, on calcule

    ΔC = p P₀ + i I₀
    ΔB = d B
    J = L [(1 − H) P₀, (1 − H) I₀, −H B]
    ΔH = J · [p, i, d] / [1 + L (ΔC + ΔB)]

J donne les sensibilités locales. La dernière équation referme la boucle pour un changement fini sous hypothèse de linéarité locale et de dynamique inchangée. Elle évite d'identifier séparément moteurs et cellule. Le dénominateur est essentiel ici. Sur AOS Mini, D passe de 26 à 8 en roulis et de 44 à 13 en tangage, ou inversement. On écarte la courbe entière si le module du dénominateur descend sous 0,1 sur une fréquence ou si un calcul manque. Le test ne certifie pas la stabilité hors bande.

### Pourquoi régulariser

Sur les huit comparaisons, seulement zéro à trois fréquences par source et axe atteignent une cohérence de 0,5 entre W et Y. La division brute à faible excitation produit des réponses extrêmes. On ajuste donc H par une famille de réponses de second ordre à gain statique unitaire et retard pur.

    H₀(f) = exp(−2πj f τ) / [1 + 2ζ j f/f₀ + (j f/f₀)²]

La grille explore f₀ de 6 à 80 Hz par pas de 2 Hz, ζ de 0,20 à 1,50 par pas de 0,05 et τ de 0 à 10 ms par pas de 0,5 ms. Pour la cohérence quadratique c, chaque écart quadratique complexe reçoit le poids `c / (max(0,05, 1−c) × max(0,01, |H|²))`. La courbe ajustée remplace H et L devient H₀/C. Les zones peu excitées dépendent fortement de cette hypothèse de forme.

Le banc mesure aussi la dispersion en retirant successivement un cinquième des blocs d'apprentissage. La variante atténuée multiplie ΔH par `|ΔH|² / (|ΔH|² + variance)` avec la variance jackknife complexe. Cette estimation n'est pas un intervalle de confiance calibré.

### Consensus entre découpages

Prédire cinq courbes de variation avec les cinq rotations, puis retenir la courbe dont la somme des distances euclidiennes complexes aux autres est minimale. Ce médoïde conserve une courbe entière, avec son amplitude et sa phase. Exiger quatre courbes finies au minimum. Une abstention reçoit le score de la variation nulle pour les comparaisons entre profils. Ce procédé a été ajouté après observation de la sensibilité aux blocs retenus. Les cinq rotations sont corrélées.

## 3. Résultats

La mesure principale est `100 × ‖ΔH prédit − ΔH mesuré‖₂ / ‖ΔH mesuré‖₂`. Elle tient compte du déphasage. Une prévision de variation nulle vaut 100 %. Plus le score est faible, meilleure est la prévision. Il ne s'agit pas d'un pourcentage d'amélioration du pilotage.

| Méthode | Erreur médiane sur les huit changements | Meilleure que la variation nulle |
|---|---:|---:|
| [Ensemble V7](robust.csv) | 175,80 % | 0/8 |
| V8 brute, changement fini | 336,89 % | 0/8 |
| V8 brute avec atténuation jackknife | 221,35 % | 0/8 |
| V8 régularisée, découpage historique | 74,75 % | 6/8, dont une abstention parmi les deux autres |
| V8 régularisée, toutes les fenêtres ensemble | **50,53 %** | 7/8 |
| V8 régularisée, consensus des cinq rotations | 53,56 % | **8/8** |

La comparaison la plus directe avec la V7 utilise le découpage historique. L'ajustement unique sur tout le vol obtient la meilleure médiane. Son erreur maximale atteint 122,50 %, contre 99,03 % pour le consensus. Une rotation prise isolément peut atteindre 702,08 %. La dispersion impose de conserver les résultats par vol.

### Les huit changements de profil

A est le journal AOS Mini du 7 septembre 00, B celui du 18 septembre 00, C celui du 18 septembre 01. A et B ont les mêmes gains. Les trois gains de roulis et les trois gains de tangage changent simultanément entre A ou B et C.

| Sens | Axe | Historique | Tout le vol | Consensus | Variation de l'erreur de suivi prévue | Mesurée |
|---|---|---:|---:|---:|---:|---:|
| A → C | Roulis | Abstention | 74,51 % | 83,37 % | +8,53 % | +9,75 % |
| A → C | Tangage | 157,16 % | 122,50 % | 70,08 % | +1,07 % | +10,56 % |
| B → C | Roulis | 99,03 % | 98,33 % | 99,03 % | +7,57 % | +9,04 % |
| B → C | Tangage | 60,58 % | 54,09 % | 60,58 % | +17,99 % | +9,29 % |
| C → A | Roulis | 77,14 % | 45,98 % | 45,27 % | −15,27 % | −8,89 % |
| C → B | Roulis | 72,36 % | 46,97 % | 46,54 % | −15,27 % | −8,29 % |
| C → A | Tangage | 37,23 % | 29,16 % | 37,23 % | −13,56 % | −9,55 % |
| C → B | Tangage | 44,24 % | 38,88 % | 44,24 % | −13,56 % | −8,50 % |

Les deux dernières colonnes comparent la variation relative de la norme de `1 − H` sur la bande commune. Un signe positif indique une dégradation du suivi. Le consensus donne le bon sens huit fois, avec des écarts d'amplitude parfois importants. En A → C sur le tangage, la dégradation prévue atteint à peine le dixième de celle observée.

**Sensibilité aux répétitions.** En conservant la même prévision et les mêmes fréquences valides, on peut comparer les deux balayages de A ou B aux deux de C séparément dans chaque sens. Le consensus bat la variation nulle dans 30 des 32 combinaisons. Les deux échecs concernent le roulis B → C, avec des scores allant de 97,32 à 100,58 % selon les balayages. Sur ce cas, le faible avantage observé sur les moyennes ne se reproduit pas de manière fiable. Les colonnes `repeat_best`, `repeat_worst` et `repeat_wins` détaillent ce contrôle. Il réutilise les mêmes mesures.

À gains inchangés entre A et B, la variation complexe mesurée représente encore 9,41 à 11,86 % de la réponse initiale. La variation de la norme d'erreur de suivi atteint 0,76 à 1,16 % en valeur absolue. Ces contrôles donnent un ordre de grandeur de la variabilité entre vols. Ils ne suffisent pas à fixer un seuil de décision.

### Contrôle du réglage initial

Sur les 20 couples journal–axe, la régularisation réduit l'erreur relative médiane de réponse face aux CHIRP de 158,78 à 36,94 % avec un gain dans les 20 cas. Sur les fenêtres Acro réservées, l'erreur de reconstruction de Y par H R + L F passe de 80,42 à 80,07 %, avec 16 gains sur 20. La majeure partie de l'erreur Acro subsiste. Les perturbations, la faible excitation et les variations de régime limitent la portée des conclusions.

## 4. Reproduction

```bash
mkdir -p build
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_differential.py > build/differential.csv
cmp doc/differential.csv build/differential.csv
.venv/bin/python scripts/study_differential.py --frequencies > build/freq8.csv
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_differential.py
```

Dans le CSV, sélectionner `changed == 1` pour les huit changements. Les lignes `source == target` servent au contrôle initial. Les autres lignes à gains constants comparent A et B. Les colonnes `linear`, `iv`, `exact` et `shrunk` évaluent les variantes brutes. Les colonnes `smooth` et `stable` donnent la réponse régularisée et sa variante atténuée. `policy` compte une abstention comme variation nulle. `pooled` utilise toutes les fenêtres en un ajustement et `consensus` choisit la rotation `medoid` (0 à 4). Un champ vide indique une mesure non définie. L'export par fréquence permet de recalculer la note de consensus à partir des parties réelles et imaginaires.

## 5. Conséquence pour les réglages

La V8 reste expérimentale et indépendante du Tuning Advisor. Le sens d'un changement important et simultané de six gains ne valide ni une variation d'un seul cran ni une optimisation autonome. Le prochain test utile est une évaluation à paramètres figés sur un autre appareil, avec répétitions à réglage constant et changement isolé de P, I ou D. Les prévisions doivent être enregistrées avant d'examiner les réponses cibles.
