# V10 expérimentale — identification multi-vol et validation par vol entier

**Décision.** Retenir le consensus entre vols pour étudier une variation de profil. Sur l'AOS Mini, son erreur médiane passe de 53,56 % à 44,44 %. Il améliore quatre comparaisons et en dégrade quatre. La recherche robuste s'abstient sur les neuf couples vol–axe quand elle exige l'accord des deux vols sources. Le banc reste séparé du Tuning Advisor.

[Identification](../scripts/multiflight.py) · [Optimisation](../scripts/multiflight_search.py) · [Banc](../scripts/study_multiflight.py) · [Contrôle des répétitions](../scripts/audit_multiflight.py) · [Tests](../tests/test_multiflight_study.py) · [V9](hybride.md) · [Fronts de Pareto V11](pareto.md)

## 1. Séparer complètement les vols

Le banc parcourt les sept journaux modernes du dépôt. Un pli réserve un journal entier, sur les trois axes, pour noter la prédiction. Le calcul connaît le profil demandé (PID, filtres, cadence, carte, firmware et nom de drone). Il n'utilise aucune consigne, mesure du gyro, contribution PID, télémétrie moteur ou réponse CHIRP de la cible pour ajuster ses modèles ou choisir le candidat du pli. Le journal cible peut servir de source dans un autre pli.

| Appareil | Journaux | Utilisation |
|---|---:|---|
| AOS Mini | 3 | Trois plis, chacun avec deux sources et une cible, sur roulis, tangage et lacet |
| FlipMini | 2 | Contrôle distinct dans les deux sens, avec changement de filtre D |
| Apex5 et KayouMini | 1 chacun | Aucune autre session compatible pour noter un transfert |

Les sources doivent avoir un nom de journal distinct, le même axe, les mêmes identifiants non vides de drone, carte et firmware, des paramètres de filtrage compatibles et une cadence à 0,02 % près. Ces identifiants ne certifient pas l'identité physique ni les conditions de vol. Le banc hérite du contrôle des plages Acro, des fenêtres disjointes et du rejet des saturations de la V9.

A désigne le journal AOS Mini du 7 septembre 00, B celui du 18 septembre 00 et C celui du 18 septembre 01. A et B ont le même profil. Entre A ou B et C, les six gains du roulis et du tangage changent ensemble. Le lacet reste constant. Quand C est réservé, aucun exemple du nouveau profil n'est disponible pendant l'apprentissage. Quand A ou B est réservé, l'autre journal fournit un exemple du profil cible.

## 2. Deux façons de combiner les données

### Ajustement commun

La première méthode cherche une réponse H au profil cible dans la famille de modèles du second ordre retardés de la [V8](differentielle.md). Pour chaque vol source s, le banc estime les contributions complexes de son contrôleur par projection sur l'erreur de suivi et le gyro. Il les ramène au profil cible par les rapports de gains. Pour chaque courbe candidate, il calcule ensuite la réponse attendue dans le profil enregistré par la source.

    C = P + I
    Cₛ = αₛ P + βₛ I
    Hₛ = H Cₛ / [C + H (Cₛ − C + (γₛ − 1) D)]

Les multiplicateurs αₛ, βₛ et γₛ sont les gains source divisés par les gains cible. D représente ici la dérivée sur la mesure avec la convention positive de la V8. Une courbe est rejetée si un dénominateur devient inférieur à 10 % du module de C. Le coût additionne les écarts quadratiques complexes aux réponses empiriques des sources, avec les poids de cohérence V8 normalisés séparément pour chaque vol. Un vol long ne reçoit donc pas automatiquement plus de poids. Les coefficients de contrôleur ramenés à la cible sont ensuite moyennés.

### Consensus différentiel

La seconde méthode prédit directement une variation de profil. Pour chaque vol source, chacune des cinq rotations Acro de la V8 calcule la différence entre les réponses aux deux profils demandés, dans le même sens. On retient la courbe la plus proche des autres au sein du vol (médoïde), puis la moyenne complexe des courbes des deux vols. Il faut au moins quatre rotations finies par source. Une abstention reçoit le score de la variation nulle.

Pour une prédiction C → A, par exemple, les sources sont B et C. Le calcul issu de B compare le profil de A au profil de C à partir du modèle identifié sur B. La prévision issue de C réalise la même soustraction à partir de C. Seuls les réglages de A interviennent avant la notation. Le témoin à une source utilise C seul et reproduit le résultat V8.

## 3. Changements de profil réellement observés

L'erreur correspond à 100 fois la norme complexe de l'écart de prédiction divisée par la norme de la variation CHIRP mesurée entre 5 et 60 Hz. Une valeur de 100 % correspond à prédire une réponse inchangée. Les 25 fréquences communes en roulis et les 28 en tangage restent identiques pour les deux méthodes.

| Modèle | Une source | Deux sources | Meilleur que la variation nulle avec deux sources |
|---|---:|---:|---:|
| Ajustement commun, erreur médiane | 69,58 % | 78,81 % | 6/8 |
| Consensus différentiel, erreur médiane | 53,56 % | 44,44 % | 8/8 |

| Sens | Axe | Consensus à une source | Consensus à deux sources |
|---|---|---:|---:|
| C → A | Roulis | 45,27 % | 50,45 % |
| C → A | Tangage | 37,23 % | 41,02 % |
| C → B | Roulis | 46,54 % | 47,85 % |
| C → B | Tangage | 44,24 % | 35,17 % |
| A → C | Roulis | 83,37 % | 91,99 % |
| B → C | Roulis | 99,03 % | 89,23 % |
| A → C | Tangage | 70,08 % | 36,70 % |
| B → C | Tangage | 60,58 % | 34,72 % |

