# V30 expérimentale — interpolation continue, couplages locaux et recherche robuste des PID

[Modèle](../scripts/lpv.py) · [Banc](../scripts/study_lpv.py) · [Tests](../tests/test_lpv.py) · [V29](regimes.md) · [Optimisation multibande V31](multiband.md)

**Décision.** Sur les sept vols, l’interpolation continue améliore la prédiction du gyro. La V29 locale garde une légère avance pour prédire l’effet des changements de PID. Aucun candidat ne passe l’ensemble des contrôles complémentaires. Le Tuning Advisor reste inchangé.

## 1. Modèle à paramètres variables (LPV)

Le banc conserve les trois régimes de la V29. Chaque fenêtre Acro de 1 024 points reçoit une charge égale à la moyenne des gaz, du régime moteur et du logarithme de l’activité de consigne, après standardisation sur l’apprentissage. Les centres des trois groupes servent de points d’interpolation. Entre deux centres, les réponses complexes du drone, les termes PID et le feedforward sont interpolés linéairement avant fermeture de boucle. Hors de cet intervalle, le centre extrême est conservé.

Il s’agit d’une approximation fréquentielle à conditions constantes par fenêtre. Elle ne modélise pas les transitoires entre régimes. Les coefficients effectifs proviennent des traces locales, sans réappliquer les corrections non linéaires de la variante combinée V29. La référence est la variante locale seule, qui obtenait la meilleure erreur sur les profils de PID.

## 2. Identification locale multivariable (MIMO)

Pour chaque groupe, la réponse MIMO directe V26 est normalisée par sa diagonale, ligne par ligne. On applique cette matrice de mélange à la dynamique diagonale de l’identification conjointe V28. La réponse matricielle du drone G conserve ainsi les six chemins croisés locaux. Avec le contrôleur diagonal K = P + I + D, la sensibilité vaut S = (Id + G K)⁻¹. La réponse gyro vaut S G (P + I + F) avec la consigne pilote et S G (P + I) pour les injections.

Comme en V29, les groupes de deux secondes de reste 0 à 2 modulo cinq servent à apprendre. Le reste 4 mesure l’erreur locale sur les spectres de 5 à 60 Hz. Le régime moteur observé conditionne la prédiction. Pour les transferts AOS Mini, chaque source est réajustée sur tous ses gestes ordinaires. Les deux profils utilisent les mêmes fenêtres source. Seuls les PID du profil cible interviennent. Les courbes sont figées avant lecture des CHIRP.

| Variante | Erreur gyro | Erreur moteurs | Erreur sur ΔH | Meilleur que zéro | Erreur absolue moyenne du gain |
|---|---:|---:|---:|---:|---:|
| Locale V29 | 50,74 % | 75,52 % | 73,50 % | 8/8 | 3,47 points |
| LPV | 48,69 % | 76,02 % | 74,75 % | 7/8 | 3,71 points |
| MIMO locale | 50,73 % | 75,29 % | 73,51 % | 8/8 | 3,47 points |
| LPV et MIMO | 48,74 % | 76,03 % | 74,75 % | 7/8 | 3,72 points |

Les erreurs gyro et moteurs sont les médianes de 21 couples vol–axe. L’erreur sur ΔH est la médiane de 100 × ‖ΔH prédit − ΔH mesuré‖ / ‖ΔH mesuré‖ sur les huit comparaisons avec changement de PID. Toutes les variantes retrouvent le sens du changement de suivi. Ces cas partagent le même vol au profil réduit et incluent les deux directions. Les 18 mesures de couplage réservées confirment les limites du modèle. La MIMO locale bat le couplage nul dans 5 cas, la LPV multivariable dans 6 cas.

[Erreurs locales](lpv_local.csv) · [Changements de profil](lpv_changes.csv) · [Réponses croisées](lpv_cross.csv)

## 3. Optimisation robuste sous incertitude

Le banc évalue les 26 combinaisons non nulles des variations nominales −5 %, 0 et +5 % sur P, I et D. Chaque terme varie dans la même proportion en roulis et tangage, avec arrondi à l’entier et lacet inchangé. Les six nombres des CSV représentent P, I, D en roulis puis P, I, D en tangage. Ce sont des hypothèses de simulation.

La sélection utilise 50 scénarios par candidat. Les trois centres et les deux milieux sont évalués avec et sans couplages, pour le modèle nominal et quatre combinaisons de gain du drone (0,9 ou 1,1) et de retard supplémentaire (0 ou 0,5 ms). Ces amplitudes sont des hypothèses de stress. Elles ne constituent pas une distribution d’incertitude calibrée.

Pour chaque entrée, l’erreur de suivi est la norme de la colonne de Id − H, toutes fréquences et sorties confondues. Le coût moteur utilise la même norme sur la réponse des commandes différentielles. Le pic de sensibilité est la plus grande valeur singulière de S sur la bande. La recherche maximise le pire gain relatif de suivi parmi les scénarios en roulis et tangage, puis minimise la hausse maximale du coût moteur en cas d’égalité.

Les seuils expérimentaux exigent un gain minimal supérieur à 0,1 %, une perte de suivi en lacet au plus égale à 0,1 %, une hausse de coût moteur au plus égale à 5 % et une hausse du pic de sensibilité au plus égale à 2 %. Ce contrôle relatif dans une bande limitée ne démontre pas la stabilité de la boucle.

### Vérification après sélection

- **29 sur 182** combinaisons passent la sélection. Six vols fournissent un candidat. Le Flip Mini du 7 septembre conserve son profil.
- **4 sur 6** passent sur les modèles réajustés aux groupes restants (restes 3 et 4), avec 21 points de fonctionnement et 210 scénarios. Les deux profils AOS suffixés 00 échouent. Pour celui du 18 septembre, le pire cas dégrade le suivi de 17,78 % malgré une amélioration médiane de 1,02 %.
- Parmi les quatre candidats restants, trois dégradent le suivi dans au moins un scénario entre 5 et 20 Hz. Le candidat AOS suffixé 01 passe ce contrôle mais augmente le pic de sensibilité de 2,17 % sur le modèle du 7 septembre.

Les contrôles complémentaires sur la bande basse et les autres vols ont été ajoutés après le premier essai, sans modifier la sélection. Pour chaque candidat AOS, les deux autres vols simulent le même couple de profils absolus en recalant chaque profil sur leurs propres PID. Quatre des six transferts passent les seuils globaux. Le bilan exige aussi un témoin et aucune régression de bande basse. En l’absence de témoin, la généralisation reste inconnue.

**Aucun candidat optimisé n’a été essayé en vol.** Les mesures CHIRP valident les changements historiques uniquement. La recherche et les contrôles des nouveaux candidats sont des simulations sur modèles issus des journaux. Les sept vols ont déjà servi aux études précédentes.

[Grille des candidats](lpv_grid.csv) · [Validation et motifs de rejet](lpv_validation.csv) · [Transferts simulés AOS Mini](lpv_transfer.csv)

## Reproduction depuis la racine

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python -W error::RuntimeWarning scripts/study_lpv.py
OPENBLAS_NUM_THREADS=1 PIDCORE_CORPUS=1 .venv/bin/pytest -q -W error::RuntimeWarning tests/test_lpv.py tests/test_joint_regimes.py
```

Le banc écrit six CSV dans build/. Les tests recalculent les résultats, comparent les références locales à la V29 et vérifient l’interpolation, la fermeture matricielle, la sélection au pire cas et les contrôles de transfert.
