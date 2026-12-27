# V12 expérimentale — généralisation des réglages entre vols

**Décision.** Garder la V11 comme référence de recherche. Le rejeu croisé élimine plusieurs choix fragiles, mais la V12 perd aussi le seul compromis V11 qui conservait un bénéfice simulé sur le vol réservé. Aucun réglage V12 ne justifie une recommandation du Tuning Advisor.

[Protocole V11](pareto.md) · [Banc V12](../scripts/study_transfer.py) · [Décisions par vol](transfer.csv) · [Audit](../scripts/audit_transfer.py) · [Tests](../tests/test_transfer.py) · [Probabilités de transfert V13](risk.md)

## Hypothèse et protocole

Un modèle évalué uniquement avec les manœuvres du vol qui a servi à son identification peut surestimer les bénéfices d'un changement de PID. La V12 expose chaque modèle aux manœuvres d'un autre vol avant de choisir le réglage.

Les trois journaux AOS Mini compatibles fournissent chacun un tour de validation. Deux vols alimentent la recherche et le troisième reste réservé au test. Les réglages de référence, la cadence et la compatibilité du profil cible sont connus. Les signaux de la cible et ses CHIRP n'interviennent pas dans la sélection de ce tour. Les trois tours partagent des sources et le corpus a déjà servi aux études précédentes. Ces résultats exploratoires ne permettent pas d'estimer un taux de réussite sur un nouvel appareil.

Chaque variante ajoute une étape à la précédente.

1. **v11** reproduit la grille et les trois préférences V11.
2. **fine** ajoute les voisins entiers à un cran sur chaque combinaison P, I et D. Les doublons et écarts supérieurs à 10 % sont éliminés. Les indices V11 restent inchangés.
3. **cross** conserve les scénarios V11 et ajoute les deux échanges de manœuvres entre sources. Chaque modèle reçoit toutes les fenêtres actives de l'autre vol, avec son propre prédicteur d'incertitude et deux tirages de perturbations de signes opposés par tirage (graines 11 et 13), ainsi qu'un rejeu propre. Le suivi Acro est aussi recalculé sur les gestes échangés. Chaque objectif retient le pire gain. Toutes les contraintes physiques doivent tenir dans chaque scénario.
4. **v12** réserve la moitié du budget de perte à la variabilité future. La sélection tolère au plus 1 % de dégradation par mesure relative et 0,5 point pour le dépassement et l'erreur tardive. Cette marge exploratoire n'est pas un intervalle de confiance.

Les choix sont figés avant le test. Le banc V11 évalue l'union des candidats retenus, avec les mêmes perturbations de test et les mêmes limites finales pour chaque variante (2 % et 1 point). Aucun choix de remplacement après test. Une décision est bénéfique si elle respecte toutes les limites et conserve une utilité strictement positive pour la préférence annoncée, calculée comme en sélection.

## Résultats

Chaque variante prend 27 décisions (trois vols, trois axes, trois préférences). Une référence non évaluable sur le roulis du 18 septembre 01 entraîne trois abstentions. Les alternatives sont comptées par couple vol–axe. Les changements sont comptés par préférence.

| Variante | Alternatives | Admissibles en sélection | Changements | Hors limites au test | Dans les limites | Dont bénéfiques |
|---|---:|---:|---:|---:|---:|---:|
| V11 | 162 | 29 | 3 | 2 | 1 | 1 |
| Grille fine | 316 | 79 | 5 | 4 | 1 | 0 |
| Rejeu croisé | 316 | 36 | 2 | 1 | 1 | 0 |
| V12 avec réserve | 316 | 36 | 2 | 1 | 1 | 0 |

La réserve supplémentaire ne change aucune décision. La grille fine seule augmente les échecs. Le rejeu croisé en élimine trois sur quatre par rapport à cette grille. La grille fine avait déjà remplacé le choix équilibré du 7 septembre en roulis qui réussissait en V11.

- **7 septembre 00, lacet, préférence bruit.** L'amplification du bruit baisse de 0,015 %. L'effort D augmente de 0,036 % malgré une baisse prévue de 0,105 %. La préférence exige un gain sur les deux mesures. Le choix reste dans les limites mais manque son objectif.
- **18 septembre 00, roulis, préférence équilibre.** Le dépassement diminue de 0,477 point et l'erreur temporelle augmente de 0,394 %. La saturation progresse de 0,002247 point, ce qui suffit à invalider le choix avec la règle V11.

Les gains décrivent des simulations sur des gestes enregistrés. Aucun PID alternatif n'a été testé physiquement. La comparaison suivante devrait réserver de nouveaux vols du même appareil, avec des manœuvres proches de la saturation et plusieurs répétitions du même profil pour quantifier la variabilité de l'effort D. Les seuils de cette étude restent inchangés.

## Reproduction

Depuis la racine du dépôt avec l'environnement de développement installé, exécuter

```bash
mkdir -p build
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_transfer.py > build/transfer.csv
cmp doc/transfer.csv build/transfer.csv
.venv/bin/python scripts/audit_transfer.py
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_transfer.py tests/test_pareto.py
```

L'audit lit le CSV versionné. Chaque ligne donne une décision, avec les huit gains de sélection puis les gains de test préfixés par `test_`. Les mesures et leurs unités suivent la [V11](pareto.md). L'indice 0 conserve le profil initial. Les cellules de test sont alors vides. Les champs `alternatives`, `feasible` et `front` sont répétés pour les trois préférences et excluent le profil initial.
