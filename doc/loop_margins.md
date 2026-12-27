# V32 expérimentale — marges de boucle, recherche continue et incertitude

[Modèle](../scripts/loop_margins.py) · [Banc](../scripts/study_loop_margins.py) · [Contrôle de convergence](../scripts/check_loop_peak.py) · [Tests](../tests/test_loop_margins.py) · [V31](multiband.md) · [PID et filtres V33](wideband.md)

**Décision.** Les trois candidats issus de la grille dense V31 restent les meilleurs selon les contraintes ponctuelles d’apprentissage. Aucun ne satisfait les critères sur les données réservées. Les incertitudes de réajustement empêchent aussi de conclure à une dégradation certaine. Le Tuning Advisor reste inchangé.

## 1. Marges de gain, phase et retard

À chacun des 21 points de fonctionnement du modèle local multivariable nominal, on ouvre un axe en maintenant les autres boucles fermées. Pour la sensibilité S = (Id + G K)⁻¹, le rapport de retour de l’axe j vaut 1 / Sⱼⱼ − 1. La phase est déroulée en fréquence. Le calcul interpole linéairement les dB et la phase entre échantillons.

- À chaque traversée de l’axe réel négatif, la marge de gain signée est l’opposé du gain en dB.
- À chaque traversée de 0 dB, la marge de phase signée est l’écart angulaire à −180°, ramené entre −180° et +180°. Le retard équivalent en secondes est cet angle en degrés divisé par 360 fois la fréquence en Hz.
- Le CSV indique les minima signés des croisements observés et le nombre de points de fonctionnement où chaque mesure existe. Une cellule vide correspond à un croisement absent de la bande.

Pour les sept profils d’origine, les marges de phase et retard sont mesurables sur les 21 couples vol–axe. Leurs minima par couple vont de 21,36° à 69,62° et de 2,28 à 10,66 ms. La marge de gain est observable sur les 14 couples de roulis et tangage. Aucun des sept lacets ne présente le croisement nécessaire. Les deux minima négatifs concernent le roulis des Flip Mini.

Ces résultats décrivent les modèles identifiés sur les gestes ordinaires dans la bande 5–60 Hz. Un minimum négatif, plusieurs croisements ou un croisement absent demandent de vérifier la dynamique hors bande et la qualité du modèle. Ces diagnostics par axe ne permettent pas de conclure à la stabilité réelle du drone. Ils ne servent pas à autoriser une modification des PID.

[Marges des profils d’origine et des candidats sur les modèles de test](stability_margins.csv)

## 2. Recherche entre les points de fonctionnement

Le banc conserve les bornes entières, les trois bandes et les critères de la V31. Il rejoue sept recherches temporelles et cinq recherches multi-vol. Les candidats qui passent les 50 puis les 210 scénarios fixes sont départagés après raffinement. Pour chacune des dix combinaisons de structure, gain et retard, le banc repère les maxima locaux de chaque perte sur les 21 points de charge. Il examine aussi les intervalles en bordure, puis effectue 14 itérations de recherche ternaire dans chaque voisinage. La réponse du drone et les coefficients de commande sont interpolés avant de refermer la boucle. Toutes les valeurs évaluées, y compris les points initiaux, contribuent au pire cas.

Le raffinement porte sur la charge continue entre les trois régimes. Les fréquences, les perturbations de gain et les retards restent discrets. Des extrema étroits peuvent être manqués. Ce procédé ne garantit pas un maximum global.

| Test réservé | Pire gain global simulé | Critère en échec | Grille dense V31 | Raffinement V32 |
|---|---:|---|---:|---:|
| AOS Mini 7 septembre 00, gestes | +0,871 % | Hausse du pic de sensibilité | +2,750 % | +2,750 % |
| AOS Mini 18 septembre 01, gestes | +0,599 % | Suivi de 40 à 60 Hz | −0,0098 % | −0,0098 % |
| AOS Mini 7 septembre 00, vol entier | +0,644 % | Hausse du pic de sensibilité | +2,171 % | +3,839 % |

La limite relative du pic de sensibilité est de +2 %. Le transfert sur le vol entier part du profil réduit du 18 septembre 01. Le même modèle du 7 septembre simule ce profil et le candidat. Il ne s’agit pas d’un essai physique des nouveaux PID.

### Vérification du maximum

Un second calcul reconstruit les modèles depuis les trois centres sur des grilles uniformes. Le pire écart apparaît sur le modèle diagonal avec un gain multiplié par 1,1 et 0,5 ms de retard supplémentaire. À 10 001 points, le maximum se situe à 46,52 % du trajet entre les centres de charge basse et moyenne, à 11,73 Hz pour le candidat. Cette position ne correspond pas à un pourcentage de gaz.

| Points de charge | Hausse maximale du pic |
|---:|---:|
| 21 | 2,1712 % |
| 201 | 3,7214 % |
| 1 001 | 3,8124 % |
| 10 001 | 3,8394 % |
| Recherche adaptative | 3,8390 % |

[Recherches et candidats](stability_search.csv) · [Balayage uniforme](stability_convergence.csv)

## 3. Critères tenant compte de la dispersion mesurée

Chaque source d’apprentissage est découpée en cinq blocs chronologiques de groupes de deux secondes. On réidentifie les modèles cinq fois en retirant successivement un bloc, puis on réévalue le même candidat avec la recherche continue. Pour chaque critère, le rayon est le 90e percentile des écarts absolus au calcul sur la source complète. En multi-vol, on prend le maximum des rayons des sources. Les données réservées ne participent pas au calcul des rayons.

Le banc conserve les seuils bruts de la V31 et produit une deuxième décision. Un résultat est étayé si tous les critères restent strictement favorables après soustraction du rayon à leur marge au seuil. Il est rejeté si au moins un dépassement reste défavorable même après ajout du rayon. Les autres cas sont indéterminés et restent sans recommandation.

| Test | Écart défavorable au seuil | Rayon du critère | Décision |
|---|---:|---:|---|
| 7 septembre, gestes | 0,750 point | 4,206 points | Indéterminé |
| 18 septembre, gestes | 0,0098 point | 0,230 point | Indéterminé |
| 7 septembre, vol entier | 1,839 point | 3,088 points | Indéterminé |

Ces rayons décrivent la sensibilité au choix des gestes d’apprentissage. Les cinq réajustements se recouvrent, ils ne mesurent pas les biais communs des modèles. Le percentile utilisé ne constitue pas un intervalle de confiance à 90 %. Un seul AOS Mini possède le profil réduit. Les CHIRP ne participent ni à la sélection ni au calcul des rayons.

[Critères bruts, rayons et décisions](stability_validation.csv)

## Reproduction depuis la racine

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python -W error::RuntimeWarning scripts/study_loop_margins.py
OPENBLAS_NUM_THREADS=1 .venv/bin/python -W error::RuntimeWarning scripts/check_loop_peak.py
OPENBLAS_NUM_THREADS=1 PIDCORE_CORPUS=1 .venv/bin/pytest -q -W error::RuntimeWarning tests/test_loop_margins.py tests/test_multiband.py
```

Le banc écrit les CSV dans build/. Les candidats V31 et le cas du contrôle de convergence sont lus dans les références archivées de doc/. Les tests recalculent les trois tableaux principaux, vérifient les croisements synthétiques, les extrema entre points et les critères d’incertitude.
