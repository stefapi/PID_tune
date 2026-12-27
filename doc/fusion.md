# V17 expérimentale — fusion des variations et optimisation relative des PID

**Décision.** La V17 retrouve le sens de variation du suivi dans les huit comparaisons de profils distincts. L'amplitude et la phase restent incertaines. La moyenne simple donne la meilleure erreur différentielle médiane, tandis que la V17 obtient le même nombre de succès simulés avec une présélection de moins. Ces résultats ne suffisent pas à activer les conseils numériques du Tuning Advisor.

[Fusion](../scripts/fusion.py) · [Banc](../scripts/study_fusion.py) · [Audit](../scripts/audit_fusion.py) · [Tests](../tests/test_fusion.py) · [V16](separation.md) · [Préférences et transfert V18](preferences.md)

## 1. Deux contrôles distincts

- **Changements réellement enregistrés.** Trois journaux AOS Mini compatibles fournissent 18 transferts orientés. Huit comportent des PID différents. Ils correspondent à quatre paires vol–axe lues dans les deux sens et impliquent tous le journal du 18 septembre 01. Les dix autres servent de témoins de répétabilité. Les prédictions utilisent les manœuvres ordinaires de la source et les PID des en-têtes. Les balayages des deux vols servent uniquement à mesurer les différences après gel des prédictions.
- **Optimisation locale.** Les sept journaux fournissent 20 couples vol–axe. Les groupes temporels de deux secondes de reste 0, 1 ou 2 modulo 5 servent à identifier, ceux de reste 3 à sélectionner et ceux de reste 4 à tester. Les modèles et indices de candidats sont figés avant de lire les références CHIRP. Le balayage mesure le réglage de départ. Le candidat est ensuite simulé, sans essai physique des nouveaux PID.

## 2. Fusion et incertitude

Pour chaque axe, la V17 réajuste V8 et V16 sur les mêmes données puis sur cinq sous-ensembles obtenus en retirant successivement un cinquième des groupes d'apprentissage. Chaque modèle prédit la variation complexe de réponse ΔH entre les deux profils de 5 à 60 Hz. La V8 emploie la réponse différentielle lissée et la V16 son ajustement en boucle fermée.

Par fréquence, la variance jackknife vaut quatre fois la moyenne des écarts quadratiques complexes à la moyenne des cinq répliques. Le poids V8 vaut (v16 + ε) / (v8 + v16 + 2ε), avec ε = 0,05 × (v8 + v16) + 10⁻¹². Le modèle le plus répétable pèse davantage. Un modèle non fini cède la fréquence à l'autre. Si aucun ne convient, le banc compte une variation nulle pour le transfert indisponible. La moyenne simple utilise les deux estimations centrales disponibles à poids égaux.

Le poids reflète la dispersion entre sous-échantillons. Les modèles partagent les mêmes données, peuvent partager un biais et leurs erreurs ne sont pas indépendantes. La dispersion ne constitue pas un intervalle de confiance calibré.

### Résultats face aux CHIRP des profils enregistrés

L'erreur différentielle est 100 × ‖ΔH prédit − ΔH mesuré‖ / ‖ΔH mesuré‖ sur les fréquences communes valides. Une prédiction sans changement donne 100 %. Le gain de suivi est la réduction relative de ‖1 − H‖. La justesse de son signe et l'erreur absolue moyenne sur ce gain évaluent un objectif scalaire distinct de la réponse complexe.

| Méthode | Erreur différentielle médiane | Meilleure que zéro variation | Sens correct | Erreur du gain en points |
|---|---:|---:|---:|---:|
| V8 | 74,75 % | 6/8 | 7/8 | 6,91 |
| V16 | 78,35 % | 7/8 | 8/8 | 5,24 |
| Moyenne simple | 69,83 % | 6/8 | 8/8 | 4,97 |
| V17 pondérée | 73,31 % | 6/8 | 8/8 | 4,93 |

Une V8 indisponible compte comme abstention. La V17 a une erreur complexe maximale de 241,08 % en roulis entre le 7 septembre et le 18 septembre 01. Dans le sens inverse, elle prévoit une réduction de 18,33 % de l'erreur de suivi, contre 8,89 % mesurés. Les huit signes corrects ne démontrent donc pas une précision suffisante pour prévoir la taille d'un gain.

[Les 72 comparaisons](fusion.csv) comprennent une ligne par paire orientée, axe et méthode. Le champ valid indique la disponibilité. weight_v8 donne la moyenne des poids sur les fréquences retenues. Sur profil identique, la variation prédite est nulle par construction.

## 3. Commandes du pilote et perturbations

