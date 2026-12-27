# Peut-on proposer des PID à partir de vols Acro sans CHIRP ?

## Décision pour PID Tune

**Oui pour étudier un changement local, sous conditions. Les données actuelles ne permettent pas d’en faire une recommandation de la V1.** Nous avons testé deux méthodes sur les vols réels du dépôt. La première ne donne une estimation reproductible que sur une bande très étroite. La seconde produit des prédictions sur une bande plus large, mais se trompe souvent sur l’effet du changement. Je propose un banc expérimental indépendant du Tuning Advisor avant toute intégration.

La question décisive est de savoir si le modèle construit sur A prédit **la différence entre A et B** lorsque les gains changent. Une bonne reproduction du vol A avec ses propres données ne suffit pas. Les journaux du dépôt permettent un premier test rétrospectif avec six gains modifiés ensemble. Ils ne valident pas encore séparément P, I ou D.

[Banc Python](../scripts/study_closed_loop.py) · [Résultats détaillés](boucle-fermee.csv) · [Tests sur systèmes connus](../tests/test_closed_loop_study.py) · [Audit des blocages actuels](activation-conseils-v1.md)

Nouvelle expérience · [Troisième modèle avec mélangeur, eRPM et simulation temporelle](propulsion.md).

## 1. Ce qui est identifiable

On travaille localement sur un axe, à régime suffisamment constant et sans limitation. Les signaux sont synchronisés sur la grille Blackbox. Toutes les fonctions de transfert ci-dessous sont complexes et dépendent de la fréquence.

| Symbole | Signal ou modèle |
|---|---|
| R, Y | Consigne de vitesse et gyro filtré en °/s |
| E | Erreur R − Y |
| P, I, D, F | Contributions enregistrées, signées, en unités internes |
| U | Somme P + I + D + F avant limitations supposées négligeables |
| G | Dynamique effective de U à Y, incluant mixage local, propulsion, cellule, mesure et filtrage gyro |
| C, B, Q | PI sur E, dérivée filtrée sur Y avec signe négatif, voie anticipatrice équivalente sur R |
| V | Perturbations et dynamique omise ramenées à la sortie |

