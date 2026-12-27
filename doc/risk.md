# V13 expérimentale — régimes moteur et probabilités de transfert

**Décision.** Les probabilités restent des indicateurs de recherche. Les modèles locaux améliorent légèrement la prédiction de l'accélération en moyenne mais ne permettent pas de mieux choisir les PID sur les trois journaux AOS Mini. Le Tuning Advisor reste inchangé.

[Modèles et risque](../scripts/flight_risk.py) · [Banc](../scripts/study_risk.py) · [Audit](../scripts/audit_risk.py) · [Données](risk.csv) · [Tests](../tests/test_flight_risk.py) · [V12](transfer.md) · [Accélération temporelle V14](temporal.md)

## Expérience

Les trois rotations de validation reprennent les sources compatibles et les contrôles physiques V12. Deux vols alimentent la recherche. Les choix sont figés avant le test sur les gestes et les références CHIRP du troisième. Le banc compare les décisions V11 et V12 à celles d'un modèle probabiliste global et de la V13 par régime. L'axe de roulis du 18 septembre 01 reste exclu de la sélection, la référence fréquentielle étant invalide. Sa prédiction d'accélération peut néanmoins être mesurée.

La recherche probabiliste part du front après rejeu croisé, avant la réserve de 50 % ajoutée en V12. Les huit critères respectent le budget entier de la [V11](pareto.md). Six alternatives subsistent, chacune évaluée selon trois préférences. La règle impose une utilité positive sur les sources, un risque estimé de saturation supplémentaire au plus égal à 5 % et une probabilité de bénéfice d'au moins 65 %. Elle maximise cette probabilité puis départage par l'utilité. Ces seuils sont exploratoires. Les candidats rejetés sont aussi testés pour comprendre les erreurs de sélection.

### 1. Adaptation au régime moteur

Chaque fenêtre est classée selon la moyenne temporelle des commandes des quatre moteurs, avec pour seuil la médiane des fenêtres d'apprentissage du modèle source. Deux ajustements de la relation entre eRPM et accélération reprennent la pondération V6 et réduisent d'un facteur quatre le poids des fenêtres de l'autre régime. Les paramètres du contrôleur restent ceux du profil cible. Le modèle utilisé pour le rejeu dépend du régime enregistré de chaque fenêtre. Les deux régimes doivent préserver la marge de stabilité et le banc retient le pire résultat pour les échelons et le bruit.

Le contrôle indépendant mesure sur chaque vol réservé le rapport des normes de l'erreur et de l'accélération observée entre 5 et 45 Hz. On moyenne les deux erreurs relatives des sources, puis les couples vol–axe à poids égal.

| Axe | Modèle global | Modèles locaux |
|---|---:|---:|
| Roulis | 64,74 % | 64,78 % |
| Tangage | 75,29 % | 76,47 % |
| Lacet | 85,92 % | 83,96 % |
| Ensemble | 75,32 % | 75,07 % |

Le modèle local progresse sur quatre des neuf couples. Le bénéfice moyen provient du lacet. Les erreurs restent élevées.

### 2. Saturation supplémentaire

Chaque modèle source rejoue les gestes actifs de l'autre source sans perturbation puis avec trois paires de perturbations opposées. Le banc génère 512 rééchantillonnages avec remise de groupes entiers de deux secondes par vol donneur. Les mêmes groupes et perturbations s'appliquent au candidat et à la référence. Après les 100 premières millisecondes de chaque fenêtre, on compare les fractions d'échantillons écrêtés. Un tirage échoue si le taux augmente dans au moins un scénario. Le risque publié est la plus grande fréquence d'échec des deux sens de transfert.

Les fenêtres de départ imposent déjà une marge moteur positive. Le rééchantillonnage ne recrée pas les gestes extrêmes absents des sources. Un risque nul indique qu'aucune hausse n'a été simulée dans ces conditions. Il ne garantit aucune protection sur un autre vol.

### 3. Probabilité de bénéfice

Pour chaque tirage, le suivi temporel et l'effort D sont recalculés à partir des erreurs quadratiques et des efforts par fenêtre. Les critères Acro et injection restent ceux du front source. Le tirage doit respecter les contraintes physiques, le budget et produire une utilité positive pour la préférence étudiée. Pour N sources, la probabilité lissée vaut (1 + somme des fréquences de succès par source) / (2 + N). Chaque source contribue une seule fois. Avec deux sources, cette estimation va de 25 à 75 %. Elle dépend du modèle et du lissage choisi et ne constitue pas une fréquence calibrée en vol.

## Résultats sur vols réservés

| Méthode | Changements sur 27 décisions | Dans les limites | Bénéfiques |
|---|---:|---:|---:|
| V11 | 3 | 1 | 1 |
| V12 | 2 | 1 | 0 |
| Probabiliste global | 2 | 1 | 0 |
| V13 par régime | 2 | 1 | 0 |

Les deux choix V13 reproduisent les échecs de la V12. Le 7 septembre en lacet, la probabilité estimée de bénéfice atteint 75 %, mais l'effort D augmente de 0,036 %. Le 18 septembre 00 en roulis, le modèle estime 69,24 % de bénéfice et ne prévoit aucune hausse de saturation. Le taux simulé sur la cible augmente de 0,002247 point.

Sur les six alternatives distinctes, trois augmentent la saturation sur cible. Le score de Brier (erreur quadratique moyenne des probabilités, plus petit est meilleur) passe de 0,355 pour la variante globale à 0,500 pour les modèles locaux. Pour le bénéfice, seules deux des 18 combinaisons candidat–préférence réussissent, toutes deux écartées en sélection. La V13 en attendait environ sept. Son score de Brier atteint 0,150 contre 0,149 pour la variante globale. Ces observations partagent des vols et ne sont pas indépendantes.

## Essai de sensibilité ajouté après observation des résultats

La variante `stress` ajoute deux scénarios à chaque rejeu. À chaque instant, les quatre commandes moteur sont décalées ensemble de la moitié de la marge disponible vers le minimum ou vers le maximum. Les contrastes moteur sont conservés. Le régime et les perturbations sont ceux de la fenêtre initiale. Ce test isole l'effet des limites du mélangeur et ne simule pas toute la dynamique d'un changement de gaz.

Il signale deux des trois hausses de saturation, avec 89,84 % de risque pour les deux alternatives du même vol en roulis. Il manque le cas du lacet du 18 septembre 01. Le score de Brier de saturation descend à 0,170. La variante conserve un seul changement, dans les limites mais sans bénéfice pour la préférence bruit. Ce résultat exploratoire doit être vérifié sur de nouveaux vols, en particulier près des limites moteur. Aucun réglage alternatif n'a été testé physiquement.

## Reproduction

Depuis la racine du dépôt avec l'environnement de développement installé, exécuter

```bash
mkdir -p build
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_risk.py > build/risk.csv
cmp doc/risk.csv build/risk.csv
.venv/bin/python scripts/audit_risk.py
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_flight_risk.py
```

Le CSV contient une ligne sélectionnée par version, cible, axe et préférence (`selected=1`). Le candidat 0 correspond au maintien du réglage. Les autres lignes documentent les alternatives examinées. Les colonnes `clip_risk` et `benefit_probability` sont des proportions. Les colonnes `test_*` reprennent les unités V11. Le champ `beneficial` exige à la fois `test_budget=1` et une utilité de test positive. L'audit déduplique les préférences pour la saturation. Les écarts d'accélération comparent les deux modèles sur toutes les fenêtres de vol libre retenues.