On note r la consigne, y le gyroscope, F le feedforward enregistré, C = P + I, K = C + D et L = G / (1 + GK) pour la dynamique G. La réponse aux commandes est L(Cr + F). Le résidu est y − L(Cr + F). Pour un changement ΔK, la réponse aux commandes devient L(C′r + F) / (1 + LΔK) et le résidu est divisé par 1 + LΔK, sous l'hypothèse d'une perturbation équivalente inchangée. Un dénominateur de module inférieur à 0,1 invalide le calcul concerné. Les deux contributions sont fusionnées séparément avec les poids du candidat.

Le résidu inclut les perturbations extérieures, le bruit, les erreurs de modèle et d'éventuelles commandes mal représentées. Les composantes ne sont pas nécessairement orthogonales. Leurs normes relatives peuvent dépasser 100 % et ne s'additionnent pas comme des fractions d'énergie.

Sans variation, les poids valent 50/50. Sur les manœuvres de test, la médiane du rapport des normes résidu/gyroscope est de 80,14 %. Elle vaut 79,26 % avec la réponse initiale issue du CHIRP sur ses fréquences valides. L'écart relatif médian entre les deux reconstructions de la réponse pilote atteint 20,57 %. Ce contrôle ne mesure pas directement une force aérodynamique.

[Résultats par vol et axe](responses.csv). Les colonnes v8, v16, equal et v17 indiquent les indices locaux choisis, avec 0 pour le maintien du réglage.

## 4. Optimisation relative

La grille V7 fournit 394 alternatives entières potentielles. L'ensemble physique du tangage Apex5 échoue sur un ajustement non positif, ce qui exclut ses 26 alternatives. Sur les autres couples, chaque scénario doit conserver les pôles à l'intérieur du cercle unité, au moins 90 % de leur marge radiale initiale, aucune hausse de saturation, au plus 2 % de hausse de l'effort D et au plus 2 % de perte de suivi temporel.

Trois gains relatifs ont le même poids. Ils mesurent les réductions de la norme de l'erreur d'injection, de l'erreur de suivi de la composante pilote et de la norme du résidu. Chaque gain doit rester supérieur ou égal à −2 % dans le modèle complet et ses cinq répliques. Le candidat maximise la plus faible des six moyennes et doit atteindre au moins +0,1 %. Sinon le réglage initial est conservé. Les quatre méthodes utilisent les mêmes limites.

Le test rejoue les gestes réservés avec des perturbations indépendantes. Il recalcule les gains sur les fréquences du CHIRP disponibles en remplaçant L par H mesuré / (P + I). Les contraintes physiques et les seuils de gains restent identiques. Ce contrôle conserve le modèle de contrôleur et l'hypothèse sur le résidu. Il ne valide pas en vol le changement proposé.

| Méthode de sélection | Changements | Tests réussis | Échecs |
|---|---:|---:|---:|
| V8 | 15 | 11 | 4 |
| V16 | 16 | 12 | 4 |
| Moyenne simple | 16 | 12 | 4 |
| V17 | 15 | 12 | 3 |

Sur les 99 alternatives admissibles en sélection physique, 63 restent admissibles au test et 44 satisfont aussi les trois objectifs et leur moyenne. Les 15 présélections V17 donnent en médiane +3,34 % sur le suivi pilote, +1,88 % sur le résidu et −0,80 % sur l'injection. Seules deux améliorent le suivi d'injection. Le gain moyen des trois critères a une médiane de +1,67 %. Le compromis favorise donc le suivi des gestes au prix d'une dégradation fréquente de l'injection.

Les trois échecs V17 se répartissent ainsi.

- FlipMini du 8 septembre en tangage, perte de suivi temporel de 2,26 %.
- AOS Mini du 18 septembre 00 en roulis, saturation en hausse de 0,03034 point.
- AOS Mini du 18 septembre 01 en tangage, saturation en hausse de 0,03194 point.

[Les 99 candidats admissibles](relative.csv) sont indexés dans la grille de chaque profil. methods énumère les méthodes qui ont retenu chaque candidat. selected désigne la V17. Les gains de sélection par critère sont des minima distincts. floor est le minimum des moyennes. Les colonnes test_* décrivent les fenêtres réservées et passed combine toutes les limites.

## 5. Reproduction

```bash
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_fusion.py --free-only
.venv/bin/python scripts/study_fusion.py
for file in responses relative fusion; do cmp "build/$file.csv" "doc/$file.csv"; done
.venv/bin/python scripts/audit_fusion.py
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_fusion.py tests/test_separation.py
```

Le premier appel calcule les choix et les contraintes temporelles sans consulter les références CHIRP. Le second ajoute les contrôles réservés. Le test de reproduction compare les choix des deux modes.
