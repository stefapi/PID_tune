# V22 expérimentale — tension batterie, retards et incertitude du modèle

[Identification et simulation](../scripts/physical.py) · [Banc](../scripts/study_physical.py) · [Tests](../tests/test_physical.py) · [V21](quad.md) · [Aérodynamique et lacet V23](aerodynamics.md)

**Décision.** La courbe moteur non linéaire améliore la prévision des eRPM. Le bénéfice de la tension est net pour les moteurs qui la retiennent, variable pour la réponse angulaire. Le choix robuste perd un cas local face au choix nominal. Le modèle reste au stade expérimental et le Tuning Advisor est inchangé.

## Protocole

Les sept Blackbox sont les mêmes qu’en V21. Les fenêtres communes aux trois axes contiennent 1 024 points de vol libre, sans CHIRP. Les groupes temporels de deux secondes, modulo cinq, séparent apprentissage (0, 1, 2), sélection (3) et test local (4). Les diagnostics de reconstruction utilisent toutes les fenêtres de test. Pour comparer les variantes PID, il faut au moins un axe dont l’écart type de consigne atteint 5 °/s. Les 100 premières ms sont exclues du score.

Chaque modèle apprend sa référence de tension sur ses seules fenêtres d’apprentissage. La variable v est le rapport entre vbatLatest et sa médiane d’apprentissage. Le fichier 8.bbl ne fournit aucune tension et utilise exclusivement des termes indépendants de v. Les prédictions utilisent les commandes et tensions enregistrées au cours de l’intervalle. La tension ne réagit pas aux changements simulés de consommation.

## 1. Commande moteur et régime

L’état de chaque moteur suit un premier ordre vers un régime d’équilibre de la forme **a + b × u / (1 + c × u) × vᵉ**. La commande u est en points de pourcentage. La pente b est positive. Le banc ajuste l’ordonnée et la pente par moindres carrés à 20 ms, pour des constantes de temps de 2 à 160 ms par pas de 2 ms. Il estime d’abord un retard de commande entre 0 et 4 ms sur une courbe affine. Il explore ensuite le voisinage à un échantillon de ce retard, quatre courbures (0, 0,01, 0,03, 0,06) et deux exposants de tension (0, 1). Les retards supplémentaires retenus vont de 0 à 1,49 ms. La mise à jour de l’état consomme aussi un pas.

[Mesures sur 28 moteurs](drive.csv). Médianes des erreurs RMS en unités Blackbox de 100 tours électriques par minute. Les quatre variantes partent de la même mesure, avec 4 ms d’historique pour alimenter les retards. Ce décalage des origines explique la légère différence avec le tableau V21 publié.

| Horizon | V21 | Retard ajusté, courbe affine | Courbe non linéaire sans tension | V22 complète | Moteurs améliorés face à V21 |
|---|---:|---:|---:|---:|---:|
| 10 ms | 20,48 | 20,48 | 17,07 | 14,95 | 28/28 |
| 20 ms | 30,35 | 30,34 | 24,08 | 19,97 | 27/28 |
| 50 ms | 52,81 | 52,79 | 39,69 | 29,78 | 26/28 |

À 20 ms, l’erreur médiane diminue de 34,2 %. Parmi les 24 moteurs avec tension disponible, 12 retiennent cette variable. Les 12 améliorent leur erreur aux trois horizons face à la variante sans tension. Les quatre moteurs d’un même drone partagent la batterie et les gestes.

## 2. Régime, poussée différentielle et couple

Sur chaque axe, une projection signée des quatre régimes élevés à la puissance p représente le déséquilibre de poussée ou de couple. Le modèle multiplie cette projection par vᵉ. Les exposants testés sont 1,5, 2 et 2,5 pour les régimes, −1, 0 et 1 pour la tension. Le signe de chaque moteur est identifié sur les fenêtres d’apprentissage. Le gain absorbe notamment les unités et l’inertie. La Blackbox ne fournit ni poussée absolue en newtons ni couple absolu en N·m.

La régression explique les variations de vitesse angulaire sur 10 ms à partir du moment moyen et, en lacet, d’un terme de réaction dérivé si ses coefficients sont positifs. Les signaux sont centrés par fenêtre. La recherche teste un retard par axe entre un échantillon et 8 ms, en utilisant une origine sur cinq pour l’ajustement. Les diagnostics comparent les mêmes incréments gyro avec 8 ms d’historique et toutes les origines. Les retards effectifs eRPM–gyro vont de 0,50 à 3,50 ms et englobent aussi les filtres et la télémétrie.

