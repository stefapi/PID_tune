# Activer les recommandations numériques en V1

## Décision proposée

Conserver la RC2 comme référence. Pour la prochaine candidate, séparer visuellement **simulation sur objectif choisi** et **réglage recommandé à partir du vol**. Les simulations LPF et TPA peuvent déjà servir sur un journal réel. Elles répondent à une question conditionnelle. Seule une règle validée peut conclure que le changement est utile pour ce drone.

Commencer par corriger la qualification du risque mécanique. Ajouter ensuite une première règle par lot, avec une seule valeur si un seul cran est confirmé. La [recette de publication](v1/plan-developpement.md#recette-de-publication) exige un cas indépendant chiffré dans chacun des lots A, B et C. Les essais suivants sont des propositions de travail et restent à réaliser.

## Pourquoi la RC2 ne propose rien

[Audit détaillé](readiness-rc2.json), reproductible sur la révision 1a952ea avec le script d’audit ajouté après le gel. Depuis la racine du dépôt avec l’environnement du projet actif, exécuter `python scripts/audit_readiness.py > build/readiness.json`. Le script examine les sessions décodables de la famille prise en charge, sans modifier la décision. Les deux journaux 3.1.x sont hors périmètre.

Les sept sessions 2025.12.x représentent six empreintes de configuration et 105 lignes de gains. Parmi elles, 38 sont à zéro et les **67 actives sont toutes bloquées avant la calibration**. Les motifs se cumulent.

| Prérequis | Gains concernés | Ce que le code mesure |
|---|---:|---|
| Harmonique moteur H1 | 67 | Présence d’une piste persistante liée au régime |
| Pic mécanique | 67 | Au moins une carte mécanique sur cet axe, H1 comprise |
| Moteurs à bas gaz | 33 | Contrôle d’autorité sur l’axe |
| Atténuation gyro | 9 | Contrôle de filtrage |

Dans `advisor/__init__.py`, une même carte H1 peut alimenter `notches.rpm` et `context[axis].peaks`. Dans `advisor/gains.py`, chacun suffit à bloquer les cinq gains de l’axe. Les [33 pistes RPM](filters-10b.csv) ont un rang configuré. Cette information ne mesure ni le niveau résiduel ni l’efficacité du filtre.

Sur 21 couples session–axe, 15 ont les quatre mesures de garde complètes selon leurs dénominateurs. Parmi eux, seuls trois n’ont que H1 comme pic et aucun autre blocage hors RPM et mécanique. Ce sont les lacets de l’AOS Mini du 7 septembre et des deux FlipMini. Cela représente neuf gains à réexaminer. **Aucun n’est qualifié.** Les termes PID, les limites, la représentativité des gestes et le domaine de calibration restent à contrôler. Les autres axes n’ont pas tous les mêmes prérequis.

## Ce que permettent les paires réelles

Le rapprochement par nom, carte et firmware suggère quatre paires. Il ne certifie pas l’identité physique. Deux paires AOS Mini changent six gains ensemble. FlipMini change six gains et le LPF2 du D. Aucun effet individuel ne peut en être déduit. La dernière paire AOS Mini possède la même empreinte de configuration. Elle illustre la variabilité de deux sessions entières.

| Roulis AOS Mini, réglages enregistrés identiques | 7 septembre, session 00 | 18 septembre, session 00 |
|---|---:|---:|
| Erreur RMS en °/s | 16,44 | 13,04 |
| Rebond médian en °/s | 7,20 | 0,95 |
| Puissance D de 100 à 400 Hz en unités brutes² | 6,34 | 3,27 |
| Marge minimale aux arrêts en % | 0 | 0 |

Un classement naïf avant/après attribuerait un bénéfice à un réglage inchangé. Les gestes ne sont pas appariés ici. Cette paire seule ne permet pas de fixer un seuil de détection. Utiliser les témoins F07, les classes de gaz et les bandes communes. Conserver les arrêts saturés pour l’étude de l’autorité et les séparer des arrêts utilisés pour estimer l’amortissement.

## Travaux proposés avant activation

### 1. Distinguer une piste détectée d’un risque mesuré

- Regrouper les preuves de même piste, axe et fenêtre. Maintenir l’inspection RPM, y compris si elle est masquée.
- Comparer la puissance autour de la piste au fond local sur les signaux disponibles avant et après filtrage, aux mêmes fenêtres et classes de régime. Distinguer le pic fixe, la piste moteur et les rangs ambigus. Vérifier la puissance résiduelle dans D et la couverture fréquentielle. Ne pas déduire une atténuation d’un simple rang configuré.
- Prévoir trois états. Une mesure préoccupante bloque les changements dépendants. Une mesure insuffisante maintient l’abstention pour ces changements. Un résidu dans un domaine validé permet d’examiner les autres critères. Fixer les seuils sur données de calibration, puis mesurer les erreurs sur données réservées. Conserver les blocages d’autorité en présence de saturation pertinente.
- Tester le même pic avec trois jeux de preuves, résidu faible confirmé, résidu élevé et signal aval absent. Vérifier que le dernier cas ne bénéficie jamais du premier.

### 2. Qualifier trois premières règles restreintes

| Lot et cas proposé | Calcul possible | Preuve requise avant de proposer |
|---|---|---|
| A · P en roulis | Comparer l’erreur RMS à gestes appariés | Amélioration répétée au-delà de la variabilité à réglage constant, sans dégradation hors tolérance du rebond, de la puissance D et de la marge moteur |
| B · LPF2 du D statique | Chercher les crans compatibles avec les contraintes de retard et d’atténuation de F20 | Entrée de l’étage disponible à pleine cadence pour le rejeu, validation en vol du résidu et du suivi sur tous les axes concernés |
| C · TPA classique, branche haute | Inverser le facteur théorique à gaz donnés | Entrée de gaz et branche identifiées, problème reproductible à haut régime, contrôle du suivi et de l’autorité à gestes comparables sur chaque axe affecté |

Exemple de présentation immédiate sur AOS Mini du 7 septembre, dans la zone de simulation uniquement. Le modèle PT3 à 120 Hz donne 115–117 Hz pour une demande de 0,50 dB supplémentaire à 560,686 Hz avec le budget de retard initial. Le TPA enregistré à 50 % donne 58–62 % si l’utilisateur demande 30 ± 1 points d’atténuation à 70 % de gaz. Le vol ne justifie à lui seul aucun de ces deux objectifs. Ne pas les présélectionner comme essais.

### 3. Construire un jeu indépendant sans CHIRP

1. Confirmer le matériel, les hélices, la batterie, le profil actif, le firmware et la configuration complète, y compris les curseurs. Conserver les empreintes des fichiers et les réglages non journalisés. Vérifier que la cadence et les voies enregistrées permettent le calcul visé.
2. Constituer plusieurs répétitions à réglage constant A/A. Apparier par axe, sens, amplitude, gaz, état de saturation et type de geste. Mesurer la dispersion entre vols. Fixer avant validation l’effet minimal utile, les tolérances, la couverture et les critères de rejet. Les fenêtres d’un même fichier ne sont pas des vols indépendants.
3. Constituer des paires A/B à modification unique vérifiée. Alterner l’ordre pour limiter les effets de dérive. Revenir à la référence entre familles. Réserver les fichiers de validation avant d’ajuster les seuils. Estimer les incertitudes par vol ou paire et publier les cas défavorables. Réserver aussi une machine pour tester toute prétention de généralisation.
4. Le contrat actuel des gains exige au moins une paire de calibration et une paire de validation distinctes par valeur entière, sans réemploi de fichier ni du vol analysé. Pour un cran cela représente quatre fichiers d’essai, pour trois crans douze, hors A/A et vol cible. Ce minimum logiciel ne prouve pas une puissance statistique suffisante. Prévoir des répétitions selon la dispersion observée. Ne jamais combler un cran absent par interpolation.

### 4. Brancher les résultats et contrôler la candidate

- **Gains.** Le registre `gains.QUALIFIED` est vide. Sa clé inclut nom du drone, carte, firmware et configuration enregistrée. Une calibration ne se transfère donc pas automatiquement à un autre appareil. Vérifier aussi l’identité du matériel et les paramètres absents avant toute extension du domaine. Les objets `Trial` contiennent des delta déjà calculés. Ajouter un import reproductible depuis les preuves A/B qui vérifie les fichiers, l’unicité du changement, les unités et les rôles des vols avant revue.
- **Filtres et autres paramètres.** En RC2, les modules `filters.py` et `advanced.py` fixent `proposal` à `None`. Ajouter des producteurs de propositions qualifiées avec clé canonique, unité, valeur actuelle, axes et preuves par cran. Le TPA possède plusieurs paramètres dans une ligne. Désigner explicitement celui qui peut varier. Étendre F21 au-delà des cinq gains et conserver les résultats distincts par axe. La synthèse actuelle exige des cibles et tolérances identiques pour fusionner les lignes.
- **Qualification.** Le script `qualify_beta.py` fige une liste de directions vide et refuse les propositions sur le corpus de développement. Garder la RC2 intacte. Pour la candidate suivante, figer le registre et ses empreintes, les refus attendus et un jeu indépendant de cas positifs. Vérifier les bornes, le premier essai, le retour arrière, les conflits et la comparaison de B dans Qt et JSON.
- **Sortie.** Rejouer T21–T26 avec un cas réel positif et des refus par famille, publier les effectifs et limites, puis reconstruire la candidate. La qualification native de Windows et les autres critères de publication restent indépendants.

## 1.1-P · Préparation des essais multivols

Le tableau Fourchettes examine les réglages enregistrés, les profils et les gestes communs. Les comparaisons au vol actif sont descriptives. Elles ne sont jamais réutilisées comme essais indépendants.

Pour reconstruire une paire déjà affectée à la calibration ou à la validation, `advisor.multivol.reviewed_trial` prend deux sessions, un axe, une clé canonique, le rôle et un minimum de paires fixé avant l’analyse. Il retourne la signature de la configuration A et un `Trial` à examiner. La procédure accepte P, D, D Max et les quatre passe-bas PT statiques. I et Feedforward exigent d’autres gestes. Vérifier séparément le matériel, les éléments non journalisés, les répétitions A/A et les critères de validité avant toute inscription au registre.

Les écarts B moins A utilisent les médianes de l’erreur RMS et du pic inverse en °/s, la médiane de la puissance D brute entre 100 et 400 Hz et le minimum de la marge moteur en points sur les fenêtres appariées. La puissance provient du carré de l’indice RMS de chaque geste. Le rebond en pourcentage affiché dans Tendances a une autre unité. Une saturation ou une mesure manquante invalide la paire.

Le registre `filters.QUALIFIED` est indexé par signature, paramètre et axe. Chaque cran retenu doit réduire la puissance D au-delà du minimum fixé, respecter les tolérances, rester dans l’enveloppe simulée et satisfaire les contrôles de disponibilité et de risque. Les trois axes doivent partager une plage entière confirmée. Un fichier utilisé sur plusieurs axes doit conserver sa paire, sa valeur et son rôle. La vérification F21 dédiée aux gains ne s’étend pas encore aux filtres. Aucune calibration réelle n’est publiée avec ce lot.

### Calibration personnelle (1.1-Q)

L’assistant de Réglages conserve dans la base locale des profils les essais A/A, A/B et leur reproduction indépendante. Le dossier distingue le profil, sa révision, le fichier et la session de référence, la configuration et le paramètre. Le premier enregistrement fixe le seuil de gestes appariés. Les filtres communs exigent des mesures complètes sur les trois axes avant enregistrement.

La validation désigne ici la collecte sur de nouveaux fichiers. Elle ne démontre ni que les écarts dépassent la variabilité naturelle, ni qu’un changement est bénéfique. Les mesures de rebond, d’erreur RMS, de puissance D et de marge moteur restent disponibles pour examen, quel que soit leur signe. Le registre de règles qualifiées reste indépendant.

### Lecture des écarts personnels (1.1-R)

Pour chaque mesure et chaque axe, le repère est le maximum des valeurs absolues des écarts A/A retenus. Les essais A/B sont regroupés par valeur B exacte et par rôle. Chaque paire compte une fois, quel que soit le nombre de gestes appariés. Une égalité au repère reste dans la variation observée. Une amélioration doit le dépasser strictement dans tous les essais des deux rôles sur chaque axe requis. Un seul dépassement défavorable sur une mesure surveillée est prioritaire. Les paires écartées ne participent à aucun calcul.

Le maximum observé dépend de la taille de l’échantillon et des valeurs extrêmes. Un repère nul ne garantit aucune précision instrumentale. Il ne s’agit ni d’un intervalle de confiance ni d’un seuil minimal d’intérêt pratique. Le bilan est recalculé à partir du dossier local et reste indépendant des règles qualifiées.

### Sensibilité au retrait d’une paire (1.1-S)

Dès qu’une répétition, une calibration et une validation sont disponibles, le bilan utilise toutes les répétitions A/A retenues et les seules paires A/B de la valeur sélectionnée. Il retire virtuellement chaque paire une fois, simultanément sur tous les axes, et recalcule les repères A/A, les conclusions par mesure et le verdict. Le retrait d’une paire unique dans son rôle compte comme dossier incomplet. Les changements de verdict sont comptés uniquement lorsque les trois rôles subsistent.

Cette analyse décrit l’influence des paires observées. Elle ne permet pas de désigner un fichier fautif au sein d’une paire, de sélectionner les seuls vols favorables ou d’estimer une probabilité de réussite. Elle n’écrit ni exclusion ni règle de calibration.

### Plan de collecte depuis le bilan (1.1-T)

Le plan reprend la valeur B sélectionnée, les répétitions communes, les paires A/B retenues pour cette valeur et le seuil du dossier. Avant le premier enregistrement, il affiche le seuil choisi dans l’assistant. Une dégradation sur le dossier complet ou révélée par un retrait simulé donne priorité à la vérification des mesures. La fiche mentionne le premier axe et la première mesure concernés. Le détail reste disponible dans le bilan.

En l’absence d’alerte, la première étape vide est prioritaire, dans l’ordre répétition, calibration, validation. Une fois les trois étapes représentées, la fiche recherche dans le même ordre la première étape avec une seule paire. Le nombre de fichiers manquants est le double de la somme des déficits par étape, chaque déficit étant borné à zéro si deux paires ou plus sont présentes. Les paires supplémentaires d’une étape ne compensent pas une autre étape.

Quand chaque étape dispose de deux paires ou plus, un verdict changeant lors d’un retrait conduit à examiner les paires influentes. Sinon, le plan annonce la fin de la collecte. Aucun de ces états ne produit de cible ni de commande Betaflight.

### Sélection des vols du plan (1.1-U)

La recherche porte uniquement sur les sessions importées. Elle écarte le fichier de référence, les fichiers réservés et les vols non associés au même profil. Les contrôles portent sur le matériel, le firmware, la fréquence et les paramètres enregistrés. Pour une paire A/B, la valeur B sélectionnée dans le bilan limite la recherche à cette valeur exacte. En première calibration, sans valeur B connue, les changements isolés admissibles restent disponibles.

L’ordre de l’import détermine la présélection, indépendamment des résultats mesurés. Le choix du premier vol exclut du second sélecteur toutes les sessions du même fichier. L’assistant vérifie la paire avant le transfert, puis à l’analyse. Le transfert seul n’écrit aucune mesure. Une alerte du bilan qui suspend les essais désactive la recherche guidée.

### Contrôle préalable des gestes (1.1-V)

La vérification reprend le même appariement des arrêts, les exclusions locales et les mêmes contrôles numériques que le calcul des écarts. Le tableau indique le nombre de correspondances et les motifs de refus, sans présenter les gains ou dégradations de la paire avant enregistrement. Il distingue l’absence de correspondance, une analyse indisponible, les mesures non finies ou absentes et une marge moteur nulle ou négative.

Chaque axe requis est examiné même si un autre axe échoue au contrôle des mesures. Un excédent sur un axe ne compense aucun déficit sur les autres. Le résultat est temporaire. L’enregistrement réexamine les données et le protocole, sans réutiliser le résultat de la vérification.

### Détail des arrêts par axe (1.1-W)

Le contrôle facultatif conserve les motifs produits par le classement existant et les associations finales. Il ne modifie ni les seuils ni l’ordre de sélection. Les motifs de refus affichés pour un arrêt sans candidat compatible sont ceux qui sont communs à toutes les comparaisons du même axe avec des arrêts non exclus. Si leur intersection est vide, le tableau signale que les critères varient selon le geste comparé.

Les arrêts compatibles mais non retenus distinguent une fenêtre de réponse inutilisable, des fenêtres inutilisables dans l’autre journal et des correspondances déjà attribuées. Les heures sont relatives à chaque session. Le détail reste en mémoire pendant la vérification et n’ajoute aucune donnée au dossier de calibration.

### Superposition des gestes (1.1-X)

Le détail temporaire conserve les entrées de commande de chaque arrêt pendant la vérification. La vue réutilise la grille de classement de −150 à 0 ms inclus, au pas de 1 ms. Elle restitue le signe de la consigne principale, sans étirer la durée du geste. L’écart RMS affiché est la racine de la moyenne des carrés des différences entre les 151 consignes signées. Si un profil manque, sa courbe et l’écart RMS restent indisponibles.

La comparaison libre utilise les critères d’entrée existants. Seule la correspondance issue de l’appariement réel porte la mention « Paire retenue ». La comparaison libre ne refait pas l’attribution des gestes, ne lève aucune exclusion et n’intervient pas dans la qualification des réglages.

### Repères temporels de la consigne (1.1-Y)

La consigne principale est orientée dans le sens du mouvement pour le calcul, puis affichée avec son signe d’origine. À partir du maximum de cette courbe sur la grille de 1 ms, chaque seuil vaut une fraction du pic de consigne détecté sur le journal. Le calcul interpole linéairement entre le dernier échantillon au-dessus du seuil et le premier à son niveau ou en dessous. Il exige un seul franchissement descendant et une fin de fenêtre au niveau du seuil ou en dessous. Il n’extrapole pas au-delà du neutre.

Le mi-pic est disponible indépendamment des deux autres seuils. La durée de descente exige trois franchissements ordonnés à 80, 50 et 20 %. Les mesures au dixième de milliseconde sont des estimations interpolées. Pour deux gestes de même sens, un écart inférieur à un pas de grille est signalé sans désigner un vol plus précoce. Aucun seuil d’appariement ni critère d’activation de l’Advisor ne dépend de ces mesures.

### Hypothèses numériques à faible confiance (1.1.0.dev26)

L’Advisor conserve la synthèse des essais qualifiés et ajoute après cette synthèse une clé facultative `hypothesis` aux lignes de `plan.gains.rows` et de `plan.filters.stages`. Elle décrit le paramètre, les axes, la valeur actuelle, la valeur suggérée, le delta, l’unité, le motif et les observations utilisées. La confiance `low` est qualitative. Ce chemin n’alimente ni `proposal` ni les registres de calibration ni la validation automatique. Les alertes restent visibles, même lorsque la piste est chiffrée.

Les pas sont des choix exploratoires propres à PID Tune. Le [guide Betaflight sur les PID](https://betaflight.com/docs/wiki/guides/current/PID-Tuning-Guide) explique les compromis entre correction, maintien, amortissement et bruit. Il ne valide pas les pas proposés ici.

- P diminue si les arrêts présentent une alerte de rebond avec mesure disponible. I diminue si les reprises des gaz et les mesures de variation et de retour du terme I justifient d’examiner une accumulation. D diminue si un pic mécanique et une puissance D positive sont observés et que le contrôle des rebonds est explicitement favorable. Une puissance non nulle ne prouve pas un excès de bruit.
- Pour chaque gain actif à partir de 20, le pas vaut 3 % arrondi à l’entier, au minimum un cran. Ce plancher de gain limite la taille relative d’un cran à 5 %. Les hausses et le D Max ne sont pas extrapolés.
- Pour un passe-bas PT statique, le pas vaut 5 % arrondi en Hz, limité à la borne basse du simulateur. La réponse discrète de l’étage isolé donne la variation d’atténuation au pic de plus fort relief dans la bande. La variation de retard à 0 Hz reste limitée à 0,1 ms. Un filtre D nécessite aussi une mesure de puissance D sur l’axe du pic. Un pic au gyro brut peut déjà être atténué en aval.
- Une horloge invalide, l’absence d’Acro libre, un firmware non pris en charge ou un conflit de synthèse empêchent ces propositions. Une piste n’est pas une preuve de cause. Examiner la mécanique et les limites moteur avant de modifier un paramètre.

### Intervalles de confiance multivols (1.1-Z)

Le module `advisor/uncertainty.py` calcule un intervalle percentile bilatéral approximatif à 95 % sur la médiane. Les deux parcours ont des unités d’analyse différentes.

| Parcours | Unité tirée avec remise | Statistique |
|---|---|---|
| Fourchettes | Un fichier à configuration inchangée, hors vol actif et fichiers à sessions multiples dans la sélection | Médiane des rebonds médians par fichier sur les gestes communs, en % de la consigne |
| Répétitions | Une paire A/A entière | Médiane des valeurs absolues des écarts |
| Calibration ou validation | Une paire A/B entière pour la seule valeur B choisie, dans une seule phase | Médiane des écarts signés B − A |

Pour chaque paire, les mesures sont celles du dossier de calibration. Le rebond est exprimé en °/s, l’erreur RMS en °/s, la puissance D en unités D au carré et la marge moteur en points. Les écarts de marge portent sur les minima des gestes de chaque vol. Les autres écarts portent sur les médianes par vol. Les exclusions et les révisions de profil sont appliquées à la lecture du dossier. Les paires contenant la référence ou un fichier utilisé plusieurs fois sont écartées du calcul d’incertitude, y compris si le partage concerne deux phases ou deux valeurs B.

Chaque unité a le même poids. Pour un groupe de taille n, chaque réplication tire n unités avec remise et conserve les axes et mesures associés. Les 10 000 réplications utilisent le générateur local NumPy initialisé à 11027 après tri par empreinte. Les quantiles empiriques à 2,5 % et 97,5 % utilisent la méthode `inverted_cdf`. Les tirages sont traités par blocs. Le calcul ne réécrit ni le dossier ni le registre de qualification.

La limite de huit unités est une convention d’affichage exploratoire. Elle ne garantit pas la couverture nominale. Si les quantiles coïncident, la dispersion est mal résolue et les bornes restent absentes. Le modèle suppose des unités indépendantes et comparables. Deux fichiers distincts peuvent provenir du même vol découpé ou de conditions corrélées. En mode Fourchettes, l’intervalle est conditionnel aux gestes appariés avec la référence active et ne tient pas compte de l’incertitude de leur sélection. Les intervalles sont individuels, sans correction pour comparaisons multiples. Ils ne mesurent ni un effet causal ni une probabilité de réussite. Les seuils d’effet utile relèvent du lot 1.1-AA.

#### Contrôles de la version de développement

- Les deux journaux AOS Mini du 7 et du 18 septembre 2025 fournissent quatre arrêts communs. Cette comparaison ne suffit pas pour produire un intervalle multivol. Les neuf fichiers du corpus de référence ne forment pas huit paires indépendantes.
- Sur des données normales centrées simulées, la médiane théorique zéro se trouve dans 468, 473, 477, 475 et 474 intervalles sur 500 pour respectivement 8, 12, 16, 24 et 32 observations. Ce contrôle numérique ne mesure pas la couverture en vol. Pour le reproduire, utiliser la commande suivante depuis le dépôt.

```sh
.venv/bin/python - <<'PY'
import numpy as np
from pid_tune.advisor.uncertainty import medians

rng = np.random.default_rng(1284)
for n in (8, 12, 16, 24, 32):
    samples = [tuple(row) for row in rng.normal(size=(n, 500))]
    estimates = medians(samples, 500)
    print(n, sum(e.bounds[0] <= 0 <= e.bounds[1] for e in estimates))
PY
```

### Gain utile (1.1-AA)

Le bilan distingue la variabilité à réglage constant, l’intérêt pratique choisi par le pilote et la reproductibilité en validation. Il conserve le verdict descriptif historique, les alertes, le plan de vol et les registres de qualification existants.

#### Protocole local

- La table SQLite `personal_effects` réutilise la portée du dossier de calibration, avec le profil, sa révision, le vol de référence, sa configuration et le paramètre étudié. Les quatre amplitudes sont enregistrées par nom de mesure. Zéro signifie qu’aucun minimum personnel n’a été choisi.
- Les seuils sont communs à toutes les valeurs B du dossier. Les filtres partagent leurs seuils entre les axes. Une première validation enregistrée verrouille les seuils, même si cette paire est ensuite écartée. Les anciens dossiers sans seuil restent lisibles. Un verrou ou un changement concurrent empêche d’écraser le protocole.
- Les valeurs des colonnes A/B sont les médianes signées B − A. Pour la décision, une baisse est favorable pour le rebond, l’erreur RMS et la puissance D. Une hausse est favorable pour la marge moteur.
- Les intervalles proviennent du lot Z. Il faut trois intervalles disponibles sur la mesure étudiée, donc au moins huit paires distinctes par phase, soit au minimum 48 fichiers plus la référence pour une seule valeur B. Des bornes confondues ou un effectif A/B incompatible avec les observations empêchent le calcul.

#### Lecture statistique

Le repère R est la borne supérieure de l’intervalle bootstrap à 95 % sur la médiane des écarts absolus A/A. Il estime une variation typique avec son incertitude. Il ne couvre pas nécessairement 95 % des écarts individuels. Le seuil T est le maximum entre R et le minimum personnel.

Dans la validation seule, k compte les paires dont le gain orienté dépasse strictement T. Les égalités restent dans le dénominateur n. Sous l’hypothèse que la probabilité d’un tel dépassement est au plus 1/2 pour chaque paire indépendante, on utilise la queue supérieure exacte de la loi binomiale de paramètres n et 1/2. Pour k ≤ n/2, la valeur ajustée est plafonnée à 1. La correction de Bonferroni multiplie la probabilité par quatre mesures, le nombre d’axes et le nombre de valeurs B distinctes du dossier, y compris les valeurs écartées. Le résultat est limité à 1.

Pour huit validations, un axe et une valeur B, huit succès donnent une valeur p ajustée de 4/256, soit 0,015625. Sept succès donnent 36/256, soit 0,140625. Même une médiane favorable ne suffit donc pas pour conclure.

| Lecture | Condition après orientation en gain |
|---|---|
| Dégradation | Un intervalle A/B entier est sous −R. C’est une alerte descriptive indépendante du minimum choisi. |
| Gain utile | Minimum personnel défini, les deux intervalles A/B sont strictement au-dessus de T et p ajustée ≤ 0,05. |
| Au-delà de la variation A/A | Même condition statistique, sans minimum personnel. |
| Dans la variation A/A | Les deux intervalles sont contenus dans [−R, R]. |
| Gain inférieur au minimum | Les deux intervalles dépassent R mais restent au plus au minimum personnel. |
| Incertain | Les mesures sont disponibles mais les critères précédents ne sont pas satisfaits. |
| Données insuffisantes | Il manque une estimation exploitable ou les effectifs A/B ne concordent pas. |

La valeur p concerne uniquement la direction favorable. Elle est conditionnelle au repère A/A et aux choix d’analyse. Des fichiers différents ne garantissent pas des conditions indépendantes. Les consultations répétées du bilan, l’ajout de paires après lecture des résultats et les comparaisons entre dossiers ne sont pas corrigés. Pour un essai prospectif, fixer la collecte A/A, les valeurs B et les effectifs avant la validation. Le calcul ne démontre ni causalité, ni équivalence, ni sécurité d’un réglage. Le corpus actuel ne permet pas de qualifier un cas réel positif. Les tests synthétiques vérifient les directions, les frontières strictes, la correction multiple, le verrouillage et la coexistence d’une amélioration et d’une dégradation.

### Classement par objectif (1.1-AB)

Les pondérations sont des préférences initiales de comparaison. Elles ne sont ni ajustées sur le corpus ni validées par des essais pilotes.

| Objectif | Rebond ↓ | Stabilisation ↓ | Erreur de suivi ↓ | Bruit D ↓ | Marge moteur ↑ |
|---|---:|---:|---:|---:|---:|
| Polyvalent | 20 | 20 | 20 | 20 | 20 |
| Freestyle | 40 | 25 | 15 | 10 | 10 |
| Racing | 10 | 30 | 40 | 5 | 15 |
| Cinématique | 20 | 10 | 20 | 40 | 10 |
| Longue distance | 5 | 5 | 10 | 40 | 40 |

#### Tendances multivols

Les mesures proviennent des mêmes arrêts appariés avec le vol actif sur un axe. Chaque fichier fournit les médianes de rebond en pourcentage de la consigne, de stabilisation en ms, d’erreur RMS en °/s et de bruit D en unités brutes RMS. La marge moteur est le minimum observé sur les fenêtres des arrêts communs. Un arrêt sans temps de stabilisation complet empêche le classement du fichier. Les mesures manquantes ne sont pas remplacées par zéro.

Le classement exige des fichiers distincts, un profil confirmé et des caractéristiques matérielles, pôles, firmware, carte et cadence nominale compatibles avec le vol actif. Les sessions issues d’un même fichier représenté plusieurs fois sont écartées. Si le vol actif est inutilisable, aucune autre configuration ne reçoit de score. L’ensemble commun est celui du tableau de tendances. Un vol sans correspondance peut donc empêcher la comparaison du groupe entier.

Pour une mesure à minimiser, la contribution du fichier de valeur x face au vol actif de valeur a est `poids × (a − x) / (a + x)`. La marge moteur inverse le signe. Deux valeurs nulles contribuent pour zéro. Cette normalisation est bornée mais sensible aux variations de très petites valeurs. La somme varie de −100 à +100 points. Elle dépend du vol actif, du groupe, de l’axe et de l’objectif. Elle ne s’interprète pas comme un pourcentage d’amélioration.

Les fichiers sont regroupés par empreinte des réglages enregistrés. La ligne affiche les médianes des mesures et la médiane des scores individuels. Une configuration répétée incluant le vol actif peut donc avoir un score non nul. Les scores arrondis au centième partagent le même rang en cas d’égalité. À partir de huit fichiers par configuration, le bootstrap du lot Z estime un intervalle conditionnel à 95 % sur la médiane des scores, sauf bornes confondues. La référence et les gestes sont fixes. Les intervalles ne testent pas une différence entre rangs. Moins de cinq arrêts, l’absence d’intervalle ou une marge moteur nulle dans la configuration ou la référence entraînent une confiance faible. Les lignes restent exploratoires même lorsque les intervalles sont disponibles.

#### Calibration personnelle

Le lot AA examine les essais indépendants de chaque valeur B. Pour chaque mesure, la décision la moins favorable des axes est retenue. Une dégradation, y compris une alerte individuelle du bilan descriptif, un résultat incomplet ou incertain suffit à empêcher le classement. Seules les mesures ayant atteint le statut **Gain utile** sur tous les axes requis rapportent leur poids. Les autres ne rapportent rien. Sans aucun gain utile, la valeur reste sans rang.

La calibration possède quatre mesures. Le profil polyvalent attribue 25 points à chacune. Les autres profils additionnent les poids de stabilisation et de suivi pour l’erreur RMS, puisque les dossiers ne conservent pas le temps de stabilisation. La puissance D reprend le poids du bruit D. Le rebond est mesuré en °/s. Le score sur 100 indique la part des priorités couvertes, sans estimer la taille de l’effet. La sélection du profil ne modifie ni les seuils personnels ni le registre de qualification.

#### Vérifications sur le corpus

Quatre paires de journaux AOS Mini et FlipMini ont été examinées sur les trois axes et les cinq objectifs. Les résultats dépendent du choix de la référence et des arrêts communs.

- Sur le roulis, les fichiers AOS Mini `20250907_aosmini_00.bbl` et `20250918_aosmini_00.bbl` présentent quatre arrêts communs et des réglages identiques. Ils produisent une seule ligne sans rang.
- En prenant le premier de ces fichiers comme référence et `20250918_aosmini_01.bbl` comme seconde configuration, sur quatre arrêts en tangage, le bruit D passe de 5,775 à 0,791 et la stabilisation de 17,475 à 53,677 ms. La seconde configuration obtient −19,63 en Freestyle et +16,73 en Cinématique. Chaque vol atteint une marge minimale nulle. L’ordre est indicatif et plusieurs gains ont changé ensemble.
- Les deux FlipMini partagent deux arrêts sur le roulis et le tangage et trois sur le lacet. Les trois comparaisons restent à faible confiance. Les paires AOS Mini sans arrêt commun en lacet restent sans rang.

Les cas de gains utiles concurrents et de dégradation sur un seul axe ont été vérifiés avec des données synthétiques. Le corpus ne contient pas les répétitions indépendantes nécessaires à une validation positive du classement de calibration. Les tests se rejouent avec `PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_before_after.py tests/test_multivol_ranges.py tests/test_desktop.py tests/test_desktop_locales.py`.

### Suggestions PID, D Max et Feedforward (1.1-AC)

Le champ JSON `hypothesis` de chaque gain contient la valeur enregistrée, le pas signé, la cible, les bornes entières `lower` et `upper`, le motif et les mesures. La plage va du premier cran dans la direction suggérée jusqu’à la cible. Le pas vaut environ 3 % du gain arrondi au cran le plus proche, avec un minimum d’un cran pour un gain initial d’au moins 20. Les règles P, I et D restent inchangées. Ces seuils sont des choix exploratoires du projet. Aucune hypothèse ne renseigne `proposal` ni les propositions validées de la synthèse. Un conflit de synthèse annule les pistes, y compris au recalcul.

**D Max.** Pour Betaflight 2025.12, D est la base et D Max le plafond du D dynamique, selon le [guide Dynamic D](https://betaflight.com/docs/wiki/guides/current/Dynamic-D). L’Advisor demande un pic mécanique sur l’axe, une puissance D positive dans la bande étudiée, au moins trois arrêts avec mesure complète des pics de D et un contrôle de rebond sans alerte. Il limite la baisse à D + 1 au minimum. Un plafond nul, supérieur à 250 ou déjà trop proche de D ne produit aucune cible. Les pics du terme D ne prouvent pas que le plafond a été atteint. Vérifier la mécanique avant tout essai. Les baisses de D et D Max constituent deux essais distincts.

**Feedforward.** Le [guide PID de Betaflight](https://betaflight.com/docs/wiki/guides/current/PID-Tuning-Guide) décrit l’action anticipatrice de F. L’erreur pendant la montée de la consigne peut refléter le délai normal de réponse. La mesure supplémentaire porte donc sur la consigne maintenue.

1. Détecter un passage de 20 °/s ou moins à au moins 100 °/s en 60 ms maximum, en valeur absolue. Exiger une erreur initiale au plus égale à 5 °/s, un pic F dans le sens demandé, les deux autres commandes limitées à 20 °/s, une marge moteur positive et un segment continu sans intervalle supérieur à 2,5 ms.
2. Entre 10 et 30 ms après le franchissement, retenir au moins quatre échantillons de même sens à 90 °/s ou plus, avec une étendue inférieure ou égale à 10 % de la moyenne. Orienter la moyenne temporelle de consigne moins gyro par le signe de la manœuvre. Un retard donne une erreur positive dans les deux sens.
3. Exiger une couverture d’au moins la moitié des attaques et une médiane hors de ±5 °/s. Au moins 75 % des manœuvres retenues doivent franchir le même seuil, dont au moins deux dans chaque sens. Le rapport conserve les effectifs par sens, la marge minimale et un lien vers le passage le plus proche de la médiane.
4. Un dépassement répété oriente vers une baisse. Une hausse pour retard exige aussi des contrôles moteurs et rebond sans alerte, les mesures de garde complètes, aucun blocage et au moins 10 % de marge sur les attaques retenues et les arrêts complets. La cible de hausse est limitée à 200 par le projet. Un retard peut aussi venir des filtres, du lissage RC ou de la dynamique du drone.

**Vérification.** Sur les sept journaux de `data/blackbox/chirp` (3 840 107 trames importées), l’analyse des passages Acro libres hors CHIRP produit 5 pistes P, 13 I et 8 D. Les six journaux datés ont F et D Max à zéro. Dans `8.bbl`, les passages retenus ne contiennent aucune attaque détectée ni les arrêts nécessaires pour D Max. Aucune piste supplémentaire n’a donc pu être évaluée en vol. Les tests de `tests/test_gains.py` vérifient les deux directions, les bornes, le lien vers la mesure et les refus sur signaux contrôlés. Il reste à comparer des vols avec F et D Max actifs, en changeant un seul gain à la fois, pour mesurer l’effet obtenu.

### Fourchettes de filtrage (1.1-AD)

Le lot étend les pistes à faible confiance des passe-bas PT1, PT2 et PT3. Le calcul porte sur un seul étage et une seule coupure à la fois. Il ne valide ni une configuration entière ni l’effet de plusieurs changements cumulés. Les seuils ci-dessous sont des conventions exploratoires du projet. Les registres de calibration, les propositions qualifiées et les règles RPM et notch restent inchangés.

**Sélection des pics.** L’Advisor regroupe les pics mécaniques représentatifs des axes disponibles, de proéminence positive et sous la fréquence de Nyquist de l’étage. Pour un filtre D, il demande aussi une puissance D mesurée et positive sur l’axe concerné. Le pic le plus saillant illustre le calcul. Les autres pics retenus contraignent également la plage. L’absence de pic exploitable sur un axe ne garantit pas que le changement sera bénéfique sur cet axe.

**Calcul.** Soit C la coupure enregistrée. La borne basse L est la plus grande des limites suivantes.

- C diminuée de 5 % arrondis au hertz.
- La coupure minimale respectant le budget de 0,1 ms de retard supplémentaire à 0 Hz dans le modèle discret de l’étage.
- Pour un plafond dynamique, la borne basse configurée augmentée de 1 Hz.

Pour chaque fréquence de pic f, l’atténuation supplémentaire à la coupure c est calculée par `20 log10(|H(C,f) / H(c,f)|)`. La borne haute est le dernier cran entier inférieur à C qui conserve, sur chaque pic, au moins la moitié du supplément calculé en L et au moins 0,01 dB. Si aucun cran ne convient, aucune plage n’est affichée. La cible historique reste L. Ces valeurs ne mesurent ni la baisse réelle de bruit en sortie ni un intervalle de confiance.

**Plafond dynamique.** Seul le maximum de LPF 1 est envisagé, avec deux bornes positives, ordonnées et sous Nyquist. Le pic doit couvrir au moins deux classes et sa fenêtre représentative entière doit présenter au moins 70 % de gaz mesurés. Ce seuil ne démontre pas que la coupure a atteint son plafond. Le budget de délai concerne exclusivement la comparaison à coupure fixe. Le rejeu statique et la calibration personnelle de la coupure statique ne sont pas proposés pour ce plafond.

**Traçabilité.** Les champs JSON `lower` et `upper` délimitent la plage de `hypothesis`. Dans `evidence.peaks`, chaque pic conserve son axe, sa fréquence, le lien vers la mesure, le minimum de gaz disponible et les deux atténuations simulées. Les délais aux deux bornes figurent dans `delay_ms` et `upper_delay_ms`. En mode expert, un objectif personnalisé ou un budget de délai trop faible masque la piste par défaut.

**Corpus et tests.** Les sept journaux de `data/blackbox/chirp` ont donné sept plages Gyro LPF 2 et sept plages D LPF 2. Sur les six journaux datés, Gyro LPF 2 passe de 800 Hz à une plage de 760 à 779 Hz. Sur `8.bbl`, les plages sont de 570 à 584 Hz pour Gyro LPF 2 et de 171 à 175 Hz pour D LPF 2. Le D LPF 1 dynamique de ce dernier journal reste sans cible. Les minima de gaz des fenêtres représentatives vont de 20,9 à 34,4 %. Les cas positifs dynamiques sont donc uniquement synthétiques. Les tests de `tests/test_filter_advisor.py` comparent les bornes calculées à toutes les coupures entières candidates dans le simulateur. Des vols avant/après restent nécessaires pour quantifier un bénéfice réel.

### TPA à hauts gaz (1.1-AE)

Le [guide CLI de Betaflight](https://betaflight.com/docs/wiki/guides/current/Cli) décrit le taux d’atténuation à plein gaz et les termes concernés par le mode TPA. L’Advisor limite cette piste au modèle classique des révisions 2025.12 reconnues, en mode PD ou D. Tous les seuils de détection et d’essai ci-dessous sont des conventions exploratoires du projet.

**Appariement.** Le tableau RMS historique est conservé. Pour le diagnostic complémentaire, le logiciel cherche des fenêtres Acro libres hors CHIRP de 128 ms, à une cadence mesurée entre 640 et 32 000 Hz. Il conserve au plus une fenêtre stable par passage continu dans chaque plage de gaz, avant d’examiner les réponses.

- La référence commence à 15 % ou deux points au-dessus du seuil Low TPA, selon la valeur la plus élevée. Elle s’arrête deux points sous le seuil TPA. La plage haute commence quinze points au-dessus du seuil TPA.
- Les intervalles entre échantillons doivent rester à ±25 % de la période mesurée. La marge moteur doit rester à au moins 5 %, et l’étendue des gaz à dix points au plus.
- Sur chaque axe, la consigne absolue ne dépasse pas 100 °/s et son étendue ne dépasse pas 30 °/s. Pour chaque fenêtre haute, on choisit la référence disponible qui minimise le plus grand écart entre les trois consignes moyennes, dans la limite de 20 °/s par axe. Chaque référence ne sert qu’une fois.

**Détection.** Sur chaque axe, le calcul retire la moyenne du gyro et du terme D, applique une fenêtre de Hann et intègre leur puissance spectrale de 80 à 250 Hz. Pour les deux signaux, il faut au moins quatre fois la puissance de référence, soit deux fois le niveau RMS. Le maximum spectral doit représenter au moins 25 % de la puissance de bande, et les deux maxima doivent coïncider à un bin près. Les niveaux RMS minimaux sont de 1 °/s pour le gyro et de 1 unité brute pour D. La comparaison porte sur la présence d’un pic commun dans chaque passage haut. Sa fréquence peut évoluer entre passages.

**Décision.** Il faut au moins trois paires concordantes, au moins 75 % de concordance sur le même axe de roulis ou de tangage et des mesures complètes pour toutes les paires de cet axe. Une observation isolée en lacet ne suffit pas. Le taux initial doit être compris entre 1 et 80 %. Le premier essai augmente le taux d’un point. La borne supérieure ajoute au plus deux points, sans réduire de plus de 5 % le gain restant à plein gaz dans le modèle classique. Le seuil, le mode et le Low TPA restent inchangés. Une hausse du TPA peut dégrader le suivi. L’origine des oscillations peut être mécanique. Le throttle boost peut aussi introduire un écart entre les gaz journalisés et l’entrée du modèle.

**Traçabilité.** Chaque ligne TPA conserve dans `contrast` les effectifs et, si une hausse est observée, une paire représentative proche de la médiane des gaz hauts, ses deux références et ses niveaux RMS. La seule cible commune figure dans `plan.advanced.hypothesis`, avec le facteur nominal avant et après le premier essai. Elle reste hors synthèse validée. Un conflit de synthèse empêche la suggestion.

**Vérification.** Les sept journaux de `data/blackbox/chirp` ont donné 87 paires distinctes, comptées une seule fois pour les trois axes. Sur `20250907_apex5_00.bbl`, trois paires sur 24 en roulis et une sur 24 en tangage présentent la hausse recherchée. Sur `20250918_aosmini_00.bbl`, une paire sur huit en roulis la présente. Les autres journaux ne montrent aucune paire concordante, dont `8.bbl` sans paire exploitable. Aucun vol ne déclenche de conseil chiffré. Les cas positifs, les rejets et la navigation vers les mesures sont testés sur signaux contrôlés dans `tests/test_advanced_advisor.py`. Un essai avant/après sur des vols indépendants reste nécessaire pour évaluer l’effet réel d’un changement.

## Betaflight 4.x · 1.1-AF

Les profils se limitent aux révisions 4.3.1 (8d4f005) et 4.5.1 (77d01ba3b). La famille indiquée dans le rapport sert à regrouper les vols. Elle ne suffit pas à autoriser une autre révision.

**Unités.** Le [journal 4.3.1](https://github.com/betaflight/betaflight/blob/4.3.1/src/main/blackbox/blackbox.c#L1066-L1084) enregistre les vitesses entières en °/s. Pour le [journal 4.5.1](https://github.com/betaflight/betaflight/blob/4.5.1/src/main/blackbox/blackbox.c#L1138-L1170), le mode haute résolution impose de diviser par dix les vitesses et consignes angulaires. En l’absence du marqueur de résolution en 4.5.1, ces valeurs restent brutes. Les gaz sont convertis en pourcentage indépendamment de ce marqueur. La conversion des eRPM en fréquence mécanique requiert le nombre de pôles.

**Réglages.** Le calcul de D en [4.3.1](https://github.com/betaflight/betaflight/blob/4.3.1/src/main/flight/pid_init.c#L399-L408) et [4.5.1](https://github.com/betaflight/betaflight/blob/4.5.1/src/main/flight/pid_init.c#L397-L405) utilise D Min lorsque `0 < d_min < PID.D`. Dans ce cas, le rapport présente D Min comme base et D comme plafond. Sur `btfl_001`, le triplet de roulis brut reste `45,80,40`, la base vaut 30 et le plafond 40. En tangage, ces deux valeurs sont 34 et 46. Ce sont les réglages lus dans le journal.

**Modes.** La lecture des drapeaux suit les définitions [4.3.1](https://github.com/betaflight/betaflight/blob/4.3.1/src/main/fc/rc_modes.h) et [4.5.1](https://github.com/betaflight/betaflight/blob/4.5.1/src/main/fc/rc_modes.h). Le bit 6 indique le failsafe. L’intervalle précédant le premier état d’armement fiable reste exclu et entraîne l’avertissement `incomplete_arming` sur les 20 sessions. Le suivi ANGLE mesure la différence entre les signaux enregistrés de consigne et de gyroscope. Il ne mesure pas l’erreur d’inclinaison en degrés.

### Résultats sur les 19 fichiers ajoutés en AE

Les 474 061 trames décodées ont une cadence nominale de 1 kHz. Sept sessions sont exclusivement Acro, douze exclusivement ANGLE et une contient les deux modes. Sur cette dernière, 38 343 trames sont retenues en Acro. Les colonnes donnent les erreurs RMS de roulis, tangage et lacet en °/s, dans cet ordre. Un tiret indique un mode absent des mesures. Les six pistes numériques sont de faible confiance et aucune proposition n’est validée. Les deux pistes du vol mixte sont des alternatives.

| Journal | Acro | ANGLE | Hypothèse de l’Advisor |
|---|---:|---:|---|
| `4s` | — | 15,63 / 13,56 / 2,70 | — |
| `btfl_001` | 22,93 / 15,64 / 5,49 | 109,34 / 77,37 / 6,12 | Maximum LPF1 dynamique D ou LPF2 D à 128 Hz |
| `ff_05` | 13,29 / 11,81 / 1,69 | — | — |
| `ff_0` | 17,56 / 17,93 / 1,61 | — | LPF2 D à 171 Hz |
| `ff_10` | 5,99 / 7,74 / 1,67 | — | LPF2 D à 171 Hz |
| `i_06` | 8,17 / 8,65 / 1,45 | — | LPF2 D à 171 Hz |
| `i_09 #1` | 25,55 / 19,08 / 2,55 | — | — |
| `i_09 #2` | 7,31 / 6,91 / 1,37 | — | — |
| `i_12` | 6,11 / 6,24 / 1,45 | — | P tangage à 76 |
| `m_12` | — | 36,71 / 47,71 / 2,16 | — |
| `m_14` | — | 35,58 / 49,34 / 2,00 | — |
| `m_16` | — | 34,45 / 38,96 / 1,79 | — |
| `m_18` | — | 27,01 / 29,12 / 1,79 | — |
| `m_1` | — | 36,12 / 39,97 / 2,33 | — |
| `pd_06` | — | 26,95 / 27,27 / 2,82 | — |
| `pd_08` | — | 36,62 / 29,22 / 2,46 | — |
| `pd_10` | — | 43,31 / 40,67 / 2,77 | — |
| `pd_12` | — | 44,24 / 47,63 / 2,68 | — |
| `pd_14` | — | 56,62 / 43,26 / 2,75 | — |
| `pd_16` | — | 51,57 / 42,41 / 2,15 | — |

En roulis, l’erreur diminue sur la série FF. Les deux sessions de `i_09` montrent aussi un écart important à réglages identiques. Avant d’attribuer une différence au gain, il faut comparer les manœuvres, l’amplitude des commandes et les événements extrêmes. Le [CSV historique AE](audit-bbl-ae/mesures.csv) conserve sa propre sélection de trames.

Pour vérifier les profils, les conversions et le parcours Qt, exécuter `QT_QPA_PLATFORM=offscreen PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_betaflight4.py tests/test_desktop.py -k betaflight4`.

## Suivi par mode et sensibilité aux pics

Le lot 1.1-AG (1.1.0.dev34) calcule un bilan indépendant pour chaque session, mode et axe sur les profils 4.x qualifiés et 2025.12.x. Le JSON d’import contient `tracking_sensitivity`, puis le mode (`acro` ou `angle`) et l’axe. Les plages Acro et ANGLE suivent la segmentation du journal. Les états incertains, pertes radio, phases de failsafe et demandes de CHIRP restent hors de ces groupes. Une horloge invalide ou une échelle angulaire inconnue empêche le calcul.

- `full` mesure la RMS de la différence instantanée entre consigne et gyroscope, en °/s, sur leurs échantillons valides communs. Le pourcentage divise cette RMS par celle de la consigne sur le même support. Il est indisponible lorsque la consigne est nulle et peut devenir élevé si elle est faible.
- `peak` localise le premier maximum absolu de cette différence. Le temps affiché est relatif au début de la session. La fenêtre couvre au plus 150 ms de chaque côté, bornes temporelles incluses, dans le seul segment continu du pic. Les indices de trames suivent la convention [first, stop[. Le compteur moteur compte une seule fois chaque trame où au moins une sortie observée atteint le plafond déclaré. Sans limite ou mesure exploitable, il reste indisponible.
- `outside_peak` recalcule les deux RMS sur les trames restantes. Si aucune ne reste, le tableau affiche un tiret. Le calcul ne change ni les plages du journal ni les entrées de l’Advisor. Chaque axe possède son propre pic. Les trois lignes peuvent donc écarter des instants différents.

### Contrôle sur les vols du dépôt

Le passage sur les fichiers BBL a donné 28 groupes sur 27 sessions compatibles, dont les sept sessions 2025.12.x du dossier `chirp` pour leurs passages Acro. Le tableau montre le roulis. Le comptage moteur porte uniquement sur la fenêtre du pic.

| Journal | Session | Mode | RMS complète → hors pic (°/s) | Erreur relative (%) | Trames retenues | Pic (s) | Trames au plafond |
|---|---:|---|---:|---:|---:|---:|---:|
| i_09 | 1 | Acro | 25,55 → 7,46 | 33,51 → 9,69 | 11 556 → 11 314 | 11,467 | 36 / 242 |
| i_09 | 2 | Acro | 7,31 → 7,22 | 9,12 → 9,13 | 22 561 → 22 262 | 7,990 | 0 / 299 |
| btfl_001 | 1 | Acro | 22,93 → 20,36 | 101,65 → 108,63 | 38 343 → 38 046 | 35,211 | 0 / 297 |
| btfl_001 | 1 | ANGLE | 109,34 → 102,25 | 103,73 → 101,47 | 17 475 → 17 178 | 49,676 | 233 / 297 |

L’audit AE imposait en plus au moins 15 % de gaz. Cela explique que la première session de `i_09` donnait initialement 29,9 % dans l’audit. AG conserve les bas gaz pour montrer le suivi complet. La proximité des deux sessions hors pic invite à examiner la fin de la première avant de conclure sur I. Le contact avec le plafond moteur ne prouve pas la cause du pic. Sur `btfl_001` en Acro, le pourcentage augmente hors pic malgré une RMS plus faible, car la consigne RMS diminue aussi.

Pour reproduire les contrôles de calcul et de navigation, exécuter `QT_QPA_PLATFORM=offscreen PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_tracking_peaks.py tests/test_desktop.py -k tracking_peaks`.

## Comparateur de balayages de réglage

Le lot 1.1-AH (1.1.0.dev35) ajoute un comparateur descriptif dans **Avant / Après**. Aucune valeur n’est transmise à l’Advisor. La liste est ordonnée par position du curseur dans les séries détectées. Une erreur de suivi plus faible ne suffit pas à désigner un meilleur réglage.

### Sélection des sessions

L’identité d’une session repose sur l’empreinte du fichier et la position de son en-tête. Le comparateur garde séparées les deux sessions de `i_09` et les parties Acro et ANGLE de `btfl_001`. Il utilise les plages qualifiées disponibles dans le rapport d’import, les unités vérifiées et une cadence valide. Les commandes de CHIRP restent exclues.

Pour proposer une série FF, I, D ou Master, le logiciel recherche un curseur natif variable sur les profils qui le documentent, puis vérifie les changements de coefficients effectifs sur les trois axes. Il exige des réglages de contexte identiques parmi les champs décrits, hors mode de débogage et mesures de session. Un curseur répété doit donner les mêmes coefficients. Master fait varier plusieurs termes à la fois. La sélection manuelle permet d’examiner aussi les sessions sans curseur reconnu, y compris les passages Acro 2025.12.x. L’onglet Réglages expose les différences observables.

Les profils confirmés différents, les cartes ou révisions différentes et le mélange des modes bloquent le calcul commun. Le logiciel ne déduit pas l’identité physique du drone de sa carte. Une tension médiane brute supérieure à 1,15 fois la plus faible sépare les séries automatiques et bloque le score en sélection manuelle. Cette limite est une hypothèse de comparaison, sans validation expérimentale ni déduction du nombre de cellules. Si la tension manque, un avertissement reste visible. Sur `4s` et `pd_06`, les médianes brutes sont de 1 414 et 2 473 malgré des gains identiques.

### Mesures et effectifs

1. Découper chaque plage continue à partir de 15 % de gaz en fenêtres disjointes de 250 ms, sans franchir une interruption ou une transition de mode. Rejeter les fenêtres incomplètes, les données angulaires manquantes et les consignes RMS inférieures à 50 °/s.
2. Sur l’axe choisi, former des classes de 50 °/s de consigne RMS, de 10 °/s de variation RMS à 10 ms et de 10 points de gaz moyens. La borne inférieure est incluse. Le calcul du décalage en trames suit la cadence mesurée.
3. Ne garder que les classes représentées dans chaque session sélectionnée. Afficher les effectifs par classe et le rapport entre fenêtres retenues et admissibles. Changer la sélection peut changer toutes les mesures.
4. Dans chaque fenêtre, calculer 100 × RMS(consigne − gyro) / RMS(consigne) et la RMS totale du terme D brut. Prendre la médiane de chaque grandeur par classe puis la moyenne non pondérée de ces médianes. Un terme D manquant reste indisponible. Une classe très peu représentée pèse autant que les autres, ce qui impose de consulter les effectifs.

### Vérification sur les fichiers du dépôt

Le tableau reprend les extrémités des séries en roulis. Les 18 lignes, y compris les positions intermédiaires, sont vérifiées par rapport au [CSV indépendant de l’audit AE](audit-bbl-ae/mesures.csv), avec les noms des journaux remplacés avant la détection.

| Curseur (%) | Mode | Sessions | Classes communes | Erreur relative (%) | D RMS brut |
|---|---|---:|---:|---:|---:|
| FF 0 → 100 | Acro | 3 | 7 | 18,94 → 6,19 | 33,44 → 34,69 |
| I 60 → 120 | Acro | 4 | 5 | 9,32 → 7,44 | 30,59 → 30,30 |
| D 60 → 160 | ANGLE | 6 | 7 | 23,25 → 37,86 | 21,60 → 54,83 |
| Master 100 → 180 | ANGLE | 5 | 7 | 30,50 → 25,93 | 40,27 → 72,36 |

Les fichiers `pd_*` ne changent que D en roulis et tangage. À l’inverse, la série Master modifie P, I et D. Les deux sessions à I 90 donnent 9,00 % et 9,20 % sur 19 et 51 fenêtres communes. Cette proximité concerne uniquement les manœuvres appariées. Le pic relevé dans le bilan AG reste visible. Les fenêtres d’un même vol ne constituent pas des répétitions indépendantes.

Pour reproduire les contrôles, exécuter `QT_QPA_PLATFORM=offscreen PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_sweeps.py tests/test_desktop.py -k sweep`.

## Retard, résidu et effort

Le lot 1.1-AI (1.1.0.dev36) ajoute l’onglet **Retard et effort** au comparateur. Les colonnes décrivent chaque session séparément, même lorsque la comparaison AH entre vols est bloquée. Les alertes de mode, de tension et de matériel restent applicables. L’onglet AH donne les résultats sur les classes communes, l’onglet AI décrit les intervalles admissibles de chaque session. Aucun score AI ne déclenche de conseil numérique.

### Lire les mesures

- **Erreur complète.** Le calcul retient les intervalles continus du mode choisi à au moins 15 % de gaz et les couples consigne et gyroscope valides. Une consigne nulle laisse l’erreur absolue disponible et son pourcentage indéfini. Le bilan AG inclut aussi les bas gaz.
- **Avant et après alignement.** Sur chaque intervalle, les instants de référence s’arrêtent 150 ms avant la fin, à la trame la plus proche. Cette marge permet d’essayer un même retard de 0 à 150 ms sur tous les intervalles sans franchir une coupure. Le logiciel minimise la somme des carrés de la différence entre la consigne à l’instant t et le gyroscope à t + retard. Il utilise une corrélation par blocs, puis recalcule directement le résidu au décalage retenu. L’erreur relative alignée a pour dénominateur la RMS de la consigne sur ces mêmes instants.
- **Baisse de l’énergie de l’erreur.** Pour une erreur initiale non nulle, la valeur vaut 100 × (1 − RMS résiduelle² / RMS avant alignement²). Elle mesure le gain obtenu en décalant le signal sur ce vol. Le retard apparent dépend aussi du pilotage et de la dynamique en boucle fermée. Il ne permet pas de déduire une latence matérielle ni d’attribuer un effet causal à un gain.
- **Limites du calcul.** Le retard reste indisponible si le support restant représente moins de 150 ms au total, si les signaux ne varient pas conjointement sur au moins un intervalle ou si le critère est plat. Le libellé « Faible sollicitation » signale une RMS de la consigne centrée par intervalle inférieure à 10 °/s. Ce seuil est indicatif. « Borne » indique que le minimum se trouve à la limite supérieure de recherche.
- **Effort et vibrations.** La RMS totale de D est en unités brutes. Les niveaux de D et du gyroscope entre 80 et 300 Hz sont la médiane et le 95e percentile des RMS par fenêtre. Fenêtres disjointes de 128 ms, moyenne retirée, pondération de Hann, puissance unilatérale intégrée par centre de raie. Les effectifs sont indiqués séparément. D absent ou bande dépassant Nyquist laisse la mesure indisponible. Une hausse de D ne démontre ni surchauffe ni nécessité de modifier un filtre.
- **Arrêts.** Le détecteur existant repère le retour au neutre après une rotation. Seuls les arrêts observés pendant 250 ms sans reprise de commande ni interruption entrent au dénominateur. Un rebond possible exige une vitesse inverse d’au moins 20 °/s pendant au moins 10 ms sans consigne opposée significative au pic. En ANGLE, cet indicateur décrit le retour de la consigne angulaire enregistrée. Un affichage « — / 0 » indique qu’aucun arrêt complet n’est exploitable.
- **Limites moteur.** Les deux pourcentages comptent les trames valides du mode et du régime de gaz où au moins une sortie atteint respectivement la borne basse ou haute déclarée. Une trame peut atteindre les deux bornes. Ces valeurs sont communes aux axes.

### Résultats de roulis sur les 21 groupes 4.x

Les trois erreurs sont en °/s. Les deux colonnes HF donnent les médianes de D brut et du gyroscope en °/s. La dernière colonne indique la part des trames au plafond moteur.

| Journal | Mode | Complète | Avant | Retard (ms) | Résiduelle | D HF | Gyro HF | Rebonds / arrêts | Plafond (%) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 4s | ANGLE | 17,69 | 17,75 | 19,37 | 8,54 | 1,70 | 0,92 | — / 0 | 0,0 |
| btfl_001 | ACRO | 23,46 | 23,51 | 61,49 | 14,38 | 0,47 | 0,32 | — / 0 | 6,5 |
| btfl_001 | ANGLE | 109,34 | 109,81 | 82,65 | 28,60 | 0,60 | 0,35 | 1 / 2 | 10,08 |
| ff_0 | ACRO | 18,32 | 18,38 | 16,00 | 4,17 | 3,76 | 0,85 | 0 / 2 | 0,0 |
| ff_05 | ACRO | 13,72 | 13,76 | 10,00 | 3,43 | 4,23 | 0,89 | 0 / 1 | 0,0 |
| ff_10 | ACRO | 6,05 | 6,06 | 4,00 | 3,33 | 4,45 | 0,87 | 0 / 3 | 0,0 |
| i_06 | ACRO | 8,53 | 8,56 | 7,00 | 3,75 | 4,13 | 0,87 | 0 / 2 | 0,0 |
| i_09 #1 | ACRO | 24,94 | 8,12 | 6,00 | 4,21 | 4,11 | 0,88 | — / 0 | 0,27 |
| i_09 #2 | ACRO | 7,51 | 7,54 | 6,00 | 4,27 | 3,71 | 0,82 | 0 / 2 | 0,0 |
| i_12 | ACRO | 6,71 | 6,73 | 5,00 | 4,49 | 3,97 | 0,85 | 0 / 2 | 0,0 |
| m_1 | ANGLE | 37,92 | 38,07 | 18,48 | 5,61 | 4,55 | 1,06 | 1 / 1 | 0,0 |
| m_12 | ANGLE | 38,27 | 38,45 | 17,01 | 5,26 | 5,36 | 1,05 | 0 / 1 | 0,0 |
| m_14 | ANGLE | 37,07 | 37,22 | 15,01 | 4,70 | 6,19 | 1,05 | — / 0 | 0,04 |
| m_16 | ANGLE | 35,87 | 35,99 | 15,01 | 4,09 | 6,41 | 1,07 | 0 / 3 | 0,0 |
| m_18 | ANGLE | 28,70 | 28,84 | 15,01 | 3,80 | 6,73 | 1,00 | 1 / 2 | 0,0 |
| pd_06 | ANGLE | 29,39 | 29,99 | 13,23 | 8,87 | 3,04 | 1,24 | — / 0 | 0,0 |
| pd_08 | ANGLE | 42,05 | 42,35 | 15,01 | 7,65 | 3,73 | 1,10 | — / 0 | 0,0 |
| pd_10 | ANGLE | 46,25 | 46,50 | 17,01 | 5,88 | 4,20 | 1,05 | — / 0 | 0,0 |
| pd_12 | ANGLE | 46,22 | 46,41 | 19,01 | 5,38 | 5,28 | 1,07 | 0 / 1 | 0,0 |
| pd_14 | ANGLE | 58,03 | 58,30 | 22,01 | 7,91 | 6,07 | 1,05 | 0 / 1 | 0,0 |
| pd_16 | ANGLE | 54,42 | 54,66 | 23,01 | 8,08 | 6,03 | 1,00 | 1 / 2 | 0,0 |

Sur `i_09` #1, le retrait de la fin de plage fait déjà passer l’erreur de 24,94 à 8,12 °/s. Seul le passage de 8,12 à 4,21 °/s intervient lors de l’alignement. La série D révèle un autre cas instructif. Entre les curseurs 60 et 120, le retard augmente de 13,23 à 19,01 ms et la RMS résiduelle baisse de 8,87 à 5,38 °/s, tandis que le niveau médian de D haute fréquence augmente de 3,04 à 5,28. Ces indicateurs décrivent des compromis différents.

Les sept fichiers 2025.12 du répertoire `chirp` ont aussi été traités sur leurs seuls passages Acro admissibles. En roulis, les retards apparents vont de 5,49 à 9,49 ms. Un seul arrêt complet a été observé au total sur cet axe. Le corpus ne permet donc pas une comparaison robuste des rebonds entre ces fichiers.

### Contrôle et répétitions

Le test de référence confronte les trois axes des 21 groupes au [CSV AE](audit-bbl-ae/mesures.csv), y compris le lacet sans consigne sur `4s`. Les tests synthétiques vérifient les décalages connus, les coupures, l’énergie d’une sinusoïde, les mesures manquantes, les rebonds et les limites moteur.

En série automatique, le tableau compte les empreintes de fichiers distinctes par position du curseur. Deux sessions issues de `i_09` représentent un seul fichier. Aucun réglage des quatre séries ne dispose ici de répétitions indépendantes en ordre alterné. Pour vérifier une différence A/B, recueillir plusieurs fichiers par réglage avec le même drone, le même mode, des tensions et des manœuvres comparables. Alterner l’ordre, par exemple A puis B, puis B puis A, et vérifier la reproductibilité sur les classes communes avant de conclure.

Exécuter `QT_QPA_PLATFORM=offscreen PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_effort.py tests/test_sweeps.py tests/test_desktop.py -k 'effort or sweep'` pour reproduire les contrôles ciblés.

## Interprétation du suivi dans le Tuning Advisor

Le lot 1.1-AJ (1.1.0.dev37) réutilise les calculs du [lot AI](#retard-résidu-et-effort) pour guider le contrôle des gains et des filtres. Dans **Diagnostic**, l’interprétation apparaît avec les contrôles des arrêts, du feedforward, du retard et de l’atténuation des filtres. Dans **Réglages**, P et le feedforward affichent la lecture du suivi. D, D Max et les filtres actifs ajoutent les mesures d’effort disponibles.

### Périmètre et preuves

Le calcul porte sur les seuls segments Acro admissibles de la session ou de la sélection expert, avec gaz dans [15 %, 100 %]. Les coupures, les sorties de cette plage et les valeurs angulaires absentes interrompent le calcul. Les arrêts exclus par le pilote ne sont pas recomptés dans les rebonds. Leurs échantillons restent dans les mesures continues, comme dans le comparateur. Les limites moteur sont mesurées sur le régime de gaz retenu, indépendamment de l’axe.

Le rapport JSON obtenu par `./run.sh --advisor data/blackbox/ff_0.bbl` contient `advisor.plan.effort`, indexé par axe. Le profil `acro-effort-v1` conserve les effectifs, le retard, les RMS, l’énergie de l’erreur retirée par alignement, les niveaux 80–300 Hz, les arrêts et les contacts aux bornes moteur. Le champ `reference` pointe sur le plus long intervalle continu avec les deux signaux angulaires disponibles. Cet extrait illustre une partie du calcul. Les mesures portent sur tous les intervalles admissibles. Une session hors périmètre laisse la section vide.

### Interprétation exploratoire

L’Advisor compare l’énergie retirée par l’alignement à celle qui reste après alignement, sur les mêmes instants de référence. Jauger la part du retard à partir de l’erreur complète pourrait confondre l’effet de l’alignement avec celui du retrait des fins de segments.

| Champ `focus` | Condition | Vérification proposée |
|---|---|---|
| `delay` | Au moins deux tiers de l’énergie retirés | Vérifier le retard avant d’envisager une hausse de P ou du feedforward. |
| `residual` | Au plus un tiers retiré | Comparer les arrêts et la marge moteur avant de modifier les gains. |
| `mixed` | Entre ces bornes | Comparer les deux mesures sur des manœuvres analogues. |
| `weak`, `limit`, `insufficient` | Commande trop peu variable, minimum à la borne haute, moins d’une seconde cumulée comparable ou calcul inexploitable | Recueillir davantage de commandes soutenues. |

Le rapport de deux pour un et le minimum d’une seconde sont des choix exploratoires. Ils servent à orienter la lecture. Ils ne mesurent ni la gravité de l’erreur ni la confiance statistique. Le conseiller ne déduit pas de nouvelle variation de gain ou de fréquence de ces mesures. Les hypothèses à faible confiance, les contrôles prioritaires et les fourchettes qualifiées conservent leurs propres critères. Pour D et les filtres, surveiller simultanément le bruit, le retard et les rebonds permet de repérer un compromis sur le vol suivant.

### Rejeu sur les vols réels

| Corpus | Sessions Acro utilisables | Retard dominant | Résidu dominant | Mixte | Faible sollicitation |
|---|---:|---:|---:|---:|---:|
| 4.3.1 et 4.5.1 | 8 | 11 | 0 | 5 | 8 |
| 2025.12.x | 7 | 0 | 17 | 4 | 0 |

Les quatre dernières colonnes comptent des axes. Les douze sessions 4.x exclusivement ANGLE ne donnent aucun conseil Acro. Sur les huit autres, les huit cas de faible sollicitation concernent le lacet. Les six pistes numériques exploratoires 4.x du lot AF sont conservées.

- Sur `ff_0` en roulis, le minimum à 16,00 ms ramène la RMS de 18,38 à 4,17 °/s sur 24 141 trames, soit 94,86 % de réduction d’énergie.
- Sur `20250907_aosmini_00` en roulis, un décalage de 6,99 ms ne ramène la RMS que de 5,76 à 5,73 °/s. Une recherche directe sur les 141 339 trames communes confirme le minimum à 14 trames et la réduction de 1,01 %. Ces deux cas illustrent pourquoi la durée du retard seule ne permet pas de choisir un gain.

Contrôles ciblés avec `QT_QPA_PLATFORM=offscreen PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_effort.py tests/test_betaflight4.py tests/test_desktop.py -k 'effort or all_4x_sessions or welcome_automatic_example_analysis'`.

## Sensibilité des conseils à un pic

Le lot 1.1-AK (1.1.0.dev38) teste si une brève portion du vol influe sur une suggestion. Une manœuvre volontaire, une perturbation ou un artefact de mesure peuvent produire un pic. Les données seules ne permettent pas d’en attribuer la cause.

### Protocole

1. Sur les plages Acro de la sélection, hors CHIRP, repérer par axe le maximum absolu de l’erreur consigne moins gyro (°/s) et du terme D disponible (unités brutes). Tous les niveaux de gaz sont inclus. Ce périmètre diffère de la séquence à gaz soutenus du lot AJ.
2. Prendre jusqu’à 150 ms de chaque côté du maximum sans franchir une rupture de plage ou une valeur manquante. Rapporter la somme des carrés dans cette fenêtre à celle du même signal sur toutes ses trames finies. Retenir la plus grande fraction parmi les signaux, afin de comparer des grandeurs d’unités différentes. Les deux RMS utilisent chacune leur propre nombre de trames.
3. Rejouer l’Advisor une seule fois si une piste chiffrée existe ou si la fraction atteint 50 %. Conserver au moins 90 % des trames finies du signal et l’équivalent d’une seconde à la fréquence mesurée. Ces seuils limitent le retrait de données et le coût de calcul. Ils ne constituent pas une validation statistique.
4. Retirer cette même fenêtre sur les trois axes, en maintenant séparés les segments avant et après. Recalculer les contrôles avec le même objectif. Comparer les statuts et prérequis, puis les valeurs, bornes et justifications des pistes initiales. Une permutation de l’axe déterminant à plage et valeur constantes est signalée séparément.
5. Conserver les mesures, preuves, suggestions et niveaux de confiance du premier calcul. Le second calcul ne publie aucune nouvelle valeur. Les résultats dérivés figurent dans `plan.robustness` sous le profil `acro-peak-replay-v1`. Une suggestion qui change ou disparaît demande une vérification sur un autre vol.

Le diagnostic et la vue détaillée ouvrent la fenêtre sur les courbes. Le rapport HTML reprend la part d’énergie, les RMS et le résultat par paramètre. Une absence de changement n’écarte ni plusieurs incidents distincts ni un défaut persistant.

### Résultats sur le corpus

| Groupe | Sessions Acro | Seconds calculs | Pistes identiques, même axe | Même plage, axe différent | Pistes modifiées ou absentes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Betaflight 4.x | 8 | 6 | 6 | 0 | 0 |
| Dossier `chirp`, portions Acro | 7 | 7 | 38 | 2 | 0 |

Les douze sessions 4.x exclusivement ANGLE restent hors périmètre. Aucun contrôle ne change de statut ou de prérequis sur les treize seconds calculs.

- Sur `i_09` session 1, le pic à 11,467 s représente 91,65 % de l’énergie de l’erreur de roulis. La RMS passe de 25,55 à 7,46 °/s. Aucune piste numérique n’est ajoutée. Sur la session 2, la fraction maximale est de 9,02 % en lacet et aucune piste ne nécessite de second calcul.
- Sur `20250907_aosmini_00`, le pic d’erreur de lacet à 212,836 s représente 19,46 % de l’énergie de ce signal. Hors pic, le roulis remplace le tangage comme axe déterminant pour les deux filtres. Les plages restent de 760 à 779 Hz pour `gyro_lpf2_static_hz` et de 115 à 117 Hz pour `dterm_lpf2_static_hz`.

Les cas de changement de valeur et de disparition sont testés sur des plans synthétiques. Aucun vol de ce corpus ne démontre à lui seul l’efficacité en vol d’un réglage proposé.

Tests ciblés avec `QT_QPA_PLATFORM=offscreen PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_advisor_robustness.py tests/test_betaflight4.py tests/test_desktop.py::test_welcome_automatic_example_analysis`.

## Répétition des pistes sur plusieurs vols

Le lot 1.1-AL (1.1.0.dev39) compare les pistes exploratoires du vol actif avec celles d’autres fichiers ouverts. Il complète le contrôle hors pic du lot AK. Il répond à la question « Le logiciel propose-t-il régulièrement ce même essai lorsque les réglages enregistrés restent identiques ? ». L’efficacité après modification relève du protocole de calibration et de la comparaison avant/après.

### Périmètre et comptage

- Le bouton de l’historique requiert au moins deux sessions ouvertes associées au même profil. Les archives de la bibliothèque restent consultables dans l’historique. Le rapprochement ne repose jamais sur le seul nom du drone.
- Le calcul exige le même profil, le même matériel déclaré lors de l’association, le même nombre de pôles effectif, le même firmware pris en charge, la même carte et la même fréquence nominale. L’empreinte `advisor.gains.configuration` compare le nom et les paramètres enregistrés en excluant les deux mesures variables de lissage RC. Un matériel non documenté reste à vérifier.
- L’analyse repart des sessions entières avec horloge valide et plages Acro libres, en respectant les exclusions locales de l’Advisor. Le calcul est séquentiel et annulable. Seules les signatures des pistes sont conservées pour la comparaison. En l’absence de piste exploratoire active, il s’arrête après le premier vol.
- Pour chaque piste active (PID, Feedforward, D Max, filtre ou TPA), le comparateur exige les mêmes valeur actuelle, premier essai, bornes, unité, axes concernés et motif. La piste doit résister au retrait du pic dans les deux sessions. Seul un changement d’axe déterminant à suggestion partagée constante est toléré. Le détail de chaque session précise le résultat hors pic.
- Le dénominateur compte les autres empreintes SHA-256 de fichiers comportant au moins une session comparable. Toutes les sessions du fichier actif sont exclues des répétitions. Un autre fichier ne contribue au numérateur que si toutes ses sessions admissibles concordent. Une piste absente, modifiée ou non vérifiable hors pic ne contribue pas au numérateur. Les sessions hors périmètre restent visibles avec leur motif.
- Deux fichiers distincts peuvent contenir des extraits d’un même vol. Le comptage ne prouve ni l’indépendance physique des essais ni la similarité des manœuvres. Aucune valeur n’est créée, aucun niveau de confiance relevé et aucune entrée de calibration enregistrée.

### Contrôle sur trois journaux AOS Mini

Le test associe les trois fichiers à un profil temporaire. Le vol actif est `20250907_aosmini_00.bbl`. Le fichier `20250918_aosmini_00.bbl` partage son empreinte de réglages. Le fichier `20250918_aosmini_01.bbl` est écarté pour réglages différents.

| Paramètre | Valeur enregistrée | Premier essai | Plage active | Autres fichiers concordants |
| --- | ---: | ---: | ---: | ---: |
| P roulis | 33 | 32 | 32 | 0 / 1 |
| I roulis | 52 | 50 | 50–51 | 1 / 1 |
| I tangage | 98 | 95 | 95–97 | 1 / 1 |
| D tangage | 44 | 43 | 43 | 1 / 1 |
| Gyro LPF2 | 800 Hz | 760 Hz | 760–779 Hz | 1 / 1 |
| D-term LPF2 | 120 Hz | 115 Hz | 115–117 Hz | 1 / 1 |

La piste P en roulis manque le 18 septembre. La piste D en roulis propre au second vol ne s’ajoute pas aux suggestions du vol actif. Le changement d’axe hors pic sur les deux filtres du 7 septembre reste visible. Un seul autre fichier est comparable, ce qui limite la portée du résultat.

Reproduction avec `QT_QPA_PLATFORM=offscreen PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_recurrence.py tests/test_desktop.py::test_recurrence_real_aosmini tests/test_desktop.py::test_setting_history_profile_and_comparison tests/test_i18n.py`.

## Gestes comparables à réglages identiques

Le lot 1.1-AM (1.1.0.dev40) ajoute un contrôle à la demande dans **Suggestions sur plusieurs vols**. Le pilote choisit une piste du vol actif, puis une session admissible d’un autre fichier. Une piste absente ou divergente sur cette session peut également être examinée. Les sessions écartées par le contrôle AL restent exclues.

### Lecture des mesures

- Le calcul porte sur les axes concernés par la piste active. Pour un réglage partagé, chaque axe possède sa propre ligne et son propre effectif. La première valeur appartient au vol actif, la seconde au vol choisi, indépendamment de la chronologie.
- L’appariement réutilise le moteur **Avant / Après** sur les plages Acro libres des deux sessions. Le retrait temporaire du pic du lot AK ne modifie pas ces plages. Le classement repose sur les commandes précédant l’arrêt. Les conditions incluent le même axe, le même sens, le régime de gaz et des écarts maximaux de 20 % du plus grand pic de consigne, 30 ms de durée et 10 points de gaz. Les exclusions locales restent appliquées.
- Les paires admissibles sont parcourues par distance croissante. Un arrêt retenu ne peut servir qu’une fois dans la comparaison. Un même arrêt peut être examiné dans une autre comparaison. La liste détaillée affiche les deux côtés de chaque paire.
- Les médianes sont calculées séparément sur les deux côtés des mêmes paires. Le rebond est rapporté au pic de consigne. La stabilisation correspond au retour à ±20 °/s pendant au moins 40 ms. L’erreur RMS porte sur les 150 ms après le retour au neutre. Le bruit D est exprimé en unités brutes RMS entre 100 et 400 Hz, de −100 à +150 ms.
- Une mesure manquante sur une paire rend la colonne indisponible des deux côtés pour cet axe. Zéro paire donne des tirets. Un effectif indisponible signale une impossibilité de calcul. Le détail explique les refus lorsque le moteur dispose des arrêts.
- Ces mesures décrivent des arrêts. Elles ne couvrent pas toutes les conditions de vibration ou de hauts gaz qui motivent les pistes de filtre et de TPA. Elles ne modifient ni les suggestions, ni la confiance, ni le décompte par fichier, ni le carnet de calibration. La vérification préalable à une calibration conserve ses seuils et masque les médianes.

### Contrôle sur les vols réels

La comparaison de `20250907_aosmini_00.bbl` avec `20250918_aosmini_00.bbl` donne les résultats suivants pour une piste de filtre commune aux trois axes.

| Axe | Paires | Rebond (%) | Stabilisation (ms) | Erreur RMS (°/s) | Bruit D RMS |
| --- | ---: | ---: | ---: | ---: | ---: |
| Roulis | 4 | 0,59 → 0,45 | 31,21 → 25,22 | 21,37 → 17,42 | 1,74 → 2,17 |
| Tangage | 2 | 0,95 → 0,66 | 44,94 → 22,22 | 11,18 → 15,06 | 9,20 → 1,78 |
| Lacet | 0 | — | — | — | — |

Les deux journaux donnent les mêmes plages pour les filtres. En roulis, le bruit D augmente alors que l’erreur de suivi baisse. En tangage, ces deux mesures évoluent en sens inverse. Les réglages enregistrés étant identiques, ces écarts illustrent la variabilité entre vols. Les effectifs restent faibles et le lacet ne fournit aucune paire.

Contrôle reproductible avec `QT_QPA_PLATFORM=offscreen PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_multivol_ranges.py::test_coverage_reports_all_axes_and_preserves_guards tests/test_desktop.py::test_recurrence_real_aosmini tests/test_desktop.py::test_guided_comparison_real_stops`.

## Variabilité entre fichiers sur les arrêts communs

Le lot 1.1-AN (1.1.0.dev41) mesure la dispersion observée à réglages identiques. Il complète la comparaison de deux sessions du lot AM. Le bouton **Variabilité entre fichiers** lance le calcul pour les axes de la piste active, indépendamment de la ligne choisie dans la liste des autres vols.

### Sélection des gestes et des fichiers

1. Reprendre toutes les sessions ouvertes admissibles du lot AL, y compris celles où la piste diffère ou manque. Vérifier de nouveau la compatibilité des profils et des paramètres avant le calcul. Écarter les autres sessions du fichier actif.
2. Pour chaque axe, apparier les arrêts du vol actif à ceux de chaque autre session avec le moteur de **Tendances multivols**. Chaque arrêt sert au plus une fois dans une même paire de sessions. Conserver les arrêts du vol actif qui ont un partenaire dans chacune des sessions. Une session sans partenaire rend cette intersection vide. Il reste possible de consulter chaque paire séparément dans le lot AM.
3. Calculer par session les médianes du rebond, de la stabilisation, de l’erreur RMS et du bruit D sur ce sous-ensemble commun. La colonne **Tous les arrêts** compte les arrêts exploitables de la session avant intersection. Sélectionner une ligne pour consulter le motif d’indisponibilité éventuel.
4. Regrouper les autres sessions par empreinte SHA-256. Pour chaque mesure, prendre la médiane des médianes de session de chaque fichier. Le vol actif sert de référence pour les gestes et reste en dehors de la distribution. Si une mesure manque dans une session, laisser les statistiques de cette mesure vides. Les autres colonnes restent disponibles.
5. Afficher la médiane entre fichiers et, à partir de deux autres fichiers, le minimum et le maximum observés. À partir de huit autres fichiers, le moteur existant rééchantillonne les fichiers entiers avec remise sur 10 000 tirages communs aux mesures complètes. Les quantiles 2,5 % et 97,5 % des médianes donnent un intervalle bootstrap approximatif. Des bornes confondues restent masquées.

La plage observée porte sur des mesures de vol. Elle ne constitue pas une fourchette de réglage. L’intervalle dépend des gestes du vol actif et suppose des fichiers indépendants. Deux extraits d’un même vol peuvent avoir des empreintes différentes. Ces résultats ne modifient ni les pistes, ni la confiance, ni la calibration.

### Vérification

Sur les deux fichiers AOS Mini admissibles du lot AL, le vol actif du 7 septembre compte huit arrêts exploitables en roulis et quatre en tangage. Le fichier du 18 septembre en compte respectivement cinq et sept. Quatre arrêts de roulis et deux de tangage sont communs. Les erreurs RMS médianes du vol actif et de l’autre fichier sont respectivement de 21,37 et 17,42 °/s en roulis, de 11,18 et 15,06 °/s en tangage. En lacet, aucun arrêt n’est commun. Avec un seul autre fichier admissible, la plage et l’intervalle restent vides.

Les tests synthétiques vérifient le poids des fichiers à plusieurs sessions, les données manquantes, l’ordre des entrées, les bornes confondues et le seuil de huit fichiers. Le corpus réel ne permet pas de vérifier la couverture statistique de l’intervalle.

Reproduction avec `QT_QPA_PLATFORM=offscreen PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_variation.py tests/test_before_after.py tests/test_desktop.py::test_recurrence_real_aosmini`.

## Préparer un seuil de baisse utile

Le lot 1.1-AO (1.1.0.dev42) ajoute un repère de préparation dans **Variabilité entre fichiers**. Le pilote sélectionne un axe et une mesure. Les quatre mesures visées sont le rebond en points de pourcentage, la stabilisation en ms, l’erreur RMS en °/s et le bruit D en unités brutes RMS. Une baisse sur une seule mesure ne suffit pas pour conclure à une amélioration globale.

### Calcul conditionnel au vol actif

1. Reprendre les arrêts communs du lot AN. Pour chaque autre fichier admissible, calculer la médiane des médianes de ses sessions, puis l’écart absolu entre cette valeur et celle du vol actif. Un fichier conserve le même poids quel que soit son nombre de sessions.
2. Afficher la médiane de ces écarts. Calculer les écarts avant leur médiane évite que des écarts de sens opposés se compensent. Avec une référence de 10 et des mesures de 8 et 12, la médiane des mesures vaut 10 et l’écart absolu médian vaut 2.
3. Rééchantillonner ensemble mesures et écarts par fichier sur les mêmes 10 000 tirages du lot AN. L’intervalle affiché dans le panneau inférieur concerne la médiane des écarts absolus. Celui du tableau supérieur concerne la médiane des mesures. Les deux intervalles peuvent avoir des bornes différentes, voire un seul être disponible.
4. Si la mesure est incomplète ou sans geste commun, ne fournir aucun seuil. En dessous de huit autres fichiers ou si les deux quantiles de l’écart coïncident, conserver uniquement la médiane descriptive quand elle existe.
5. Avec un intervalle exploitable, retenir le maximum entre son quantile supérieur à 97,5 % et le minimum souhaité. Un champ vide laisse la borne statistique seule. La baisse recherchée doit dépasser strictement le seuil. Si celui-ci atteint ou dépasse la valeur active, la fenêtre signale que cet objectif est impossible à dépasser pour une mesure non négative.

Les minimums sont temporaires et distincts par axe et mesure. Ils n’écrivent rien dans le carnet de calibration, y compris si un protocole y est verrouillé. Le repère ne modifie ni les réglages, ni le classement, ni la confiance de l’Advisor.

L’intervalle est conditionnel au vol actif et aux gestes retenus. Sa borne supérieure estime l’incertitude sur une médiane. Elle ne prédit pas la dispersion d’un prochain vol et ne constitue pas un test de l’effet d’un réglage. Le protocole de calibration personnelle reste distinct, avec des paires disjointes et une validation séparée.

### Vérification

Sur les vols AOS Mini du lot AN, les écarts absolus d’erreur RMS atteignent 3,95 °/s en roulis et 3,88 °/s en tangage. Avec un seul autre fichier, aucun seuil ne s’affiche. Aucun arrêt commun n’est disponible en lacet.

Les tests synthétiques couvrent les écarts de signes opposés, les fichiers à plusieurs sessions, les intervalles dégénérés, les données manquantes, les minimums par axe et les seuils inatteignables. Le corpus réel ne permet pas de vérifier la couverture de l’intervalle à huit fichiers.

Reproduction avec `QT_QPA_PLATFORM=offscreen PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_variation.py tests/test_desktop.py::test_recurrence_real_aosmini tests/test_desktop.py::test_benchmark_keeps_transient_minima_separate`.

## Détail du score par objectif

Le lot 1.1-AP (1.1.0.dev43) explique le [classement des configurations observées](#classement-par-objectif-11-ab) dans les tendances multivols. Le pilote choisit une configuration classée, puis l’un de ses fichiers. Le détail conserve l’axe, le vol actif, l’objectif, les arrêts communs et les avertissements du classement. Sans score, le bouton reste désactivé.

### Interprétation

Soient A la mesure du vol actif, B la mesure du fichier choisi et w le poids du critère en points. Les écarts bruts affichés valent B − A. Les écarts de rebond et de marge sont en points de pourcentage.

- Pour le rebond, le temps de stabilisation, l’erreur RMS et le bruit D, la contribution vaut `w × (A − B) / (A + B)`. Une baisse apporte des points.
- Pour la marge moteur, la contribution vaut `w × (B − A) / (A + B)`. Une hausse apporte des points. Deux valeurs nulles donnent zéro point. Une marge nulle déclenche toujours l’alerte de saturation.
- Le score du fichier additionne les cinq contributions avant arrondi. Le classement prend la médiane des scores des fichiers du groupe. Les médianes de chaque mesure dans la grille principale peuvent donc provenir de fichiers différents. Le vol actif a un score individuel nul, même si sa configuration affiche un score médian non nul.

### Seuil d’écart

Pour une autre configuration, le calcul reprend la borne statistique du lot AO sur les mêmes arrêts communs que le classement, avec le vol actif comme référence. Seuls les autres fichiers classés sous les réglages de référence alimentent les écarts absolus. Les doublons rejetés du classement sont exclus. L’ajout d’une configuration peut réduire le nombre de gestes communs par rapport au lot AN.

Le tableau compare |Δ| à la borne supérieure de l’intervalle bootstrap de la médiane des écarts absolus, avant arrondi. Le calcul demande au moins huit autres fichiers de référence et des bornes distinctes pour le critère considéré. Aucun seuil ne s’applique à la marge moteur ni aux fichiers du groupe de référence. Les minimums temporaires de la fenêtre AO ne sont pas repris.

Le dépassement du seuil peut correspondre à une dégradation. Il ne prouve pas l’effet d’un réglage. Le détail ne modifie ni les rangs ni la calibration personnelle et ne déclenche aucun conseil numérique.

### Contrôle sur trois vols AOS Mini

Les deux fichiers `20250907_aosmini_00.bbl` (actif) et `20250918_aosmini_00.bbl` partagent les mêmes réglages. Le fichier `20250918_aosmini_01.bbl` présente six gains PID différents en roulis et tangage. Sur les deux arrêts de tangage communs aux trois sessions, ses contributions par rapport au vol actif sont les suivantes.

| Critère | Vol actif | Fichier modifié | Freestyle (points) | Cinématique (points) |
| --- | ---: | ---: | ---: | ---: |
| Rebond (%) | 0,95 | 1,88 | −13,173 | −6,587 |
| Stabilisation (ms) | 44,94 | 76,89 | −6,557 | −2,623 |
| Erreur RMS (°/s) | 11,18 | 16,68 | −2,959 | −3,946 |
| Bruit D RMS | 9,20 | 2,02 | +6,404 | +25,614 |
| Marge moteur (%) | 0 | 0 | 0 | 0 |
| **Score du fichier** | | | **−16,29** | **+12,46** |

La part du bruit D passe de 10 % à 40 %. Le fichier modifié reste derrière la configuration de référence, dont les scores médians sont respectivement +10,04 et +15,50. Les deux configurations atteignent la limite moteur. Le seul autre fichier à réglages identiques ne permet pas de calculer un seuil. Aucun arrêt de lacet n’est commun aux trois sessions.

Reproduction avec `QT_QPA_PLATFORM=offscreen PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_before_after.py::test_aos_ranking_changes_with_goal_but_keeps_motor_warning tests/test_multivol_ranges.py::test_score_breakdown_uses_only_same_configuration_repeats tests/test_desktop_locales.py`.
