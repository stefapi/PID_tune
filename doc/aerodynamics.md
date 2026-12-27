# V23 expérimentale — perturbations, lacet et pondération des modèles

[Modèle](../scripts/aerodynamics.py) · [Banc](../scripts/study_aerodynamics.py) · [Tests](../tests/test_aerodynamics.py) · [V22](physical.md) · [Prévision du gyro V24](forecast.md)

## Protocole

Le banc conserve les sept journaux, les fenêtres de vol libre sans CHIRP, le mixer et les candidats de la V22. Les groupes temporels de deux secondes modulo cinq 0, 1 et 2 servent à ajuster les modèles. Le groupe 3 sert à la fois à pondérer les modèles et à choisir les PID. Le groupe 4 reste réservé au test local. Pour chaque transfert AOS Mini, seuls les deux vols sources servent à calculer les poids et à sélectionner le candidat pour le profil cible connu. Le test utilise ensuite tous les gestes actifs du vol cible et les huit modèles sources.

Chaque journal fournit quatre ajustements, un complet et trois qui omettent chacun une classe d’apprentissage. Chaque réplique réestime les moteurs, les retards, les coefficients de lacet et la correction des perturbations. Les premières 100 ms de chaque fenêtre de rejeu sont exclues du score PID. Les diagnostics angulaires couvrent également les fenêtres calmes.

## Lacet

La V22 dérivait le même moment empirique que celui utilisé pour le couple aérodynamique. La V23 conserve sa projection signée des régimes élevés à une puissance ajustée, avec dépendance éventuelle à la tension. Elle estime la réaction inertielle à partir de la variation de la moyenne signée des **régimes eux-mêmes**. Sur chaque intervalle de 10 ms, elle ajuste les deux gains par moindres carrés non négatifs en examinant aussi les solutions où un terme est nul. Le retard aérodynamique provient de la V22. Le retard de réaction est recherché séparément entre un échantillon et 8 ms. Les retards incluent les effets du filtrage et de la télémétrie.

Le simulateur utilise deux historiques distincts pour appliquer les écarts de couple et de réaction aux variantes PID. Les coefficients sont des paramètres effectifs du modèle. La Blackbox ne mesure directement ni le couple ni l’inertie du rotor.

## Perturbations

La correction apprend, axe par axe, la part de l’accélération que le modèle moteur laisse inexpliquée. Les six variables sont la vitesse angulaire, ses produits avec les gaz, le régime moyen et sa variation sur 10 ms, la vitesse multipliée par sa valeur absolue et le produit des vitesses des deux autres axes. Une régression ridge de coefficient 0,25 limite les effets de colinéarité après normalisation des colonnes.

Pour expliquer la variation du gyro sur les 10 ms suivant un instant, la correction utilise les 10 ms qui précèdent cet instant, mesure courante incluse. Les intervalles sont centrés par fenêtre comme en V22. Le calcul du R² utilise les eRPM mesurées pendant les intervalles étudiés. Il évalue une reconstruction conditionnelle. Les coefficients peuvent capter aussi des erreurs du modèle, du bruit ou des couplages hors aérodynamique.

En boucle fermée, le banc réinjecte la différence entre les corrections simulée et enregistrée avec le même décalage. Lors du premier essai, la croissance quadratique a provoqué une divergence numérique sur FlipMini du 8 septembre. Chaque réplique borne désormais l’entrée gyro de cette seule correction au maximum absolu appris par axe. Le gyro simulé reste intégralement pris en compte dans le score et le contrôleur. Ce garde-fou a été ajouté après observation de la divergence sur ce corpus. Une confirmation indépendante reste nécessaire.

## Pondération et sélection

[Poids par modèle](weights.csv). La valeur −1 de omitted désigne le modèle complet. Les erreurs de sélection combinent à parts égales la RMS moteur à 20 ms et les trois erreurs angulaires normalisées à 10 ms, égales à la racine de 1 − R². Chaque erreur est divisée par sa médiane parmi les quatre ajustements du vol. Les poids sont proportionnels à exp(−perte moyenne / 0,1), puis normalisés par vol. Ils représentent des masses sur des scénarios corrélés. Ils ne donnent aucune probabilité calibrée de réussite en vol.

