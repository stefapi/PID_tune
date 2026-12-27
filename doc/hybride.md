# V9 expérimentale — optimisation PID temporelle et fréquentielle

La V9 demande à chaque modification de gagner sur les gestes du pilote et sur la bande 5–60 Hz. La sélection se fait exclusivement sur les plages Acro. Les CHIRP servent ensuite à contrôler la sensibilité des résultats au modèle initial. Les journaux ne contiennent aucun essai contrôlé avec les valeurs choisies. Les bénéfices des candidats restent simulés.

[Optimiseur](../scripts/hybrid.py) · [Banc](../scripts/study_hybrid.py) · [Résultats historiques et transferts](hybrid.csv) · [Cinq découpages](hybrid-rotations.csv) · [Tests](../tests/test_hybrid.py) · [V7](optimisation-robuste.md) · [V8](differentielle.md) · [Identification multi-vol V10](identification-multivol.md)

## 1. Comment les deux modèles travaillent ensemble

Le banc conserve les fenêtres disjointes, les critères de qualité et les blocs de deux secondes de la V7. Le découpage historique affecte les blocs 0 à 2 modulo cinq à l'identification, le bloc 3 à la sélection et le bloc 4 au test. Les deux derniers lots demandent chacun au moins trois fenêtres d'écart type de consigne ≥ 5 °/s. Les PID sont optimisés axe par axe, sur la grille entière de la V7, avec un pas voisin de 5 % et un plafond de 10 % par gain.

La V8 utilisait cinq rotations qui, ensemble, voyaient tout le vol. Les réutiliser directement aurait exposé les manœuvres de test à l'optimiseur. La V9 construit donc cinq modèles fréquentiels **dans les seuls blocs d'identification**, en retirant successivement un cinquième de ces blocs. Chaque modèle fréquentiel voit environ 48 % du vol. Les cinq modèles sont corrélés. Leur accord décrit une dispersion expérimentale et ne fournit pas une probabilité de réussite.

Pour chaque candidat, le banc calcule trois améliorations relatives. Un chiffre positif indique une réduction de l'erreur.

1. **Rejeu temporel V7.** Réduction de la RMSE de suivi après 100 ms. La sélection prend le minimum sur cinq ou sept modèles physiques, sans perturbation puis avec deux perturbations opposées d'amplitude estimée par la V6. Elle conserve les contraintes de stabilité linéarisée et de marge radiale, de saturation moteur et d'effort D de la V7.
2. **Reconstruction fréquentielle des gestes Acro.** Réduction de la norme complexe du défaut de suivi sur les consignes et le feedforward enregistrés dans le lot de sélection, entre 5 et 60 Hz. La phase, la répartition de l'énergie entre fréquences et la réponse de la voie anticipatrice interviennent.
3. **Réponse à une injection.** Réduction de la norme de 1 − H sur la même grille, à poids uniforme et sans feedforward de consigne. Ce calcul sonde aussi les fréquences peu sollicitées par le pilote. Il dépend alors davantage de la régularisation V8.

Avec les notations de la V8, R désigne la consigne, F le feedforward, L la réponse en boucle fermée à une entrée de commande et H = L C. Pour les variations ΔC du PI et ΔB du retour dérivé, le calcul sur gestes donne

    Y = H R + L F
    ΔY = L [ΔC R − (ΔC + ΔB) Y] / [1 + L (ΔC + ΔB)]
    gain = 100 × (1 − ‖R − Y − ΔY‖₂ / ‖R − Y‖₂)

Le calcul sur injection utilise R = 1 et F = 0. Le banc exige une amélioration minimale de 0,1 % dans chaque scénario. Une fréquence mal conditionnée ou un score indéfini exclut le candidat. Il maximise le moins bon gain des trois critères. En cas d'égalité, il préfère le gain de la courbe de consensus, puis le gain temporel. Sans candidat admissible, il conserve les réglages initiaux.