[Résultats angulaires](torque.csv). R² médian de test à partir des régimes mesurés. Ce contrôle isole la relation régime–accélération. Il ne valide pas toute la chaîne en boucle fermée.

| Axe | V21 | Retard ajusté, régime au carré | Puissance ajustée sans tension | V22 complète | Cas améliorés face à V21 |
|---|---:|---:|---:|---:|---:|
| Roulis | 0,357 | 0,347 | 0,457 | 0,456 | 5/7 |
| Tangage | 0,158 | 0,159 | 0,306 | 0,277 | 7/7 |
| Lacet | 0,089 | 0,090 | 0,095 | 0,095 | 7/7 |
| Ensemble | 0,220 | 0,226 | 0,306 | 0,277 | 19/21 |

La tension améliore neuf couples vol–axe et en dégrade cinq face à la variante sans tension. Cette dernière obtient la meilleure médiane. Le faible R² en lacet limite la confiance à accorder aux changements PID sur cet axe. Les variantes intermédiaires servent au diagnostic et n’ont pas été choisies après examen des résultats pour remplacer la V22 complète.

## 3. Incertitude et optimisation conjointe

Le modèle nominal utilise les trois classes de groupes d’apprentissage. Trois réajustements retirent chacun une classe entière. Chaque réajustement identifie à nouveau les retards, les paramètres moteur et les lois de couple. La dispersion maximale du retard angulaire atteint 3,50 ms. Les étendues de scores et de R² décrivent la sensibilité à ces partitions. Elles ne constituent pas des intervalles de confiance probabilistes.

Le rejeu différentiel de la V21 est conservé. Chaque moteur reçoit la différence entre les régimes d’équilibre calculés avec la commande modifiée et la commande de référence. Des mémoires distinctes appliquent les retards moteur puis gyro. Les écarts de couple calculés autour des eRPM enregistrées alimentent les trois boucles PID. Le TPA, l’Anti-Gravity, D-Max et les contraintes communes du mixer restent actifs.

La recherche conserve les combinaisons de la V21 issues des [listes V20](windup.csv). Le score est la moyenne des gains relatifs de suivi des trois axes moins la hausse de réduction moyenne du différentiel moteur. Un choix doit obtenir au moins 0,1 point, limiter à 2 % la baisse de suivi par axe et à 2 % la hausse d’effort RMS D. La variante robuste maximise le pire score parmi les modèles admissibles et exige que chaque modèle accepte le choix. Sans candidat admissible elle conserve les PID initiaux.

En transfert, chaque vol AOS Mini est réservé à tour de rôle. Le profil cible est connu. Les deux autres vols fournissent les fenêtres de sélection et les huit modèles. Les choix sont figés avant le test sur les gestes de la cible. La variante nominale utilise uniquement le modèle complet de chaque source à la sélection. Les choix V21 sont repris de [leur fichier figé](quad.csv). Les trois sélecteurs passent le même test sur les quatre ou huit modèles.

[Décisions et étendues de scores](physical.csv). La colonne passed exige un succès sur tous les modèles et nominal_pass sur les seuls modèles complets. Un champ vide indique une abstention. Les indices correspondent au roulis, au tangage et au lacet.

| Sélecteur | Succès locaux sur 7 | Succès en transfert sur 3 |
|---|---:|---:|
| V21 rejouée | 4 | 1 et une abstention |
| V22 nominale | 5 | 2 |
| V22 robuste | 4 | 2 |

La contrainte robuste change uniquement le choix local sur AOS Mini du 18 septembre 00. Son pire score de test passe de +0,406 à −0,135. En transfert, les deux variantes V22 font les mêmes choix. Elles réussissent sur les deux vols du 18 septembre et échouent sur celui du 7 septembre. Le gain de transfert face à V21 ne peut donc pas être attribué à la contrainte robuste.

Ces comparaisons portent sur des simulations autour de traces réelles. Aucun PID modifié n’a été essayé en vol. Les trois transferts partagent des sources et concernent un seul drone. Il reste à valider sur d’autres machines le choix des termes de tension et la fiabilité des décisions de lacet.

## Reproduction

```bash
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_physical.py
for file in physical drive torque; do cmp build/$file.csv doc/$file.csv; done
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_quad.py tests/test_physical.py
```