Un scénario réussit si le score V22 atteint 0,1 point, si aucun axe ne perd plus de 2 % en suivi et si la hausse d’effort RMS D reste au plus à 2 %. Le sélecteur pondéré exige au moins 75 % de masse favorable **sur chaque vol source**, un score moyen d’au moins 0,1 point et aucune dégradation de suivi ou hausse d’effort D au-delà de 4 % dans une réplique. Il maximise le score moyen pondéré en donnant le même poids total à chaque source. Les seuils de masse, de sécurité et la température de pondération sont expérimentaux.

Le banc compare les choix robustes figés de la V22, le pire cas V23, la sélection à masses égales et la sélection pondérée. Tous sont testés selon la même règle stricte, qui exige la réussite de chaque scénario. Les colonnes de masse et de moyenne utilisent les poids appris pour comparer les quatre méthodes. Un indice nul conserve les PID de l’axe, dans l’ordre roulis, tangage, lacet.

## Résultats sur les journaux

[Reconstruction par axe](angular.csv). R² médian de l’ajustement complet sur les groupes de test. La colonne intermédiaire isole le changement de modèle du lacet. Les colonnes worst et best du CSV décrivent l’étendue des quatre répliques V23.

| Axe | V22 | Réaction séparée | V23 avec correction | Améliorations face à V22 |
|---|---:|---:|---:|---:|
| Roulis | 0,456 | 0,456 | 0,470 | 6/7 |
| Tangage | 0,277 | 0,277 | 0,294 | 6/7 |
| Lacet | 0,095 | 0,108 | 0,128 | 7/7 |
| Ensemble | 0,277 | 0,277 | 0,299 | 19/21 |

La séparation de la réaction améliore à elle seule cinq lacets sur sept. Sur quatre vols, les retards nominaux des deux termes diffèrent. La correction améliore ensuite les sept lacets. Le R² médian reste faible. Sur FlipMini du 8 septembre, le roulis garde un R² négatif de −0,110 malgré une amélioration. Le modèle reconstruit alors moins bien les variations que la moyenne par fenêtre.

[Choix et scores détaillés](aerodynamics.csv). Chaque test local est compté une seule fois par journal et par méthode.

| Sélecteur | Succès locaux | Succès en transfert |
|---|---:|---:|
| V22 robuste rejouée sur la V23 | 4/7 | 2/3 |
| V23 au pire cas | 5/7 | 2/3 |
| V23 à masses égales | 5/7 | 2/3 |
| V23 pondérée | 5/7 | 2/3 |

La réussite locale supplémentaire vient du lacet sur AOS Mini du 18 septembre 00. Les trois sélecteurs V23 retiennent le même changement sur ce vol. La pondération par qualité ne modifie que le choix du lacet de FlipMini du 8 septembre. Les deux candidats réussissent, mais le score moyen pondéré de test baisse de 1,592 à 1,430 point, et le pire score de 1,427 à 0,789. Aucun choix de transfert ne change. Les trois transferts concernent le même drone et réutilisent des sources.

**Décision.** Conserver la séparation des termes de lacet et la correction bornée dans le banc de recherche. Le corpus ne démontre aucun avantage de la pondération sur les masses égales. Les résultats restent simulés et les choix ne sont pas transmis au Tuning Advisor. Aucun PID alternatif n’a été essayé en vol.

## Reproduction

```bash
export OPENBLAS_NUM_THREADS=1
.venv/bin/python -W error::RuntimeWarning scripts/study_aerodynamics.py
for file in aerodynamics angular weights; do cmp build/$file.csv doc/$file.csv; done
PIDCORE_CORPUS=1 .venv/bin/pytest -q -W error::RuntimeWarning tests/test_physical.py tests/test_aerodynamics.py
```
