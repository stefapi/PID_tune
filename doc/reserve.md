# V19 expérimentale — mixer, gravité des saturations et réserve moteur

**Décision.** Conserver le modèle du mixer standard dans le banc de recherche. Les trois hausses d'écrêtage signalées en transfert par la V18 sont absorbées par le déplacement des gaz dans ce modèle. La contrainte probabiliste améliore la proportion de choix conservant la réserve mais réduit fortement leur nombre. Les données restent insuffisantes pour une recommandation de vol.

[Mixer](../scripts/motor_reserve.py) · [Banc](../scripts/study_reserve.py) · [Contrôle des sorties](../scripts/check_mixer.py) · [Audit](../scripts/audit_reserve.py) · [Tests](../tests/test_motor_reserve.py) · [V18](preferences.md) · [Ralenti et terme I V20](windup.md)

## 1. Modèle et confrontation aux moteurs enregistrés

Les sept premiers enregistrements des sept fichiers indiquent LEGACY, AirMode configuré et une limite de sortie de 100 %. Le banc lit les en-têtes avec le lecteur de sessions du dépôt. Les six journaux de septembre utilisent la [révision 9d3558c3f](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/flight/mixer.c) et 8.bbl la [révision db7df6e48](https://github.com/betaflight/betaflight/blob/db7df6e48/src/main/flight/mixer.c). Le calcul suit le chemin standard de mixage de ces révisions et la [courbe de linéarisation de poussée](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/flight/pid.c).

1. Inverser la courbe de poussée sur les sorties enregistrées, puis séparer leur moyenne et les quatre écarts à cette moyenne. La linéarisation vaut 0, 20 ou 40 % selon le fichier.
2. Remplacer la contribution de l'axe simulé par celle du PID rejoué. Les signes moteur proviennent de l'identification. Les sommes PID sont bornées à 800 en roulis et tangage et à 600 en lacet, ou à 500 et 400 sur 8.bbl. Une unité représente 0,1 point de commande avant linéarisation.
3. Quand l'écart maximal entre moteurs dépasse 100 points, réduire les écarts proportionnellement. Déplacer ensuite la moyenne dans l'intervalle qui rend les quatre moteurs réalisables. Réappliquer la courbe de poussée pour mesurer la marge aux bornes.
4. Réinjecter la correction de couple résultant des limites dans la simulation temporelle. Un déplacement collectif seul conserve le couple différentiel dans cette approximation.

Pour contrôler la reconstruction, le banc réestime les quatre sorties à partir des trois sommes PID enregistrées, des signes identifiés sur les groupes d'apprentissage et du collectif déduit des moteurs observés. Sur 225 fenêtres réservées, la moyenne des erreurs RMS par fichier passe de 0,362 à 0,259 point de commande moteur. Elle diminue dans les six fichiers avec linéarisation et reste identique sur 8.bbl. Ce contrôle conditionnel vérifie la répartition des commandes. Il ne valide pas une prédiction autonome du collectif.

[Résultats par journal](mixer.csv). Le modèle suppose AirMode actif, conserve les contributions des axes non simulés et ne reproduit pas l'état interne du ralenti dynamique, les transitoires d'activation, la compensation intégrale du contrôleur ou les variations de couple induites par un changement du collectif. Le gain de propulsion reste identifié sur les sorties enregistrées. Les modes de mixer autres que LEGACY sont exclus.

## 2. Mesurer la gravité

[Mesures sur gestes réservés](authority.csv). L'indice 0 est le profil initial. Les autres indices proviennent de la grille de la cible. Le banc rapporte les maxima défavorables sur les modèles et perturbations, qui peuvent survenir dans des scénarios différents.

- shift_pct et shift_peak mesurent la fréquence du déplacement des gaz et son amplitude maximale en points. span_min donne la plus petite réserve différentielle avant normalisation.
- mix_loss_pct mesure la fraction de temps où le mixer doit réduire les écarts moteur. loss_pct inclut aussi le plafonnement de la somme PID. loss_peak indique la réduction maximale en pourcentage, loss_ms la durée continue maximale en millisecondes sans raccord entre fenêtres.
- impact_rms mesure en °/s l'écart RMS de vitesse angulaire entre deux simulations avec les mêmes perturbations, avec et sans limites. La consigne est identique, donc cet écart mesure aussi celui des erreurs de suivi. tracking mesure séparément le gain de suivi face au profil initial.
- Les 100 premières millisecondes de chaque fenêtre sont exclues des mesures principales. startup_peak signale la réduction maximale pendant cette initialisation. Ses effets peuvent se prolonger après les 100 ms.

Aucune des variations testées sur les gestes ordinaires ne requiert de réduction d'autorité après initialisation. Les fenêtres du banc V18 exigent déjà une marge positive dans le journal initial. Cela limite l'observation de situations extrêmes. Un essai complémentaire multiplie les écarts moteur enregistrés autour du collectif, avant remplacement de la contribution PID. Il utilise toutes les fenêtres réservées, le modèle pondéré et aucune perturbation ajoutée.

| Facteur de sollicitation | Couples vol–axe avec réduction | Pic maximal | Durée maximale | Impact RMS maximal |
|---|---:|---:|---:|---:|
| ×1 | 0/19 | 0 % | 0 ms | 0,043 °/s |
| ×1,5 | 1/19 | 4,55 % | 1,50 ms | 0,370 °/s |
| ×2 | 4/19 | 28,42 % | 4,99 ms | 1,031 °/s |

[Essais de sollicitation](stress.csv). Les facteurs supérieurs à un sont synthétiques. Le tangage Apex5 reste exclu, car un ajustement physique de l'ensemble V17 échoue.

## 3. Contrainte probabiliste

La marge instantanée est la distance de la sortie moteur la plus proche de 0 ou 100 %. Le déficit est la partie positive de 5 points moins cette marge. Le banc moyenne le déficit par fenêtre puis tire avec remise 512 ensembles de groupes temporels de deux secondes. Chaque tirage est identique pour la référence et le candidat. Un tirage défavorable augmente le déficit moyen dans au moins un scénario. En transfert, la V19 retient le pire taux entre les modèles sources. En dessous de deux groupes, la réserve est indéterminée et le candidat est écarté.

Le seuil de sélection est de 10 % de tirages défavorables. Les 5 points et 10 % sont des hypothèses exploratoires. Le risque concerne une augmentation du déficit de marge, même infime. Il ne mesure pas la probabilité réelle de perdre le contrôle. Une hausse du déficit peut se produire sans saturation. Les maxima de shortfall ne suffisent pas à reconstituer ce risque qui compare des scénarios appariés.

## 4. Résultats sur les vols réels

Le protocole conserve les cinq préférences, les six critères et les partitions V18. La sélection s'effectue avant toute lecture des références CHIRP. Le recalage par les balayages porte uniquement sur la réponse initiale. Les performances des réglages proposés restent simulées. Les trois sélecteurs sont réévalués avec le même mixer V19 sur les mêmes gestes. Le premier conserve les choix V18, le deuxième réoptimise avec le seul nouveau mixer, le troisième ajoute la contrainte de réserve.

| Test | Sélecteur | Propositions | Suivi et contraintes physiques réussis | Réussis avec réserve |
|---|---|---:|---:|---:|
| Local, 100 décisions | V18 | 74 | 70 | 21 |
| Local | Mixer seul | 80 | 77 | 19 |
| Local | V19 | 37 | 33 | 18 |
| Transfert, 45 décisions | V18 | 21 | 21 | 3 |
| Transfert | Mixer seul | 26 | 21 | 3 |
| Transfert | V19 | 6 | 6 | 3 |

Le changement du modèle de test explique pourquoi les 21 propositions de transfert V18 passent le contrôle physique V19 contre 9 dans le rapport V18. Les réglages n'ont pas changé. Sur les trois variations précédemment rejetées pour écrêtage, les déplacements maximaux du collectif atteignent respectivement 4,29 points en roulis du 18 septembre 00, 0,48 point en lacet du même vol et 1,02 point en lacet du 18 septembre 01. Le mixer peut absorber ces demandes dans le rejeu.

Sur les trois vols AOS Mini compatibles, chaque cible est réservée à tour de rôle. Les six propositions V19 se réduisent à deux cas distincts, tous deux en roulis, chacun partagé par les profils précision, amortissement et équilibre. Le risque estimé en sélection vaut 4,49 % dans les deux cas. Il atteint 18,95 % sur la cible du 7 septembre et 5,08 % sur celle du 18 septembre 00. Seul le second respecte encore le seuil. La sélection V18 donnait un cas conforme sur six distincts. La V19 améliore la proportion en s'abstenant davantage, sans augmenter le nombre absolu de succès en transfert.

[145 décisions](reserve.csv). v18, mixer et v19 sont les indices sélectionnés, 0 indique une abstention. Les colonnes suffixées par pass vérifient les limites et le score pondéré. reserved ajoute la réserve. Les colonnes eligible, reason et margin décrivent la présélection V18. Les préférences sont corrélées et ne constituent pas des répétitions indépendantes.

## 5. Reproduction

```bash
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_reserve.py
.venv/bin/python scripts/check_mixer.py
for file in reserve authority stress mixer; do cmp build/$file.csv doc/$file.csv; done
.venv/bin/python scripts/audit_reserve.py
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_motor_reserve.py tests/test_preferences.py
```