Trois variantes partagent la grille et les mêmes contrôles temporels. La référence `v7` utilise le premier critère, la variante `acro` les deux premiers et `v9` les trois. Le seuil de 0,1 % et les autres contraintes sont des hypothèses de recherche.

## 2. Vérifications après sélection

Les choix sont figés avant le rejeu sur les gestes réservés. Le test temporel utilise les quatre tirages de la V7 et leurs opposés, avec un second passage à la borne d'incertitude V6 si elle existe. Le test fréquentiel Acro utilise les consignes et le feedforward des fenêtres réservées.

Le contrôle complémentaire remplace la réponse initiale H de chaque modèle par la moyenne de deux CHIRP concordants sur les fréquences valides. Il recalcule L = H / C et referme la boucle avec les mêmes rapports de PID. Un résultat positif dépend encore des contributions du contrôleur estimées en Acro. **Ce contrôle reste une simulation du candidat** et ne mesure aucune modification réelle de PID.

Le CSV rapporte le choix dans `*_change`, les minima en sélection dans `*_validation`, `*_spectral_min` et `*_frequency_min`. La colonne `*_votes` compte les réponses à l'injection favorables sur cinq. Les colonnes `*_test`, `*_spectral_test` et `*_anchored_min` donnent les minima après sélection. Le champ `*_joint_pass` exige le rejeu temporel et le test spectral Acro. Le champ `*_audit_pass` ajoute le contrôle sur réponse initiale mesurée. Le test à la borne `*_stress_pass` reste distinct et vide sans calibration suffisante.

## 3. Découpage historique

Sept journaux fournissent 20 couples journal–axe. Le lacet de `8.bbl` reste exclu, car la trace D manque. Trois cas ont trop peu de fenêtres actives et le tangage Apex5 donne un ajustement non physique. Sur les 16 cas évaluables, les contrôles ci-dessous comptent les modifications qui franchissent les étapes successives.

| Étape | V7 | Acro | V9 |
|---|---:|---:|---:|
| Modifications choisies | 11 | 11 | 3 |
| Rejeu temporel et spectral sur gestes réservés | 6 | 6 | 2 |
| Avec contrôle complémentaire sur la réponse initiale mesurée | 0 | 0 | 1 |

La variante Acro modifie deux choix de la V7 sans augmenter le nombre de succès. Le critère uniforme sur la bande réduit fortement la couverture. Il fait ressortir un compromis entre l'optimisation des gestes observés et celle d'une injection plus large.

| Choix V9 | Rejeu temporel | Spectre Acro | Injection avec H mesuré | Décision du banc |
|---|---:|---:|---:|---|
| Apex5, lacet | +2,43 % | +2,60 % | −0,35 % | Désaccord avec la réponse mesurée |
| AOS Mini du 18 septembre, 01, roulis | +0,40 % | +0,64 % | +0,31 % | Contrôles franchis, y compris à la borne V6 |
| 8.bbl, roulis | −0,79 % | +0,32 % | +0,12 % | Dégradation temporelle |

Sur les huit transferts à réglage de départ identique, la V7 et la variante Acro proposent six changements dont cinq passent les deux contrôles sur gestes. Aucun des trois choix V9 ne dispose d'une cible admissible à réglage identique dans ce banc. Il reste donc **zéro modification V9 testable en transfert** sur ce découpage.

## 4. Sensibilité aux fenêtres retenues

Décaler les blocs modulo cinq puis réestimer les modèles, les incertitudes, les contraintes et les choix sur chaque découpage. Chaque groupe sert une fois au test. Parmi les 100 couples journal–axe–découpage, huit manquent de fenêtres actives et quatre conduisent à un ajustement non physique. Le décalage 0 reproduit les 20 lignes locales du banc historique.