Le [code Blackbox de la révision 9d3558c3f](https://raw.githubusercontent.com/betaflight/betaflight/9d3558c3f/src/main/blackbox/blackbox.c#L1141-L1146) arrondit les termes séparément. La [boucle PID](https://github.com/betaflight/betaflight/blob/master/src/main/flight/pid.c) et le [mélangeur](https://github.com/betaflight/betaflight/blob/master/src/main/flight/mixer.c) illustrent les modulations et limites à reproduire. Ces deux liens vers la branche courante décrivent l’architecture générale. Avant une recommandation, figer et vérifier chaque révision réellement visée. Le banc utilise les contributions enregistrées et ne prétend pas émuler exactement ces versions.

    U = C(R − Y) − B Y + Q R
    Y = G U + V
    S = 1 / [1 + G(C + B)]
    H_pilote = G(C + Q) S
    H_injection = G C S

La dernière expression suppose que l’injection n’excite pas la voie RC de feedforward. Des corrections aux manches pendant le balayage peuvent encore la perturber. La dérivée agit sur la mesure. L’anticipation agit dans le numérateur du modèle linéaire et peut provoquer une saturation en pratique. Inverser directement H_pilote par H/(1−H) ne retrouve donc généralement pas la boucle G(C+B). L’[étude antérieure](autotune-sans-chirp.md) donne un contre-exemple.

Les estimations de suivi Welch, Wiener et FIR existantes décrivent R → Y avec le réglage en place. Elles restent utiles comme référence indépendante de l’ajustement du modèle. Un nouveau PID ne se simule pas en réinjectant la même erreur E ni en multipliant la trace D par un scalaire, car la trajectoire Y et les corrections futures changent.

### Le problème statistique de la rétroaction

Avec Sxy = moyenne de conj(X) Y, le quotient direct Suy/Suu vaut G + Suv/Suu. U réagit à V par le retour gyro. L’erreur ne disparaît donc pas forcément avec plus de données. Le banc compare ce quotient à **G_IV = Sry/Sru**, obtenu par projection sur la consigne. Il faut que R excite U et que Srv soit négligeable. Un pilote qui corrige le vent, une chute ou une oscillation peut violer cette deuxième condition. Une forte cohérence ne valide pas l’indépendance. Retarder arbitrairement la consigne ne résout pas ce problème.

Cette approche est apparentée à l’identification conjointe entrée–sortie présentée dans [la thèse de Wernholt sur l’identification fréquentielle multivariable](https://rt.isy.liu.se/research/reports/Ph.D.Thesis/PhD1138.pdf#page=61). Pour les méthodes directes, indirectes, par projection et le rôle du modèle de bruit, voir [Forssell et Ljung, Closed-loop identification revisited](https://www.sciencedirect.com/science/article/pii/S0005109899000229). La [validation de modèles de multicoptère par ArduPilot](https://en.ardupilot.org/copter/docs/systemid-model-development.html) illustre la comparaison en boucle fermée sur d’autres consignes.

## 2. Deux expériences sans CHIRP à l’apprentissage

### A. Réponse locale avec changement de gains

Pour chaque signal X, calculer A_X = Srx/Srr. Noter H = A_Y, p = A_P, i = A_I, d = A_D et f = A_F. Les éléments du modèle linéaire s’obtiennent sous les hypothèses précédentes.

    G = H / (p + i + d + f)
    C_P = p / (1 − H)      C_I = i / (1 − H)
    B = −d / H             Q = f

Pour des multiplicateurs α, β, γ appliqués aux gains P, I, D, poser M = αp + βi. En refermant la boucle et en simplifiant algébriquement, on obtient

    Z = (1 − H) [p + i + f + (1 − γ)d] + H M
    H'_injection = H M / Z
    H'_pilote    = H [M + (1 − H)f] / Z

La seconde formule suppose la même voie anticipatrice. Le banc évalue la première car la référence réservée est un balayage. La simplification évite certaines divisions intermédiaires fragiles. Elle ne crée aucune information quand l’erreur, la commande ou Z est trop faible. Une activation exigerait un contrôle explicite du conditionnement et une incertitude sur chaque terme. Un gain initial nul ne se crée pas par multiplication.

**Contrôle essentiel.** À gains inchangés et F nul, la première expression redonne H par construction. Sa concordance avec A ne valide pas la plante. Les tests comparent donc aussi la formule à un simulateur temporel récursif distinct avec retard, intégration, D filtré et feedforward, en modifiant P, I, D séparément puis ensemble. L’accord est vérifié sur 99 fréquences hors continu. Un autre test montre la dégradation de l’estimateur instrumental lorsque la consigne réagit à la perturbation.

### B. Modèle physique simplifié et simulation fréquentielle

On suppose une accélération proportionnelle à la commande avec un premier ordre et un retard pur. Le modèle absorbe les effets de filtrage et les délais non séparables dans ses paramètres effectifs.

    G(s) = K exp(−sτ) / [s (1 + sT)]      s = j 2πν

Pour chaque couple T de 1 à 20 ms par pas de 1 ms et τ de 0 à 10 ms par pas de 0,5 ms, résoudre le moindre carré complexe pour K réel positif. On minimise entre 5 et 30 Hz

    Σ Srr |s H − K exp(−sτ) (p+i+d+f)/(1+sT)|²

La régression emploie les moments croisés sans diviser directement par Sru. Le critère reste sensible aux pilotes réactifs, à la fuite spectrale et aux variations de régime. Le banc estime C_P et C_I par projection des termes sur E, et B par projection de −D sur Y. Ces projections sont des approximations des lois effectives de la session. On simule ensuite

    C' = α C_P + β C_I
    H'_injection = G C' / [1 + G(C' + γ B)]

Le score de 5 à 60 Hz inclut volontairement une zone d’extrapolation de G au-dessus de 30 Hz. Les projections du contrôleur utilisent la grille complète du vol libre. Ce test de résistance ne qualifie pas cette bande. Les variantes sont évaluées en fréquence. Le simulateur temporel du test est un système synthétique connu, pas un jumeau Betaflight complet.

## 3. Protocole reproductible

Depuis la racine du dépôt, avec l’environnement existant, exécuter les commandes suivantes.

```bash
.venv/bin/python scripts/study_closed_loop.py > build/boucle-fermee.csv
cmp doc/boucle-fermee.csv build/boucle-fermee.csv
.venv/bin/pytest -q tests/test_closed_loop_study.py
```

- Sept journaux mixtes et une session par fichier. Les six premiers utilisent 9d3558c3f, le dernier db7df6e48. Le lacet de 8.bbl n’a pas de colonne axisD et son D est nul. Le banc l’écarte, soit 20 couples vol–axe traités sur 21. Les deux anciens journaux sans consigne directe restent hors étude.
- L’ajustement utilise seulement les plages Acro libres de la RC2. Rejet des trames non finies et des contacts avec les limites moteur, sans franchir les séparations temporelles. Une marge positive ne garantit pas l’absence de limitation de somme PID ou de redistribution par le mélangeur. Le test modifie fortement les trames exclues et vérifie que les projections ne bougent pas.
- Welch de la RC2, Hann de 1 024 points, recouvrement 50 %, contrôle d’horloge, environ 1,95 Hz par point. La phase CHIRP ne fournit aucune entrée de la régression. Deux balayages par axe servent uniquement à la notation. Leurs réponses de suivi doivent être acceptées par le noyau et concorder à 15 % près. Pour la comparaison des plantes, exiger aussi 15 % d’accord entre les deux G_IV issus des balayages. Cette référence reste une estimation.
- Sélection exploratoire A entre 5 et 100 Hz, au moins 12 fenêtres, puissance de consigne au-dessus du plancher Welch, cohérence quadratique R–Y ≥ 0,8 et R–U ≥ 0,5. En mode strict, ajouter le vote temporel Welch et trois quarts sur quatre avec cohérence R–U ≥ 0,5 et écart relatif de G ≤ 25 %. Ces seuils sont expérimentaux. Les quarts et fenêtres ne sont pas des répétitions indépendantes.
- Comparaison intervol uniquement sur AOS Mini, roulis et tangage. Les gains du profil B sont connus, aucune mesure de réponse de B ne sert à ajuster le modèle A. Les grilles doivent concorder à 0,02 % relatif. Les réglages de six gains changent ensemble sur deux des trois paires. L’identité physique et les conditions ne sont pas certifiées.
- Le CSV publie les motifs d’absence de couverture par les décomptes de points. Les erreurs de plante et de suivi sont les médianes de 100 |prédiction/référence − 1| sur les points communs, phase comprise. Les agrégats ci-dessous donnent le même poids à chaque couple évaluable. Une case vide indique une absence de résultat.

## 4. Résultats sur les vols réels

### Dans le même journal, parties libres contre balayages réservés

| Méthode | Couples évaluables | Points de plante cumulés | Erreur de G | Quotient direct sur les mêmes points | Erreur de suivi simulé |
|---|---:|---:|---:|---:|---:|
| A exploratoire | 6/20 | 14 | 19,7 % | 43,5 % | 10,0 % |
| A stricte | 2/20 | 4 | 16,3 % | 37,2 % | 11,7 % |
| B structurée | 20/20 | 531 | 41,1 % | 86,3 % | 57,4 % |

Les bandes diffèrent, le tableau ne classe pas directement les modèles. En mode strict, seuls le roulis et le tangage de 8.bbl passent à 5,92 et 7,89 Hz. Le feedforward est actif et D Max configuré sur ces axes. La variation de D y est particulièrement incertaine. Même en exploratoire, aucun point ne dépasse 11,73 Hz. Aucune prédiction A avec changement de PID n’est évaluable sur AOS Mini.

Le modèle B fournit des chiffres même quand l’instrument est faible. **13 ajustements sur 20 touchent une borne de T ou τ.** Une prédiction disponible peut donc dépendre fortement du modèle imposé. Les 531 points incluent les extrapolations. On ne peut pas en déduire une marge de stabilité fiable.

### Changement de profil AOS Mini

A7 et A18 sont les fichiers 00 des 7 et 18 septembre avec les mêmes gains, B18 le fichier 01 du 18 septembre. Les triplets P/I/D enregistrés passent de 33/52/26 à 26/42/8 en roulis et de 58/98/44 à 46/78/13 en tangage. Ce sont des historiques de vol.

Pour évaluer la prédiction du changement, distinguer deux scores. Le premier compare la simulation absolue à la réponse B. Le second soustrait la réponse initiale de chaque côté, sur les mêmes points acceptés par les deux références.

    erreur_Δ = 100 ‖(H_sim_B − H_sim_A) − (H_ref_B − H_ref_A)‖₂
                      / ‖H_ref_B − H_ref_A‖₂

Prédire zéro changement donne 100 %. Au-dessus, la simulation fait moins bien. Les deux références CHIRP n’interviennent ici qu’après calcul des deux simulations.

| Source → cible | Axe | Points Δ | Erreur absolue avec PID initiaux | Avec PID cibles | Erreur Δ |
|---|---|---:|---:|---:|---:|
| A7 → B18 | Roulis | 25 | 57,7 % | 62,7 % | 148,4 % |
| A7 → B18 | Tangage | 28 | 68,7 % | 64,0 % | 140,2 % |
| A18 → B18 | Roulis | 25 | 118,0 % | 72,2 % | 146,8 % |
| A18 → B18 | Tangage | 28 | 127,2 % | 59,7 % | 119,0 % |
| B18 → A7 | Roulis | 25 | 53,3 % | 25,7 % | 27,1 % |
| B18 → A18 | Roulis | 25 | 58,4 % | 28,6 % | 27,7 % |
| B18 → A7 | Tangage | 28 | 125,7 % | 148,8 % | 420,8 % |
| B18 → A18 | Tangage | 28 | 119,7 % | 138,6 % | 382,3 % |

La simulation réduit l’erreur absolue dans cinq cas mais prédit mieux la variation dans deux seulement. Ces deux succès utilisent le même journal source et le même axe. Il ne s’agit pas de huit essais indépendants. Les écarts entre A7 et A18 à réglages constants montrent aussi pourquoi le test doit intégrer les variations de régime et la répétabilité A/A.

## 5. Comment passer de l’étude à une proposition de PID

### Prochaine expérience sans balayage imposé au pilote

1. **Séparer les cas d’usage.** Accepter les vols ordinaires immédiatement pour mesurer le suivi, l’activité des termes et les symptômes. Si la consigne excite trop peu la dynamique, indiquer les gestes qui manquent. Un relevé complémentaire peut rester en Acro classique avec des manœuvres usuelles, répétées sur un axe, dans les deux sens et à régimes comparables. Écarter les passages simultanés sur plusieurs axes pour le premier modèle. Conserver les passages saturés dans le bilan des risques.
2. **Former des lots réellement distincts.** À partir des groupes de gestes F07/F11, séparer par vol l’identification, le choix du modèle et la validation finale. Comparer les gestes par sens, amplitude, gaz, tension, régime moteur et état initial. Tester les résultats en retirant chaque geste dominant. Réaliser aussi des répétitions A/A à matériel et réglages confirmés pour établir la dispersion. Une séparation par fenêtres recouvrantes est exclue.
3. **Vérifier la commande.** Comparer la somme PIDF au différentiel des moteurs reconstruit avec le mélangeur et les limites de la révision. Contrôler signe, unité, horloge, saturation et désynchronisation des termes. Si disponibles, exploiter les eRPM comme observation intermédiaire de la propulsion. Ne pas traiter les eRPM ou les commandes moteur comme instruments indépendants du retour gyro.
4. **Comparer des modèles concurrents.** Conserver A comme contrôle sur bande observée. Pour B, séparer propulsion, dynamique de vitesse et délais des filtres connus. Tester un modèle discret par erreur de prédiction avec bruit coloré, un régresseur multiaxe si les commandes sont assez indépendantes et une version simple de référence. Mesurer les résidus, leur corrélation avec les commandes passées et la sensibilité aux bornes et aux retards. Rejeter une identification mal conditionnée ou dominée par les hypothèses. Une faible erreur à un pas peut masquer une mauvaise simulation libre.
5. **Rejouer intégralement le contrôleur.** Simuler à la cadence PID, puis reproduire l’échantillonnage Blackbox pour comparer les sorties. À chaque pas, mettre à jour le gyro simulé, l’erreur, P, I avec ses limites, D filtré, F, les modulations actives, la somme et le mélangeur. La perturbation de sortie à réglage constant peut servir à une analyse de sensibilité, avec et sans rejeu de ce résidu. Elle mélange bruit, erreur de modèle et vent. Ne pas la présenter comme une perturbation connue. Tester séparément les incertitudes de retard, de charge et de bruit. La consigne rejouée est fixe, la réaction future du pilote reste inconnue.
6. **Évaluer hors apprentissage.** Avant de chercher un gain, reproduire le réglage de départ sur des gestes non vus. Comparer l’effet prévu à des vols B indépendants avec un seul changement, puis au prédicteur de variation nulle et aux répétitions A/A. Publier erreurs par axe, taux d’abstention, taux d’erreur de sens et fréquence des effets secondaires manqués. Réserver les balayages existants à une vérification complémentaire. Des paires classiques A/B correctement documentées permettent cette validation sans CHIRP.

### Première règle à tenter

Commencer par **P en roulis**, à I, D, F et filtres fixes. Restreindre le domaine aux cas où l’action P est observable, les conditions comparables et la marge moteur documentée. Le choix du roulis est une priorité de recherche, pas une validation du modèle. I exige des séquences lentes, une observation de la dérive et une restitution correcte de l’intégrateur. D exige une identification à plus haute fréquence et des contrôles de bruit, de retard et de saturation que les fréquences strictes observées ici ne couvrent pas.

Pour chaque entier admissible de la révision, recalculer la trajectoire sur chaque modèle compatible avec les observations. Comparer les différences à la valeur actuelle sur les mêmes gestes. Une proposition doit améliorer le suivi au-delà de l’effet minimal fixé sur les répétitions A/A et respecter les tolérances de rebond, de bruit D et de marge moteur sur les axes affectés. Utiliser des rééchantillonnages par vol, puis par groupe de gestes, pour mesurer la fragilité de la décision. Si les modèles plausibles ne s’accordent pas sur le sens, s’abstenir. Refuser toute conclusion de stabilité si une zone critique dépend d’une extrapolation non validée.

Conserver uniquement les crans contigus confirmés. Présenter l’intervalle, les écarts signés, le premier essai le plus proche, les preuves et les conditions de retour. Ne jamais combler un trou entre deux valeurs. Pour la V1 actuelle, la simulation sert à **présélectionner** les crans à qualifier. Le contrat de `advisor.gains` exige toujours une calibration et une validation indépendante de chaque cran. Remplacer cette exigence par une validation du modèle sur un domaine constituerait une nouvelle décision de spécification, avec ses propres essais sur appareils réservés.

### Ordre d’intégration proposé

| Étape | Composant | Condition de passage |
|---|---|---|
| Banc hors ligne | `scripts/study_closed_loop.py` et résultats versionnés | Reproduction synthétique, absence de fuite CHIRP et publication des échecs réels. Réalisé ici. |
| Identification locale | Module expérimental séparé de `analysis.identification` qui estime déjà le suivi | Modèles stables au retrait de gestes, dynamique observable dans la bande utile et meilleure prédiction sur des vols réservés |
| Simulateur temporel | Adaptateur PID par révision, état initial et mélangeur explicites | Reproduction du contrôleur enregistré puis validation A/A et A/B sur des réglages isolés |
| Décision | `advisor.gains`, synthèse et suivi F21 | Domaine et tolérances gelés, preuves indépendantes, refus testés et cohérence Qt/JSON |

**Décision à ce stade.** Garder les deux estimateurs hors de la production. La prochaine donnée la plus utile est une série documentée de vols classiques à configuration constante puis avec un seul P modifié, avec les termes PIDF, moteurs, régime, tension et filtres enregistrés. Une simulation exacte d’un modèle mal identifié peut produire une plage très précise et néanmoins fausse.