Le gain le plus net concerne le tangage du vol C, dont le profil est absent de l'apprentissage. L'erreur maximale du consensus descend de 99,03 à 91,99 %. Les quatre combinaisons des deux balayages de chaque journal donnent 32 scores meilleurs que la variation nulle sur 32 avec deux sources, contre 30 sur 32 avec une seule. Le masque fréquentiel reste fixé par la concordance des balayages. Ces répétitions réutilisent trois journaux et deux profils, elles ne constituent pas 32 essais indépendants.

### Réponse absolue et gestes Acro

Les neuf couples cible–axe regroupent 435 fenêtres–axes actives. L'ajustement commun à deux sources donne une erreur médiane de 35,62 % face aux réponses CHIRP et de 82,94 % pour la reconstruction spectrale du gyro à partir des consignes et du feedforward de test. Pour comparer à une source sans choisir la meilleure après coup, on moyenne les deux erreurs individuelles par couple avant de prendre la médiane des neuf couples. Le témoin obtient respectivement 32,98 % et 83,04 %. L'ajustement commun ne montre donc pas de progrès général sur la réponse absolue.

### Contrôle FlipMini

Les deux journaux changent à la fois de PID et de deuxième passe-bas D, un PT3 à 120 puis 140 Hz. Le contrôle distinct multiplie la contribution D par le rapport complexe des réponses discrètes de ces filtres à 4 kHz, en plus du rapport des gains. Il bat la variation nulle trois fois sur six, dans les deux sens en lacet et dans un seul en roulis. En tangage, seules 13 fréquences sont communes et l'erreur dépasse 2 000 % dans un sens. Cette comparaison à une seule source ne valide pas le transfert entre appareils ou filtres.

## 4. Optimisation robuste sur plusieurs vols

La sélection garde les scénarios individuels de chaque source pour éviter qu'une moyenne favorable masque une dégradation sur l'autre vol. Les modèles physiques de la V9 sont réestimés sur les trois premiers groupes de blocs de chaque source, puis leurs coefficients PID sont multipliés par les rapports cible/source. Les deux autres groupes fournissent les gestes de sélection. Les cinq modèles fréquentiels par source sont ramenés au même profil cible en refermant chaque boucle. Ils emploient collectivement tout le vol source. Aucun réglage n'est recherché sur la base de la réponse CHIRP cible.

La grille entière et les contraintes de la V9 restent inchangées. Le banc maximise le gain minimal sur les sources, les modèles et les trois critères. Il faut au moins 0,1 % d'amélioration dans chaque scénario. Les candidats de test sont figés avant le rejeu sur toutes les fenêtres actives du journal réservé. Le rejeu réutilise les modèles et estimateurs d'incertitude des sources, sans réajustement sur la cible.

| Étape | Une source, 18 cas | Deux sources, 9 cas |
|---|---:|---:|
| Candidats évalués, hors réglage initial | 324 | 162 |
| Admissibles en simulation temporelle | 42 | 6 |
| Également admissibles sur le spectre des gestes | 30 | 6 |
| Également admissibles sur la bande uniforme | 3 | 0 |
| Cas avec une modification sélectionnée | 2 | 0 |

Avec deux sources, six candidats répartis sur quatre couples cible–axe franchissent les deux premières étapes. Tous échouent sur la réponse à une injection uniforme. Pour comprendre cette abstention, le banc choisit aussi en parallèle un candidat par cas sans le critère uniforme, uniquement à titre diagnostique. Un seul des quatre passe le rejeu sur le vol réservé. Les trois autres augmentent le temps de saturation moteur simulé. Le banc ne transforme pas ce diagnostic en recommandation.

Avec B comme seule source pour C, deux modifications sont retenues. En roulis, le pire gain simulé atteint 2,28 % en temporel et 0,83 % sur le spectre des gestes. En tangage, la fraction de saturation moteur augmente de 0,0103 point, ce qui invalide le choix. **Aucune modification retenue par le banc n'a été validée en vol réel.** Les mesures de changement de profil de la section 3 portent sur des gains déjà enregistrés, distincts des candidats locaux de l'optimiseur.

## 5. Reproduction

```bash
mkdir -p build
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_multiflight.py > build/multiflight.csv
.venv/bin/python scripts/study_multiflight.py --search > build/multiflight-search.csv
.venv/bin/python scripts/audit_multiflight.py > build/multiflight-repeats.csv
cmp doc/multiflight.csv build/multiflight.csv
cmp doc/multiflight-search.csv build/multiflight-search.csv
cmp doc/multiflight-repeats.csv build/multiflight-repeats.csv
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_multiflight_study.py
```

- [Prédictions](multiflight.csv) — `target` est le vol réservé, `sources` la liste d'apprentissage et `anchor` le profil de départ de la variation. Filtrer `changed == 1` pour comparer les huit changements par méthode. Les champs `chirp` et `acro` concernent la réponse absolue de l'ajustement commun. Ils se répètent par ancre pour une même liste de sources. Les champs `delta` et `consensus_delta` concernent les variations.
- [Recherche robuste](multiflight-search.csv) — `temporal`, `acro_ok` et `joint` comptent les candidats successifs. Les champs `pilot_*` isolent l'expérience sans critère uniforme. Un test vide correspond à une abstention.
- [Balayages individuels](multiflight-repeats.csv) — `method` vaut 1 ou 2 selon le nombre de sources, ou `PID+LPF2` pour le contrôle FlipMini. `mean_curve` note la réponse moyenne et `wins` compte les succès sur les quatre combinaisons individuelles.

Le prochain contrôle utile demanderait plusieurs vols par profil sur un second appareil, avec des filtres constants et un gain modifié à la fois. Il permettrait d'évaluer séparément la répétabilité à réglage constant, le transfert d'un profil connu et la prédiction d'un profil inédit.