| Sur 88 cas évaluables | V7 | Acro | V9 |
|---|---:|---:|---:|
| Changements choisis | 65 | 63 | 15 |
| Rejeu temporel réussi | 45 | 45 | 12 |
| Rejeu temporel et spectral Acro réussis | 44 | 45 | 12 |
| Avec contrôle complémentaire sur la réponse initiale mesurée | 4 | 1 | 8 |
| Avec ce contrôle et le test à la borne V6 | 1 | 1 | 5 |

Le dernier critère n'est disponible que pour 51 choix V7, 49 choix Acro et 12 choix V9. Une borne absente empêche de conclure. La V9 s'abstient 73 fois sur 88. Le contrôle complémentaire porte sur un objectif explicitement optimisé par la V9. Sa meilleure performance sur cet objectif ne signifie pas que le suivi temporel s'améliore plus souvent.

**Concentration des résultats.** Les cinq découpages du roulis AOS Mini du 18 septembre, journal 01, retrouvent le même candidat et passent le contrôle sur réponse initiale mesurée. Le pire gain temporel par découpage varie de +0,40 à +1,00 %. Le test à la borne V6 échoue cependant deux fois sur cinq. Les trois autres succès au contrôle complémentaire concernent le lacet de l'Apex5 et des deux journaux FlipMini. Les découpages se recouvrent en apprentissage et réutilisent les mêmes balayages, ce qui exclut de les compter comme autant de vols indépendants.

## 5. Confrontation aux profils effectivement enregistrés

Cette vérification utilise les rapports de gains des journaux AOS Mini A, B et C définis dans [l'étude V8](differentielle.md). Les six gains de roulis et tangage changent simultanément entre A ou B et C. Ces changements dépassent la grille de recherche locale. Ils testent le modèle différentiel dans des conditions différentes de la sélection des candidats.

Le banc choisit le médoïde des cinq courbes de variation du vol source sur la bande entière, avant d'appliquer le masque des fréquences communes aux CHIRP. Il exige quatre courbes finies. L'erreur relative est le rapport entre la norme de l'écart de prédiction et celle de la variation complexe mesurée. Une réponse supposée inchangée donne 100 %.

| Modèle de variation | Erreur médiane | Meilleure que la variation nulle |
|---|---:|---:|
| Ensemble physique V7 | 175,80 % | 0/8 |
| V8 avec consensus utilisant collectivement tout le vol Acro | 53,56 % | 8/8 |
| V9 avec consensus limité aux blocs d'identification V7 | 74,82 % | 5/8 |

Le sens de variation de l'erreur de suivi est correct sept fois sur huit. En roulis A → C, la V9 prévoit une amélioration de 18,22 % alors que la réponse mesurée se dégrade de 9,75 %. L'erreur complexe atteint 581,19 %. Les scores `predicted_gain` et `measured_gain` sont positifs pour une amélioration, à l'inverse des colonnes de variation d'erreur V8. Sur les quatre contrôles à gains constants, la prévision de variation est nulle par construction.

## 6. Décision et reproduction

La V9 reste un banc de recherche. Le corpus ne démontre aucun bénéfice en vol des candidats retenus. Les gains simulés sont faibles et la généralisation des choix à un autre vol reste à établir. Pour séparer l'effet du volume d'apprentissage et celui de l'optimisation, il faudrait réserver des vols entiers pour le test et disposer de répétitions sur un autre appareil, à réglage constant puis avec un seul gain modifié.

```bash
mkdir -p build
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_hybrid.py > build/hybrid.csv
.venv/bin/python scripts/study_hybrid.py --rotations > build/hybrid-rotations.csv
cmp doc/hybrid.csv build/hybrid.csv
cmp doc/hybrid-rotations.csv build/hybrid-rotations.csv
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_hybrid.py
```

Le premier CSV sépare les sélections locales (`evaluated`), les transferts à réglage constant (`transfer`) et les comparaisons entre profils enregistrés (`same profile` et `changed profile`). Le second CSV contient uniquement les essais locaux avec leur décalage `offset`. Les réglages candidats restent internes aux simulations.
