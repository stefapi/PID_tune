# V27 expérimentale — sélection des instruments, couplages retardés et fusion fréquentielle

[Modèle](../scripts/adaptive.py) · [Banc](../scripts/study_adaptive.py) · [Tests](../tests/test_adaptive.py) · [V26](instrumental.md) · [Identification conjointe V28](joint_loop.md)

**Décision.** La fusion des modèles physiques réduit l’erreur de reconstruction de l’accélération sur 19 des 21 couples vol–axe face au modèle direct. Pour prédire l’effet d’un changement de PID, la MIMO directe V26 garde la meilleure erreur médiane. Aucune nouvelle recommandation numérique n’est activée.

## Protocole

Les sept vols fournissent des fenêtres Acro disjointes de 1 024 points, hors CHIRP. Comme en V26, l’apprentissage local utilise les groupes de deux secondes de reste 0 à 2 modulo cinq. Le reste 4 sert au test, le reste 3 reste inutilisé. Le banc prédit le spectre de l’accélération à partir des moteurs enregistrés entre 5 et 80 Hz. Il mesure ainsi une reconstruction avec commandes connues. Il ne teste pas la prévision temporelle Kalman ou la qualification des candidats PID.

À l’intérieur de l’apprentissage, trois blocs chronologiques de groupes entiers servent tour à tour à la validation. Le mixer et les modèles sont réestimés sur les deux autres blocs. Une fois les choix faits, les paramètres sont réajustés sur tout l’apprentissage.

1. **Instrument adaptatif.** À chaque fréquence et pour chaque axe, une régression complexe prédit la commande différentielle moteur u à partir de la consigne pilote. Le score hors échantillon vaut 1 − Σ|u − û|² / Σ|u|². À partir de 0,10, la variante adaptative choisit IV, sinon elle conserve la réponse directe. Seuls 272 des 798 points locaux franchissent ce seuil. La pertinence prédictive ne garantit pas l’indépendance vis-à-vis des perturbations.
2. **Couplages dynamiques.** Chaque réponse croisée MIMO directe reçoit son propre gain signé, un retard de 0 à 12 échantillons et une constante de temps parmi 0, 2, 5, 10, 20, 40 et 80 ms. L’ajustement complexe pondère les fréquences par la puissance de l’entrée. Un chemin doit réduire l’énergie résiduelle du modèle direct dans chacun des trois blocs et atteindre une similarité de 0,75 entre chaque paire de réponses complexes (partie réelle du produit scalaire normalisé). Seuls 2 chemins sur 42 passent en local. Leur gain minimal est inférieur à 0,2 % dans les deux cas.
3. **Fusion fréquentielle.** Pour chaque axe et fréquence, les poids des réponses diagonales sont proportionnels à exp(−L / 0,05), où L est l’énergie résiduelle hors échantillon divisée par celle de l’accélération. Les deux estimateurs IV sont exclus quand le score de l’instrument est faible. Les chemins retenus sont ajoutés séparément. La première fusion inclut H1 empirique, qui reçoit 80,8 % du poids moyen. Après avoir constaté son échec sur les changements de PID, nous avons aussi testé une fusion limitée aux quatre modèles paramétriques. Ce second essai est exploratoire et réutilise le même corpus.

[Erreurs locales](adaptive_local.csv) · [Scores et poids](adaptive_weights.csv) · [Chemins locaux](adaptive_paths.csv)

## Changements de profil AOS Mini

Pour chaque direction de transfert, le banc réapprend les trois étapes sur toutes les fenêtres ordinaires de la source. Il utilise uniquement les gains PID de la cible. Les réponses paramétriques sont évaluées sur les fréquences du gyro, la réponse H1 est interpolée et les scores sont associés au point le plus proche à moins d’un demi-pas. Les prédictions sont figées avant lecture des balayages réservés. Le protocole de fermeture de boucle et les masques de 5 à 60 Hz sont ceux de la V26.

L’erreur sur ΔH est la norme de l’écart complexe entre les variations prédite et mesurée, divisée par la norme de la variation mesurée. Prédire une variation nulle donne 100 %. Le sens concerne la variation de l’erreur de suivi sur la bande. Les deux colonnes d’erreurs indiquent des médianes.

| Modèle | Accélération sur 21 cas | Erreur sur ΔH | Meilleur que zéro | Sens correct |
|---|---:|---:|---:|---:|
| Direct | 64,29 % | 95,30 % | 6/8 | 8/8 |
| IV | 66,87 % | 106,25 % | 3/8 | 8/8 |
| MIMO directe | 64,83 % | 94,88 % | 6/8 | 8/8 |
| MIMO IV | 63,66 % | 106,99 % | 2/8 | 8/8 |
| IV adaptative | 63,86 % | 106,15 % | 3/8 | 8/8 |
| IV adaptative et chemins dynamiques | 63,86 % | 106,15 % | 3/8 | 8/8 |
| Fusion avec H1 | 43,03 % | 1 483,80 % | 0/8 | 4/8 |
| Fusion physique | 63,15 % | 101,92 % | 4/8 | 8/8 |

H1 peut exploiter la corrélation entre les commandes et les perturbations en boucle fermée. Une faible erreur avec les commandes enregistrées ne suffit donc pas à valider une nouvelle fermeture de boucle. Sur les 18 réponses croisées réservées, les chemins dynamiques améliorent un cas face au couplage nul, en dégradent un et laissent les 16 autres inchangés.

Les huit comparaisons de PID modifiés reposent toutes sur le même vol au profil réduit. Elles incluent les deux sens et deux axes. Les dix autres comparaisons par variante gardent les PID de l’axe inchangés. Les balayages ont déjà servi à évaluer la V26. Il faudra d’autres changements de profil indépendants pour confirmer un progrès.

[Comparaisons entre profils](adaptive_changes.csv) · [Réponses croisées](adaptive_cross.csv)

## Reproduction

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python -W error::RuntimeWarning scripts/study_adaptive.py
OPENBLAS_NUM_THREADS=1 PIDCORE_CORPUS=1 .venv/bin/pytest -q -W error::RuntimeWarning tests/test_adaptive.py tests/test_instrumental.py
```

Le banc écrit cinq CSV dans build/. Les tests les recalculent, vérifient les poids et les critères de sélection, puis comparent les erreurs sur ΔH des quatre références à celles archivées en V26.
