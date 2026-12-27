# Qualification du noyau et de l’interface de bureau

La [préversion 1.0.0a2](../HISTORY.md) couvre les jalons 0.1 et 0.2 du [plan](v1/plan-developpement.md). Le noyau importe les journaux en lecture seule, l’interface Qt permet de vérifier les résultats et d’exporter des sélections natives.

## Synthèse et validation 1.0-D

La [RC2](1.0.0rc2-candidates.json) est une candidate de test. Le rejeu des neuf journaux avec `scripts/qualify_beta.py coverage` reproduit le fichier [de référence](beta-coverage.csv) octet pour octet. Aucune plage validée ne sort de la synthèse. Le registre de calibration reste vide.

| Recette | Vérifications |
|---|---|
| T21 et T22 | Présentation Qt et JSON des écarts signés, essais isolés synthétiques sur les cinq gains, refus des entrées hors domaine ou incomplètes. |
| T23 | Intersection réduite à un cran, refus des axes manquants, plages disjointes, directions opposées, cran non confirmé et recouvrement d’un curseur avec un gain direct. Les masques restent locaux à l’affichage. |
| T24 | Rejeu des variantes statiques et des refus du modèle. La synthèse ignore les plages simulées. |
| T25 et T26 | Réglage B dans la plage, hors plage ou inchangé. Baisse de la cible et perte de marge moteur sur données contrôlées. Conservation des versions, refus après changement de contexte ou de règle. |

Les exécutables Linux x64 et Windows x64 sous Wine ont réussi le test intégré sur 256 trames. Les archives ont été vérifiées par SHA-256. Les essais sous Windows natif et la validation indépendante des modifications restent ouverts.

## Gaz, I et radio 1.0-C

Reproduire le [relevé du lot](advanced-10c.csv) avec `python scripts/audit_advanced.py > build/advanced.csv` puis le comparer au fichier de référence. Le [gel de développement](1.0.0rc2.dev3-candidates.json) identifie le code, le dictionnaire via les sources et les résultats de l’audit. Les sept sessions récentes fournissent chacune quinze contrôles. Les deux sessions historiques sont hors périmètre.

| État principal | Nombre de lignes |
|---|---:|
| Mesures disponibles pour examen | 69 |
| Low TPA potentiellement désactivé après franchissement | 20 |
| Lacet exclu du mode I-Term Relax enregistré | 7 |
| Geste ou terme I manquant | 4 |
| Variations RC insuffisantes | 3 |
| Terme D absent ou nul | 2 |

### Reproduire sur AOS Mini

Sur `20250907_aosmini_00.bbl`, ouvrir **Alt+7 → Gaz, I et radio**, session entière. Le TPA de 50 % commence à 40 % des gaz théoriques. À 70 % de gaz, la branche haute donne un facteur 0,75. Une demande de 30 % d’atténuation avec une tolérance de ±1 point donne les taux entiers 58 à 62 %. Cette fourchette résout uniquement l’équation pour l’objectif saisi. Le journal ne démontre aucun besoin de changer le taux.

Sur le roulis, le D RMS vaut 11,634 unités brutes sous le seuil et 18,483 au-dessus. Les 33 et 25 intervalles n’ont pas été appariés par geste. Le boost des gaz peut faire diverger le signal enregistré de l’entrée du TPA. La variation de D ne mesure donc pas l’efficacité du TPA.

Le Dynamic Idle indique 2 500 tr/min. Dans 19 passages à très bas gaz, le 5ᵉ percentile du minimum instantané des moteurs est de 2 450 tr/min, avec 22,714 % des 85 986 trames retenues sous la cible. Un passage sous cette valeur ne démontre ni désynchronisation ni perte de poussée.

Entre les AOS Mini du 7 et du 18 septembre à gains identiques, les coupures actives de lissage passent de 41 à 40 Hz. La comparaison les affiche comme observations de session et conserve une empreinte de configuration identique.

### Limites de validation

Avant d’activer des recommandations, contrôler les régimes sur vols indépendants de configuration connue, avec un paramètre modifié à la fois, des gestes comparables et un état d’activation vérifié. Distinguer une variation de consigne d’une variation de gaz, et le comportement du récepteur de celui du pilote. Sur les moteurs, confronter les mesures au régime de chaque moteur, à la batterie et aux conditions de vol.

## Filtres et RPM 1.0-B

Reproduire le [relevé du lot](filters-10b.csv) avec `python scripts/audit_filters.py > build/filters-10b.csv` puis le comparer au fichier de référence. Le [gel de développement](1.0.0rc2.dev2-candidates.json) identifie les sources et le corpus. Le CSV reprend les contraintes par défaut. Les observations et références de trames sont accessibles avec `--advisor`.

| Vérification | Résultat |
|---|---|
| Sept vols Betaflight 2025.12.x | 14 étages statiques simulables, 13 désactivés et un LPF dynamique exclu |
| Entrées de rejeu | Aucune entrée à la cadence de ces 14 étages. Journaux à 2 kHz, traitements à 4 ou 8 kHz |
| Pistes RPM | 33 pistes représentatives dont le rang est configuré |
| Pistes fixes | 10 pics représentatifs dans la bande déclarée du Dynamic Notch |
| Deux sessions Betaflight 3.1.x | Révision hors périmètre du conseiller de filtrage |

Les pistes correspondent à des hypothèses par axe et par rang. Elles ne dénombrent ni des moteurs distincts ni des filtres à ajouter. Un pic peut correspondre à plusieurs régimes. Une position dans la bande ne renseigne pas sur l’atténuation obtenue. La couverture d’un pic fixe reste consultable en l’absence d’eRPM.

### Reproduire le cas AOS Mini

Ouvrir `20250907_aosmini_00.bbl` en session entière, puis **Alt+7 → Filtres et RPM**. Sélectionner la piste H1 de roulis à 560,686 Hz, présente dans 27 classes sur 34. Choisir le deuxième LPF du D, un PT3 à 120 Hz traité à 4 kHz.

- Les limites d’exploration initiales de 0,10 ms et 0,50 dB donnent 115 à 122 Hz.
- Demander 0,50 dB d’atténuation supplémentaire au pic réduit la plage à 115–117 Hz. Ouvrir la variante à 117 Hz dans le simulateur. La cadence enregistrée interdit le rejeu.
- Ramener la limite de retard supplémentaire à zéro ne laisse aucun cran pour cet objectif. Demander à la place une réduction du retard de 0,010 ms donne 121–122 Hz.

Les tests comparent chaque cran du calcul à la réponse discrète de F20 pour PT1, PT2 et PT3. Ils couvrent les objectifs impossibles, les limites de Nyquist, les cadences absentes et la couverture des notches. **Aucune proposition de réglage en vol n’est qualifiée.** Pour ouvrir la qualification, il manque des mesures d’entrée à pleine cadence et des vols indépendants avec changement isolé, contrôle des effets sur le bruit, le suivi, la marge moteur et les autres axes.

## PID et feedforward 1.0-A

La version `1.0.0rc2.dev1` expose quinze lignes par session. Le [relevé complet](gains-10a.csv) a été obtenu avec `python scripts/audit_gains.py > build/gains.csv`. Le script utilise un cache dédié, traite les neuf journaux, vérifie la sérialisation JSON stricte et affiche les différences de gains entre enregistrements de même nom, carte et firmware. Cette présélection ne certifie pas l’identité physique du matériel.

| Motif principal | Décisions |
|---|---:|
| Contrôle préalable sur l’axe | 67 |
| Gain enregistré à zéro | 38 |
| Firmware historique hors périmètre | 30 |
| Proposition numérique | 0 |

La comparaison des quinze gains sur les quatre paires candidates donne zéro différence sur une paire AOS Mini, six sur chacune des deux autres paires AOS Mini et six sur FlipMini. Aucun effet ne peut être attribué à un changement isolé. Le seul journal récent avec feedforward actif est `8.bbl`. Le [gel de développement](1.0.0rc2.dev1-candidates.json) ne contient aucune calibration validée. Lever un contrôle préalable ne suffit donc pas à faire apparaître une fourchette.

### Qualification à poursuivre

Voir le [diagnostic des blocages de la RC2 et le protocole proposé](activation-conseils-v1.md) pour les trois premières règles numériques.

Pour chaque contexte, définir avant l’analyse le critère utile, son effet minimal, les tolérances des indicateurs secondaires et le domaine de mesure. Mesurer la dispersion à réglages constants. Documenter la configuration complète, le matériel et les conditions de vol. Séparer les vols de calibration et de validation, comparer des gestes de même régime et vérifier que seul le réglage examiné a changé. Contrôler aussi les paramètres absents des en-têtes et les effets des curseurs. Les mesures d’une sélection ne prouvent pas à elles seules la causalité du gain.

La revue doit confirmer chaque cran retenu sur des paires indépendantes, vérifier les limites du firmware et la couverture, puis versionner les données de calibration et leurs références. Pour D Max, documenter son activation effective. Le registre de production reste vide dans l’intervalle. Les scénarios de `tests/test_gains.py` vérifient le calcul sur données fictives et ne qualifient aucun réglage.

## Recette Linux de la 1.0.0rc2

Les [quatre essais de la RC2](recette-linux-rc2.json) reprennent la [recette RC1](recette-linux-rc1.json) et utilisent le journal complet `20250907_aosmini_00.bbl` monté sous le nom `Vol été.bbl`. Le binaire extrait retrouve 507 783 trames, 64 événements, trois rebonds candidats en roulis et 22 cartes sans direction de réglage. La première vérification concerne le filtrage RPM en roulis. Le fichier original conserve son empreinte.

| Bibliothèque | Première ouverture | Après fermeture et relance |
|---|---|---|
| Vide | Décodage complet | Cache RC réutilisé |
| Copie de la bêta 0.9-E | Nouveau décodage, état utilisateur conservé | Cache RC et état utilisateur retrouvés |

Chaque passage vérifie la version, le statut et l’empreinte du journal dans le rapport JSON, puis les horloges native et relative de 256 lignes CSV. Les contrôles de migration couvrent le profil associé, son historique, une annotation, la référence A en révision 1, le nom du modèle de courbes et les curseurs 2 et 20. Une relecture isolée des fiches a modifié les octets 27 et 95 de l’en-tête SQLite. La recette vérifie donc l’intégrité des bases, leur schéma et les données persistantes.

### Reproduire la recette

Utiliser un hôte Linux x86-64 de type Debian avec Git, Bubblewrap autorisé à isoler les espaces de noms, `ldd`, la locale C.utf8, Fontconfig, DejaVu et l’environnement de bureau du projet. Conserver l’historique Git incluant `8d02870`. Placer dans `dist/` les archives Linux de `1.0.0b1.dev5` et de `1.0.0rc2` avec leurs fichiers `.sha256`. Au besoin, reconstruire la bêta dans un répertoire de travail distinct à cette révision. Pour chaque version, exécuter successivement `python scripts/build_desktop.py`, `python scripts/check_desktop.py` et `python scripts/package_beta.py linux` dans son environnement, puis rassembler les archives et leurs empreintes côté RC.

```bash
mkdir -p build
python scripts/qualify_beta.py check
python scripts/check_release.py > build/acceptance-rc2.json
```

Le pilote utilise Python sur l’hôte pour préparer une bibliothèque temporaire et vérifier les résultats. Les exécutables tournent sans réseau, sans interpréteur Python ou Node installé dans leur racine et sans accès à la bibliothèque personnelle. Qt fonctionne hors écran avec le noyau et des bibliothèques système de l’hôte. Un essai manuel sur poste graphique vierge reste nécessaire. Le paquet Windows a décodé 256 trames sous Wine. Windows natif et la validation indépendante des règles restent à qualifier.

## Tuning Advisor intégré

### Recette T21–T26 · 0.9-E

Le [gel de la 1.0.0b1.dev5](beta-candidates.json) conserve les règles de mesure de la 0.9-D. Le [plan des contrôles](plan-advisor.csv) précise l’ordre, les prérequis, les regroupements et la première vérification avant masquage. Sur le corpus de développement avec objectif de lacet explicite « conserver », les mesures des 198 cartes et les effectifs par famille restent identiques à la 0.9-D. Le classement porte sur les contrôles à examiner.

| État | Cartes | Interprétation |
|---|---:|---|
| Recommandée | 32 | Vérification d’une piste RPM ou d’un contact moteur |
| À confirmer | 3 | Mesure à confronter à une hypothèse alternative |
| Bloquée | 19 | Prérequis à examiner avant d’interpréter le réglage |
| Optionnelle | 6 | Objectif de lacet explicite |
| Données insuffisantes | 104 | Couverture, mesure ou configuration insuffisante |
| Sans écart observé | 34 | Résultat limité aux cas évaluables |

Sans objectif de lacet, les contrôles de préférence demandent un objectif. Une carte masquée reste dans le graphe. Les liens vers un même paramètre permettent de retrouver les autres axes. Une carte « Recommandée » conseille une vérification, avec direction nulle. L’activation de directions reste conditionnée à une qualification indépendante.

1. Ouvrir le premier AOS Mini, attendre la synthèse, cliquer sur la cellule Advisor de roulis. Vérifier la priorité donnée à l’harmonique moteur. Sur le rebond de roulis, retrouver le contrôle mécanique, le contact à gaz bas sur un arrêt commun et la première fenêtre de puissance D entre 100 et 400 Hz. La puissance D n’a pas de seuil de danger qualifié.
2. Masquer l’harmonique et filtrer sur les blocages. La ligne de rebond reste bloquée. Ouvrir le prérequis masqué, puis le réafficher. Le test de résolution couvre aussi le recouvrement d’un curseur partagé et d’un gain direct sur des empreintes synthétiques, ainsi que deux intentions incompatibles. Les journaux du corpus ne décrivent pas la portée réelle des curseurs Betaflight.
3. Choisir le retard gyro en tangage. Vérifier que l’essai statique reprend la preuve et l’axe, puis le mode théorique si l’entrée exacte est inconnue. La variante ne modifie ni les données ni les prérequis.
4. Dans Courbes, sélectionner les trames 405000 à 486999 en roulis puis utiliser Alt+7. Sept contrôles sont visibles sur cet axe. Toutes les ancres de la nouvelle analyse restent dans la plage. Vérifier le recalcul après choix de l’objectif de lacet. Revenir à la session entière pour ouvrir une fiche A et appliquer la [recette avant/après](#fiches-avantaprès).
5. Les tests de démarrage des deux exécutables vérifient les 22 cartes sur un extrait de 256 trames. La synthèse ne doit pas conclure à l’absence de changement sur cet extrait.

Pour reproduire le relevé depuis la racine après activation de l’environnement du projet, utiliser une bibliothèque sans annotations ni profils personnels.

```bash
python scripts/qualify_beta.py check
python -m pid_tune --cache build/qualify09e --advisor --yaw-objective preserve data/blackbox/chirp/*.bbl good_tune.BBL stock_tune.BFL > build/advisor09e.json
python scripts/summarize_advisor.py --plan < build/advisor09e.json > build/plan-advisor.csv
cmp build/plan-advisor.csv doc/plan-advisor.csv
```

## Bêta de test

### État du lot 0.9-D

Le [gel de la 1.0.0b1.dev4](beta-candidates-09d.json) identifie les huit règles Advisor, les cinq familles de diagnostics, le détecteur, le code, les dépendances, le protocole et les neuf fichiers déjà utilisés pendant le développement. Ces neuf journaux sont exclus de la campagne indépendante. Le recalcul sans exclusion avec l’objectif de lacet `preserve` reproduit le fichier [diagnostic-advisor.csv](diagnostic-advisor.csv) à l’octet près.

Le [relevé détaillé par famille, axe et régime](beta-coverage.csv) inclut les groupes d’événements vides. Les lignes de diagnostic comptent les cartes effectivement émises par règle et les lignes Advisor les évaluations par statut. Une carte peut résumer plusieurs passages. Les nombres de cartes et d’événements ne s’additionnent pas.

| Candidats en développement | Bas | Maintenu | Variable | Inconnu | Total |
|---|---:|---:|---:|---:|---:|
| Arrêt en roulis | 40 | 1 | 1 | 0 | 42 |
| Arrêt en tangage | 45 | 1 | 0 | 0 | 46 |
| Arrêt en lacet | 13 | 1 | 0 | 0 | 14 |
| Inversions, trois axes | 0 | 0 | 0 | 0 | 0 |
| Variations de gaz | 191 | 0 | 121 | 0 | 312 |

Sur 102 arrêts, 98 sont à gaz bas. Cette concentration limite fortement l’étude des autres régimes. Aucune inversion détectée ne permet d’estimer combien d’inversions réelles auraient été manquées. Les 84 cartes de diagnostic se répartissent entre mécanique (43), autorité (15), gaz (14), contrôle (9) et filtrage (3). Sur 198 évaluations Advisor, 60 demandent une vérification, 34 ne montrent aucun écart et 104 manquent de données.

**Zéro session arbitrée indépendante.** Les colonnes de précision, rappel et intervalles à 95 % valent `NA` dans chaque groupe. Les 102 arrêts du prototype sont un contrôle de régression. Ni la concordance historique, ni les tests synthétiques, ni les essais d’usage T20 ne fournissent de vérité terrain. Aucune direction qualifiée. Les cartes de diagnostic et les contrôles Advisor demandent des références spécifiques à leurs observations et contreparties. Le score des gestes ne qualifie pas ces cartes.

### Rejouer le gel

Depuis la révision de la bêta, dans l’environnement Python du projet, utiliser un cache de calcul sans profils ni annotations. La commande `freeze` crée un nouveau manifeste exclusivement au début d’une campagne. Elle refuse d’écraser un gel existant.

```bash
python scripts/qualify_beta.py check
python scripts/qualify_beta.py coverage > build/beta-replay.csv
cmp doc/beta-coverage.csv build/beta-replay.csv
```

### Plan indépendant pour les événements

1. Réserver une machine dont les vols n’ont jamais servi à ajuster les seuils ou les règles. Documenter sa provenance et utiliser un code anonyme. Le contrôle automatique rejette les fichiers de développement même renommés. Il ne prouve pas l’identité physique d’un autre drone et ne repère pas un extrait réencodé.
2. Préparer une feuille vierge avec `python scripts/review_events.py vol.bbl --prepare vierge.json`. Donner une copie à chacun des deux lecteurs. Ils annotent séparément toutes les plages Acro libres, y compris les plages négatives, sans consulter les détections. Conserver la trame d’ancrage, la famille, l’axe, le sens et le régime. Un troisième lecteur arbitre les divergences dans une feuille complète.
3. Examiner l’accord humain à plusieurs tolérances avec `python scripts/review_events.py vol.bbl --agreement A.json B.json --tolerance-us "$TOLERANCE_US"`. Décider de la tolérance en µs et du rappel minimal des arrêts, compris entre 0 exclu et 1 inclus, avant le score. La précision visée de 90 % reste un objectif initial. Les identifiants de relecteurs doivent être distincts.
4. Figer les décisions et les feuilles avant toute exécution du détecteur sur la session réservée. Conserver le plan et son empreinte dans le dossier de campagne sous contrôle de version distinct des journaux. Les variables ci-dessous sont fournies par la campagne. Pour une autre session, ajouter le même `--session` à chaque commande.

```bash
python scripts/qualify_beta.py plan vol.bbl --reviews A.json B.json arbitrage.json \
  --held-out-machine "$MACHINE" --tolerance-us "$TOLERANCE_US" \
  --minimum-recall "$RAPPEL_MIN" --plan plan.json
# Reporter dans PLAN_SHA256 la somme publiée et conservée au moment du gel.
python scripts/qualify_beta.py score vol.bbl --reviews A.json B.json arbitrage.json \
  --plan plan.json --plan-sha256 "$PLAN_SHA256" > score.json
```

Le rapprochement chronologique un à un s’effectue dans une seule plage à famille, axe, sens et régime identiques. La précision divise les appariements par les détections, le rappel par les annotations arbitrées. Un dénominateur nul donne `null`. Les groupes sans annotation ni prédiction n’apparaissent pas dans le score. Publier les effectifs et les intervalles de Wilson à 95 % avec le résultat de chaque machine. Les intervalles sont descriptifs, car des gestes d’un même vol peuvent être corrélés. Une mauvaise couverture impose de recueillir d’autres vols. Les objectifs ne déclenchent aucune activation automatique.

### Paquets autonomes

Le [guide livré](BETA.md) décrit le lancement et les limites. Les deux archives sont assemblées à partir de binaires vérifiés sur 256 trames réelles, avec guide Qt, réimport, navigation et preuves Advisor. Les empreintes des archives et des fichiers extraits ont été contrôlées. L’exécutable Linux extrait a aussi été relancé. Windows a été testé sous Wine. La recette sur Windows natif et la campagne T20 restent ouvertes.

## Parcours pilotes

### Préparation de T20 · 0.9-C

Le [protocole d’essai](parcours-pilotes.md) décrit les quatre tâches, les preuves à signaler, les erreurs à relever et la vérification du redémarrage. Aucune mesure humaine disponible. Les tests automatisés couvrent le guide hors ligne, l’ouverture des exemples, la conservation du lot en cas de dossier incomplet, le signalement dans un dialogue modal, le cas sans preuve, l’erreur d’écriture et la fermeture. La synthèse est vérifiée sur des relevés synthétiques. Le contrôle des exécutables ouvre le guide avant l’import d’un extrait de 256 trames. Le contrôle complémentaire du bouton d’exemple sous Linux avec Qt hors écran et un cache vide a retrouvé 507 783 trames sur A et 602 761 sur B. Les empreintes SHA-256 des deux originaux sont identiques avant et après lecture.

## Navigation et performances

### Recette 0.9-B

1. Sans journal, ouvrir **Accès** avec **F1**. Seuls les drones sont accessibles dans ce menu. Importer deux sessions valides. Vérifier la disponibilité de la comparaison. Une entrée en erreur doit masquer les courbes et le contexte du vol précédent.
2. Dans **Courbes**, cadrer un arrêt, poser deux curseurs et noter le début relatif en secondes et la durée en millisecondes. Vérifier le temps natif au survol et les deux colonnes du CSV. Ouvrir les événements avec **Alt+5**, filtrer par axe, avancer et reculer par **F3** et **Maj+F3**. Passer aux diagnostics puis revenir deux fois avec **Alt+←**. Retrouver le filtre, le zoom et les curseurs.
3. Fermer et réimporter. Vérifier la position, puis alterner dix fois les sessions. Le retour ne doit jamais rouvrir l’onglet du vol précédent. Vérifier l’intégrité des originaux. Les tests Qt contrôlent aussi un rapport de contraste minimal de 4,5 pour le statut, le bouton principal, la sélection de tableau et le bouton de comparaison désactivé.
4. Annuler pendant le décodage. Vérifier le message immédiat, la fin de la tâche et la réactivation des accès. Les quatre parcours complets de T20 avec pilotes relèvent du lot 0.9-C.

### Banc Linux

Depuis la racine, avec les dépendances de bureau installées et quatre cœurs disponibles.

```bash
mkdir -p build/bench-cache
TMPDIR="$PWD/build/bench-cache" QT_QPA_PLATFORM=offscreen taskset -c 0-3 .venv/bin/python scripts/benchmark_desktop.py
```

Le [banc Qt](../scripts/benchmark_desktop.py) utilise un cache applicatif vide pour chaque import. Le cache du système reste actif. Le premier en-tête donne le fichier, le numéro de session et les métadonnées disponibles pendant le décodage. L’accès aux événements inclut le démarrage immédiat de la synthèse, le choix de la cellule de roulis et le rendu de la fenêtre. La comparaison ouvre le premier écart de configuration parmi quatre vols décodés. Les deux séries de 50 actions incluent le rendu hors écran avec Qt. Le P95 correspond à la 48ᵉ mesure triée. Les témoins alternent entre trois gestes déjà chargés autour de l’arrêt AOS Mini de trame 396786.

Relevé de la version `1.0.0b1.dev2` sur Linux 7.3.9 x86-64, Ryzen 9 9950X limité par affinité aux cœurs 0–3, 92 Gio de RAM, cache sur le volume du projet, Python 3.14.11 et Qt 6.12.1. Le plus grand journal est `20250918_aosmini_01.bbl` de 30 461 813 octets.

| Opération | Mesure | Cible |
|---|---:|---:|
| Premier en-tête, grand vol puis lot | 149 ms et 79 ms | < 2 s |
| Événements consultables, grand vol | 9,48 s | < 15 s |
| Premier écart de configuration | 14 ms | < 1 s |
| Pic RSS du processus Qt, import séquentiel des sept journaux en 46,89 s | 286,2 Mio | < 2 Go |
| Zoom et sélection de témoin, P95 | 6,92 ms et 1,31 ms | < 200 ms |
| Annulation après 500 ms de décodage, retour visuel puis arrêt | 4,6 ms et 71 ms | immédiat puis < 2 s |
| CSV de 65 912 puis 659 380 trames, pic Python supplémentaire | 1 365 707 et 1 365 748 octets | indépendant de la durée |

Le CSV est produit par blocs de 4 096 lignes. La mesure par `tracemalloc` commence après chargement des courbes et exclut les allocations natives. Le pic RSS inclut les opérations précédant le lot dans le même processus. Ces résultats portent sur une exécution avec d’autres tâches en cours. La mémoire disponible dépasse les 16 Go de la cible préliminaire. La latence à l’écran sur Windows et le temps de recherche de nouveaux témoins restent à mesurer séparément.

## Tableau de bord

### Recette F17 et T19 · 0.9-A

1. Ouvrir `20250907_aosmini_00.bbl` avec une bibliothèque de test sans exclusions. Le tableau affiche la session, le profil éventuel, la couverture et P/I/D dès la lecture. Le calcul porte sur les périodes Acro libres de la session entière. Le bandeau temporel conserve aussi les passages CHIRP et exclus.
2. En roulis, vérifier P/I/D = 33/52/26 et une erreur RMS de 16,44 °/s sur environ 119,3 s. Sur 64 événements de session, huit arrêts de roulis sont complets. Trois présentent un rebond candidat. Cliquer sur la cellule pour retrouver le premier dans **Événements**, puis ouvrir le témoin. Revenir avec **Alt+←** après fermeture du dialogue.
3. Vérifier 4,36 °/s RMS en roulis entre 20 et 500 Hz. Choisir 20–90 Hz, puis ouvrir le spectre. Les mêmes fenêtres et la même bande sont utilisées. Ouvrir le suivi en tangage et vérifier la ligne sélectionnée. Ouvrir un diagnostic puis le premier contrôle Advisor et vérifier l’axe.
4. Changer de vol en cours de calcul, annuler puis relancer. Les mesures du précédent disparaissent immédiatement. Le test retarde volontairement la première tâche et injecte une publication périmée. Une session sans plage Acro libre conserve ses réglages et explique l’absence des mesures.
5. Ouvrir les deux journaux Betaflight 3.1. Les consignes manquantes empêchent le calcul du suivi. Les contrôles hors périmètre restent identifiés comme insuffisants.

**Interprétation.** Le suivi est pondéré par le temps. Le gyro RMS est la racine de la puissance moyenne des fenêtres de Hann dans la bande, sur le gyro avant filtrage si la paire est exploitable, sinon sur le gyro filtré. La borne supérieure est limitée à Nyquist. Le survol donne le signal, le nombre de fenêtres et les limites disponibles. La bande peut contenir du mouvement commandé. Les valeurs diffèrent de la comparaison multivol qui équilibre les classes de gaz communes. Les compteurs de diagnostics et de contrôles portent sur les entrées visibles. Le premier contrôle à examiner ne constitue pas une direction de réglage.

Le [relevé par axe des neuf journaux](tableau-de-bord.csv) est produit sans masquage ni correction locale. Les compteurs de session sont répétés sur les trois lignes du même vol.

```sh
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_desktop.py -k dashboard
.venv/bin/python scripts/diagnose_dashboard.py > build/dashboard09a.csv
cmp build/dashboard09a.csv doc/tableau-de-bord.csv
```

## Bibliothèque de drones

### Recette T18 du lot 0.8-A

1. Ouvrir **Drones…** sur une copie du répertoire d’une 0.7. La migration sur une copie de l’index du corpus retrouve neuf sessions non vides. Trois AOS Mini et KayouMini indiquent 12 pôles, les deux Flip Mini et Apex 5 en indiquent 14. Les deux autres journaux ne donnent pas de valeur exploitable. Les anciens rapports sans nom de fichier ou numéro de session affichent une empreinte et un décalage jusqu’à la réouverture des journaux. Les hypothèses temporaires de la 0.7 n’étaient pas enregistrées.
2. Créer deux drones de même nom et de même carte. Leurs identifiants doivent différer. Vérifier les suggestions sans affectation automatique. Confirmer deux sessions d’un même fichier sur deux drones distincts. Réouvrir le fichier renommé. Retrouver les deux affectations.
3. Modifier un profil, vérifier que les vols déjà associés conservent leur matériel, puis archiver et restaurer. La dissociation conserve les notes. Une nouvelle confirmation sur un vol déjà affecté demande de remplacer sa copie matérielle.
4. Sur le premier AOS Mini, calculer un spectre, corriger la session de 12 à 14 pôles et rouvrir la carte RPM. Le journal reste à 12. La carte signale la correction et utilise sept paires de pôles. Effacer la correction pour revenir à six. Les tests contrôlent la réutilisation des fenêtres et l’intégrité des conditions d’origine. Un nombre nul, impair ou supérieur à 254 est refusé.
5. Contrôler les filtres de la bibliothèque, l’affichage des sources et la suppression des métadonnées de la photo. Une version SQLite future ou une révision concurrente ne doit écraser aucune décision.

Depuis la 0.8-D, la correction s’applique aussi aux [autres analyses du régime moteur](#gestes-et-corrections-de-session). Conserver `profiles.sqlite` et `annotations.sqlite` lors du nettoyage des caches.

## Comparaison des réglages

### Recette 0.8-B

Dans **Drones…**, sélectionner `20250907_aosmini_00.bbl` puis **Comparer les réglages…**. Pour le vol B, essayer successivement les deux AOS Mini du 18 septembre. Sans association préalable, vérifier que l’identité reste non confirmée. Un profil distinct déclenche un avertissement même si son nom est identique.

| Vol B | Composantes identiques | Modifiées | Indisponibles | Cadence mesurée |
|---|---:|---:|---:|---:|
| `20250918_aosmini_00.bbl` | 84 | 0 | 1 | 2 002,68 Hz |
| `20250918_aosmini_01.bbl` | 78 | 6 | 1 | 2 002,67 Hz |

La référence est à 2 002,45 Hz. La cadence mesurée relève du contexte. Le champ `iterm_limit` manque dans les trois journaux. Les six écarts du second vol concernent les triplets P/I/D du roulis (33/52/26 → 26/42/8) et du tangage (58/98/44 → 46/78/13). Vérifier que le D du roulis affiche −18 et environ −69,23 %. Après inversion, l’écart devient +18 et +225 % avec la nouvelle référence 8.

Une valeur nulle valide permet de calculer la différence absolue. La division par une référence nulle est omise. Les pourcentages configurés sont soustraits en points. Les codes, booléens et états désactivés sont comparés sans soustraction. Pour les valeurs absentes, invalides, ambiguës ou non prises en charge, les deux colonnes conservent leur état, sans écart chiffré.

Entre Betaflight 3.1.x et 2025.12.x, le rapprochement se limite aux valeurs nominales de période de boucle, diviseur PID, taux TPA, fréquences des LPF1 gyro et D, filtre de lacet et fréquences des encoches fixes. Rechercher `dynThrPID` pour retrouver `tpa_rate`. La valeur nominale ne décrit pas la réponse complète du filtre ou la loi de commande. Les gains bruts et les énumérations restent incompatibles entre ces familles. Les anciens paramètres radio scalaires ne sont pas redistribués sur les trois axes.

### Reproduire le relevé

```sh
.venv/bin/python -m pid_tune --cache build/response-audit data/blackbox/chirp/*.bbl good_tune.BBL stock_tune.BFL > build/08b.json
.venv/bin/python scripts/diagnose_configurations.py < build/08b.json > build/reglages.csv
cmp build/reglages.csv doc/comparaison-reglages.csv
```

Le [relevé des 36 paires](comparaison-reglages.csv) porte uniquement sur les réglages issus des en-têtes. Le tableau Qt inclut aussi le contexte et le matériel. Le script recalcule chaque paire dans les deux sens et contrôle les états, les valeurs, le signe des différences absolues et l’échange des empreintes. L’empreinte porte sur les seules composantes comparables de cette paire.

## Comparaison multivol

### Recette T17 · 0.8-C

Ouvrir ensemble les trois AOS Mini et l’Apex 5 du [relevé de référence](comparaison-multivol.csv). Dans **Comparer…**, sélectionner les quatre vols entiers en roulis, de 20 à 500 Hz, avec le premier AOS Mini comme référence. Le profil `acro-multiflight-v1` retient huit classes de gaz communes de 0 à moins de 80 %.

| Journal | Durée utile (s) | Fenêtres | Gyro RMS (°/s) | Écart (dB) | Erreur RMS (°/s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 20250907_aosmini_00.bbl | 118,98 | 946 | 5,10 | 0 | 16,46 |
| 20250918_aosmini_00.bbl | 169,28 | 1 349 | 3,37 | −3,61 | 13,06 |
| 20250918_aosmini_01.bbl | 193,12 | 1 540 | 3,09 | −4,35 | 21,73 |
| 20250907_apex5_00.bbl | 168,02 | 1 339 | 2,58 | −5,92 | 17,74 |

Le troisième vol présente moins d’énergie gyro dans la bande et une erreur de suivi supérieure à la référence. La répartition des gestes et le matériel peuvent différer. Ces écarts seuls ne permettent pas d’attribuer un effet à un réglage. Une classe commune requiert au moins une fenêtre par vol. Vérifier les effectifs par classe avant interprétation.

Entre 5 et 100 Hz, les quatre vols ne partagent aucune fréquence de transfert qualifiée en roulis ou lacet et une seule en tangage. Vérifier le filtre **Fréquences communes** et les refus Wiener pour bande passante insuffisante. Les pics mesurés sont centrés sur le maximum absolu de chaque erreur. Ils peuvent correspondre à des gestes différents.

Changer de référence, retirer le quatrième vol et modifier une seule plage. Vérifier que les autres bornes restent inchangées et que les anciens résultats disparaissent après modification du périmètre. Les tests synthétiques à 1, 2 et 4 kHz contrôlent notamment le temps de montée, les coupures, les plages incompatibles et les écarts relatifs sur référence nulle.

Pour reproduire les 27 lignes de mesures sur deux, trois et quatre vols depuis la racine du dépôt, exécuter

```sh
mkdir -p build
.venv/bin/python scripts/diagnose_multiflight.py > build/multi08c.csv
cmp build/multi08c.csv doc/comparaison-multivol.csv
.venv/bin/pytest -q tests/test_multiflight.py
```

## Gestes et corrections de session

### Recette T06, T17 et T18 · 0.8-D

1. Charger `20250907_aosmini_00.bbl` et `20250918_aosmini_00.bbl` ensemble. Dans **Comparer…**, choisir le premier vol comme référence, le roulis et la plage de 198 à 199 s pour A. Conserver B entier. Cliquer sur **Gestes…**. Le retour de consigne à 198,157899 s correspond à la trame 396786.
2. Sur une bibliothèque de test, confirmer la même machine pour cette recherche et activer **Mode strict**. Avec les valeurs du journal, deux des six arrêts de roulis de B sont admissibles, vers 269,741 et 39,240 s. Les pics plafonnés rendent la durée ambiguë. La sélection des témoins utilise les entrées avant l’arrêt. Les performances après l’arrêt se consultent dans **Comparer A/B…**.
3. Réduire la plage B à [39,239838 s, 39,239839 s[. Seule la trame 78559 est retenue comme ancre. **Ouvrir dans Courbes** retrouve cette trame dans le second vol. Les intervalles sélectionnent les instants de retour et ne tronquent pas les fenêtres de mesure F07.
4. Associer les vols à deux profils homonymes distincts. Vérifier le refus même avec une confirmation manuelle. Associer les deux sessions au même profil pour rétablir la recherche automatique. Une édition du profil ne met pas à jour la copie matérielle des sessions déjà liées.
5. Pour le test uniquement, corriger A de 12 à 14 pôles dans **Drones…**. Le régime moyen avant l’arrêt passe de 79,60 à 68,22 Hz. B reste à 12 pôles. Effacer la correction après vérification. Le journal et ses paramètres Betaflight restent inchangés.

Le test sur corpus contrôle le partage des fenêtres FFT, des télémétries électriques, des paires gyro et des preuves indépendantes du régime moteur. Les tests synthétiques vérifient également le repli sur la copie du profil, le refus d’une échelle eRPM inconnue, la conservation de la comparaison multivol et les révisions Advisor. Une carte Advisor conserve les paramètres observés et indique séparément une correction locale. Un paramètre Betaflight absent reste absent.

```sh
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_desktop.py::test_multiflight_gestures_and_targeted_rpm tests/test_multiflight.py tests/test_profiles.py tests/test_advisor.py
```

## Fiches avant/après

### Recette T25 et T26 · 0.8-E

Dans une bibliothèque de test, importer `20250907_aosmini_00.bbl` et `20250918_aosmini_00.bbl`. Pour reproduire cette recette, les rattacher au même profil de test. Cette hypothèse ne certifie pas l’identité physique des drones du corpus.

1. Dans **Comparer…**, choisir le premier AOS Mini comme référence. Ouvrir **Avant/après…**, sélectionner **Rebond candidat**, roulis, `rollPID.P` et une baisse du pic inverse. Figer A. La référence correspond au passage représentatif de la carte Advisor, sur toute la session Acro libre. Le pilote choisit le sens attendu de la mesure, sans consigne de modification du gain.
2. Choisir le deuxième AOS Mini et évaluer B. Les deux journaux donnent P = 33. Une note indiquant une modification ne change pas cette observation. Le témoin classé premier par F07 associe les trames 460058 et 583605. Sa distance est de 0,10893. Les deux réponses sont complètes sur 250 ms.
3. Vérifier les valeurs ci-dessous. Sélectionner la preuve de B et ouvrir les courbes. Les valeurs de suivi par classes portent sur les fenêtres de la session et les deux premières lignes sur la seule paire d’arrêts.
4. Archiver la fiche, redémarrer, la consulter sans vol ouvert puis la rouvrir. Les anciennes révisions restent consultables. Réimporter A et B et corriger temporairement les pôles de A. La fiche signale A obsolète. Réévaluer A, puis B. Restaurer les pôles de départ. Le premier constat reste inchangé.

| Indicateur en °/s | A | B | B − A |
| --- | ---: | ---: | ---: |
| Pic inverse après l’arrêt | 109,50 | 3,40 | −106,10 |
| Erreur RMS après l’arrêt | 32,22 | 6,60 | −25,61 |
| Erreur RMS sur les plages communes | 16,46 | 13,06 | −3,40 |
| Gyro RMS sur 20–500 Hz | 5,10 | 3,37 | −1,73 |

Les écarts sont calculés avant arrondi. Huit classes de gaz communes couvrent 946 et 1 349 fenêtres. Les cartes de session comptent trois arrêts avec rebond candidat sur huit pour A et zéro sur cinq pour B. Une paire choisie à partir du cas représentatif de A ne permet pas de généraliser aux deux configurations. Ici, aucun changement de P n’est vérifiable.

**Limites.** F07 est réservé aux arrêts complets sur une même machine confirmée. Si aucun témoin n’est retenu, les preuves représentatives de chaque session restent identifiées comme indépendantes. Les autres contrôles comparent leurs preuves représentatives, dont les fréquences ou les gestes peuvent différer. F15 fournit des mesures secondaires sur les classes communes et indique les refus. Les valeurs issues de méthodes ou d’unités incompatibles ne donnent pas de delta. Une valeur manquante reste indéterminée.

Aucune tolérance de mesure n’est qualifiée sur ce corpus. La mention de compromis décrit des variations numériques opposées. Les catégories favorable, défavorable et écart non discernable sont exercées uniquement avec des tolérances synthétiques. Le cas T25 simulé change P de 40 à 35, le pic inverse de 30 à 20 °/s et l’erreur RMS de 8 à 11 °/s. Les tests couvrent aussi les changements multiples, le firmware, les classes disjointes, les exclusions de paires, les écritures concurrentes et le changement de version d’une règle.

```sh
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_checks.py
```

## Annotations et exclusions

### Recette T08

Dans `20250907_aosmini_00.bbl`, ouvrir la première preuve du constat de contrôle en roulis à gaz bas. Dans Événements, exclure cet arrêt avec une note. Le geste reste inspectable et apparaît dans le filtre Exclu. Vérifier le passage de 4/8 à 3/7 dans Diagnostics. Rouvrir le même contenu renommé, retrouver la note, puis rétablir l’état initial. Le compteur revient à 4/8. Une simple note ne change aucun effectif.

Les tests vérifient la révision concurrente, les sessions distinctes, le changement de nom, la restauration, la réassociation explicite après changement de profil et l’actualisation des diagnostics sur un vol réel. Les fiches [de relecture indépendante](annotations/README.md) couvrent toutes les plages Acro libres des sept fichiers récents. Les tests du comparateur utilisent des décisions simulées, dont des plages négatives et des correspondances ambiguës. Aucune précision ni aucun rappel sur annotations humaines ne sont disponibles à ce stade.

## Recherche de gestes témoins

### Périmètre de la 0.7-A

Le profil exploratoire `acro-witness-v1` examine les arrêts de `acro-events-v1`. Il cherche d’abord dans la session courante. L’utilisateur peut sélectionner d’autres sessions ouvertes, puis confirmer qu’il s’agit de la même machine. Changer la sélection annule cette confirmation. Les réglages décodés sont consultables pour chaque paire. Le nom de machine seul ne confirme ni le matériel ni le profil PID.

L’éligibilité est symétrique. Chaque refus est conservé, donc la somme des refus peut dépasser le nombre de paires. Les règles s’appliquent dans les deux sens.

- Utiliser les consignes d’axe `setpoint` en °/s dans les plages Acro libres et les gaz du mélangeur qualifiés. Retenir le même axe, le même sens et le même profil de détection. Écarter les annotations « exclu » et « mal classé ».
- Identifier une session par son empreinte source et son décalage. Ignorer le geste lui-même. Dans la même session, refuser tout recouvrement des vues natives d’inspection, qui vont au maximum de −300 à +500 ms autour de chaque arrêt. Deux intervalles adjacents restent disjoints. Entre sessions, les horloges sont indépendantes.
- Exiger 150 ms de consigne antérieure continue. Intégrer les gaz par trapèzes sur les 150 ms précédant t₀ avec interpolation à gauche. Exiger des valeurs dans [0, 100] et la même classe de gaz. Un minimum ≤ 5 % définit les gaz bas. Au-dessus, une étendue < 10 points indique des gaz maintenus, sinon variables. Cette classe exclut la reprise postérieure à t₀, contrairement au contexte général de l’onglet Événements.
- L’écart de pic est la différence absolue divisée par le plus grand pic. Les limites inclusives sont de 20 %, 30 ms de différence de durée pic-retour et 10 points de gaz moyens. Le mode strict utilise 10 %, 15 ms et 5 points. Un plateau d’au moins 10 ms est signalé sur la paire, car le début de la décélération reste ambigu.
- Aucun gyro, terme PID, contact moteur, rebond ou résultat après arrêt n’intervient dans la recherche. Les sorties sont accessibles après sélection dans Courbes. Un refus reste inspectable, hors décompte des témoins admissibles.

### Recette T06 et T07

Charger ensemble `20250907_aosmini_00.bbl` et `20250918_aosmini_00.bbl`. Dans le premier vol, détecter les événements et sélectionner l’arrêt de roulis à 317,580229 s sur l’horloge du journal, soit 198,157899 s depuis le début (trame 396786). Cliquer sur **Trouver un geste similaire**. Un autre arrêt du premier vol passe les filtres usuels. Ajouter le second vol, vérifier les refus avant confirmation de la machine, puis confirmer et activer le mode strict. Trois candidats restent visibles, dont celui à 39,239838 s dans le second vol (trame 78559).

Les deux pics valent −700 °/s et les deux moyennes de gaz 0 %. Les retours apparents durent 149,800 et 149,804 ms. Les deux pics sont plafonnés. Les 0,004 ms de différence sont inférieures à la période d’échantillonnage. Ne pas interpréter cette proximité comme une mesure précise du geste. Ouvrir le candidat dans Courbes et contrôler le curseur sur la trame 78559. KayouMini ne fournit aucun arrêt et reste navigable.

Reproduire le [relevé des paires et des refus](diagnostic-temoins.csv) avec `python scripts/diagnose_witnesses.py > doc/diagnostic-temoins.csv` dans un environnement du projet sans annotation sur ce cache. Le banc présume la même machine pour les quatre couples de fichiers du prototype, uniquement pour cette comparaison.

| Couple | Admissibles | Strictes | Sans réutilisation | Sans réutilisation strictes |
|---|---:|---:|---:|---:|
| AOS 07/09 et 18/09 vol 00 | 20 | 17 | 7 | 6 |
| AOS 07/09 et 18/09 vol 01 | 34 | 30 | 8 | 7 |
| AOS 18/09 vols 00 et 01 | 46 | 37 | 8 | 7 |
| Flip Mini 07/09 et 08/09 | 15 | 12 | 8 | 6 |
| **Total** | **115** | **96** | **31** | **26** |

Dans chaque session prise séparément, on compte au total 114 paires non ordonnées, dont 95 strictes. Sur les 115 possibilités intervols, 93 ont au moins un pic plafonné. Le banc calcule la taille maximale d’un ensemble de paires sans réutiliser de geste dans chaque couple de vols. Les effectifs correspondent au [prototype](v1-fpvpidlab.md). Cela ne garantit ni les mêmes associations individuelles ni une similitude validée par des pilotes. Le classement 0.7-B traite chaque arrêt indépendamment de ce calcul de cardinalité.

### Classement des témoins en 0.7-B

Le profil expérimental `acro-witness-distance-v1` classe les arrêts qui passent les filtres de la 0.7-A. Les cinq plus petites distances sont visibles, avec le nombre total admissible. L’onglet des refus conserve les raisons par paire. La distance compare les entrées et n’est pas une probabilité de similitude. Les réponses gyro, le rebond et les termes PID ne sont jamais chargés pour le classement.

**Calcul de la distance**

L’origine est le retour au neutre de chaque geste. Les quatre consignes sont interpolées linéairement de −150 à 0 ms inclus, par pas de 1 ms. Chaque segment doit contenir les données natives nécessaires, sans coupure ni valeur manquante. La consigne de l’axe principal est orientée par le sens du geste. Les autres restent signées dans le repère du drone. Le calcul ne décale ni ne dilate les gestes.

On note P le plus grand des deux pics absolus. Les six écarts obligatoires reçoivent le même poids.

| Critère | Écart mesuré | Diviseur |
|---|---|---|
| Pic | Différence absolue des pics | P |
| Forme | RMS des différences entre consignes principales | P |
| Pente | RMS des différences de pente sur toutes les sécantes de 10 ms | P / 0,010 s |
| Deux axes secondaires | Une RMS des différences par axe | P pour chaque axe |
| Gaz | RMS des différences en points | 100 points |

La pente sur 10 ms réduit la sensibilité aux marches de la commande radio. La durée pic-retour reste un filtre d’admissibilité. Elle n’ajoute pas de poids dans la distance. Si le pic est plafonné, l’ambiguïté reste signalée quel que soit le rang.

Deux critères optionnels décrivent les 100 ms **précédant** la grille, de −250 à −150 ms, fin exclue. Pour chacun, l’écart absolu entre les moyennes est divisé par la plus grande des deux moyennes.

- **Régime moteur** — moyenne en Hz mécaniques sur les moteurs et les trames, si les eRPM sont étalonnés, le nombre de pôles connu et le DShot bidirectionnel actif. Un moteur manquant ou une mesure électrique hors de ]0, 1 200 000] tr/min rend ce critère indisponible.
- **Tension par cellule** — moyenne en volts divisée par un nombre de cellules connu. Aucune estimation du nombre de cellules à partir de la tension du pack. Le corpus ne fournit pas les deux entrées qualifiées. Ce chemin est couvert sur données synthétiques.

Un critère optionnel entre dans le calcul uniquement s’il est disponible pour la source et **tous** les candidats admissibles, y compris ceux au-delà des cinq affichés. Sinon, les écarts connus restent visibles hors calcul. Une consigne obligatoire absente empêche le classement. La distance est la moyenne des écarts normalisés retenus. Dans **Détail du classement**, chaque contribution est l’écart normalisé divisé par le nombre de critères retenus. La somme avant arrondi redonne la distance. Les égalités sont départagées par priorité à la session source, puis par empreinte, offset, temps natif et indice de trame.

### Recette du classement

Exécuter `python scripts/diagnose_witness_ranking.py > doc/classement-temoins.csv` dans l’environnement du projet, sur un cache de recette sans exclusion. Le [relevé des rangs](classement-temoins.csv) regroupe les trois vols AOS et les deux Flip Mini selon les couples historiques. Les autres vols sont examinés séparément. Chaque ligne représente une recherche orientée depuis un arrêt. Un candidat peut donc apparaître dans plusieurs listes.

| Sur 102 arrêts | Normal | Strict |
|---|---:|---:|
| Arrêts avec au moins un candidat | 84 | 72 |
| Arrêts avec plus de cinq candidats | 32 | 29 |
| Candidatures admissibles | 458 | 382 |
| Candidatures affichées | 299 | 254 |

Toutes les listes non vides du corpus utilisent le régime moteur. Aucune n’utilise la tension par cellule. Les tests couvrent les égalités, l’inversion A/B à critères identiques, les entrées manquantes, les cadences de 1, 2 et 4 kHz et l’invariance du classement au remplacement du gyro par du bruit. Sur le corpus, un second passage avec les trois voies gyro filtrées remplacées en mémoire par du bruit gaussien a reproduit les 204 lignes du relevé, distances publiées comprises.

Avec les **deux seuls vols AOS** de la recette T06, l’arrêt à 198,158 s a trois candidats en mode strict. Celui à 269,741 s du second vol arrive premier (0,03122), celui à 39,240 s deuxième (0,06279) et celui à 218,289 s du premier vol troisième (0,07102). Avec le troisième AOS, la liste contient cinq candidats et la trame 78559 passe au quatrième rang. Aucun de ces rangs ne constitue un verdict de réglage. La pertinence des poids reste à évaluer sur des gestes relus indépendamment.

### Comparaison des réponses après arrêt

Reprendre les deux vols AOS de T06 en mode strict. À 198,158 s du premier vol, sélectionner le deuxième témoin à 39,240 s du second et ouvrir **Comparer A/B…**. Vérifier que les consignes en pointillés et les gyros en trait plein restent alignés sur leur propre retour au neutre en passant à **Superposer**. Les deux gestes atteignent 250 ms.

| Mesure | A | B | B − A |
|---|---:|---:|---:|
| Rotation résiduelle maximale (°) | 2,935 | 1,645 | −1,290 |
| Erreur RMS (°/s) | 27,851 | 17,303 | −10,548 |

Inverser A/B et vérifier le changement de signe. L’instant du pic inverse reste sans écart car B ne présente pas de pic inverse. Les deux consignes présentent un plateau. Ces observations décrivent cette paire et ne permettent pas d’attribuer les différences aux réglages.

Écarter la paire, rouvrir la recherche et la réintégrer depuis les refus. Vérifier qu’un candidat hors tolérances ouvert manuellement porte la mention « Conditions différentes ». Un axe ou un sens différent bloque les écarts. Une machine non confirmée, des fenêtres recouvrantes ou une exclusion ne peuvent pas être contournées par ce mode.

Avec le cache de qualification du classement sans exclusions, exécuter `.venv/bin/python scripts/diagnose_stop_pairs.py > build/paires.csv` puis `cmp build/paires.csv doc/comparaison-temoins.csv`. Le [relevé de référence](comparaison-temoins.csv) couvre les 299 comparaisons orientées du mode normal. Un même geste peut intervenir plusieurs fois. Les cases vides indiquent les écarts indisponibles.

- 226 comparaisons disposent de 250 ms des deux côtés.
- Une nouvelle consigne limite 73 comparaisons, dont 36 sur A seul, 27 sur B seul et 10 sur les deux. La durée commune minimale est de 76,387 ms.
- Le script vérifie l’inversion de chaque écart disponible. Les tests synthétiques couvrent aussi les cadences différentes et une borne commune située entre deux échantillons juste avant une nouvelle consigne.

### Témoins dans les diagnostics

Dans **Diagnostics**, analyser `20250907_aosmini_00.bbl`. Choisir un constat de contrôle ou d’autorité et parcourir ses passages. Chaque arrêt a son propre nombre de témoins dans la session active, en mode normal. Ouvrir **Gestes témoins…** et vérifier que le premier candidat correspond à l’instant annoncé. Écarter ce candidat puis le réintégrer depuis les refus. Le compteur et le meilleur candidat doivent suivre les deux opérations. Les mesures du constat restent identiques.

Un arrêt sans voisin local permet encore de consulter les refus et d’élargir la recherche aux sessions confirmées. Les preuves spectrales, les inversions et les variations de gaz n’ont pas d’appariement en 0.7-D. Leur bouton est désactivé.

#### Protocole à l’aveugle

Le script reprend les groupes de vols du classement normal. Pour chaque arrêt disposant de cinq témoins visibles, il retient le premier et le cinquième. Il mélange les sources avec la graine 704 puis prend dix sources sans répéter de paire, même en sens inverse. Il mélange à nouveau les vingt paires. Ce protocole teste le classement parmi des gestes déjà admissibles. Il ne mesure ni les faux refus ni la qualité du premier rang quand il y a peu de candidats.

Depuis la racine du dépôt avec l’environnement desktop et un cache de qualification sans exclusions, choisir un dossier de sortie inédit.

```sh
.venv/bin/python scripts/review_witnesses.py --prepare build/lecture-a
```

Donner uniquement `inputs.png` et `review.json` au lecteur. Chaque ligne montre les 150 ms précédant le retour au neutre, A en bleu et B en orange. Comparer le début, la pente et la forme du retour sur l’axe principal, puis les deux autres consignes et les gaz. Renseigner `reviewer` et compléter `ratings` dans l’ordre des lignes.

- `comparable` si les deux profils et les commandes simultanées sont proches.
- `different` en cas de décalage net du retour, de profil différent ou de commande simultanée divergente.
- `uncertain` pour les cas intermédiaires ou ambigus.

Figer la fiche avant dépouillement. Le programme refuse une lecture incomplète ou un échantillon modifié. Répéter avec un second lecteur indépendant avant de discuter les désaccords.

```sh
.venv/bin/python scripts/review_witnesses.py --score build/lecture-a/review.json
.venv/bin/python scripts/review_witnesses.py --score doc/annotations/temoins-07d.json
```

#### Première lecture exploratoire

[Annotations de Codex](annotations/temoins-07d.json) sur la planche anonymisée, sans affichage des réponses gyro, des distances ou des rangs. Cette lecture visuelle par IA ne constitue pas une validation par des pilotes humains.

| Rang révélé après lecture | Comparable | Différent | Incertain |
|---|---:|---:|---:|
| 1 | 4 | 3 | 3 |
| 5 | 2 | 5 | 3 |

Pour une seule source, le premier témoin a été jugé comparable et le cinquième différent. Aucune source ne présente la combinaison inverse. Ces deux décomptes excluent les avis incertains et les égalités. Les 20 paires utilisent 25 gestes distincts. Toutes sont à gaz bas, 12 en tangage et 8 en roulis. Seules 9 comparent deux sessions. Conserver les poids exploratoires et étendre la lecture à des vols inédits et plus variés avant toute calibration.

## Moteur de conseil en ligne de commande

Le profil `acro-advisor-v1` du lot 0.6-E examine les plages Acro libres de chaque session décodée. L’option `--advisor` ajoute `sessions[].advisor` au rapport d’import. La validation est limitée aux en-têtes Betaflight 2025.12.x reconnus par le dictionnaire du projet. Cette compatibilité concerne la lecture des réglages. Aucune direction de réglage n’est qualifiée.

### Recette T21 et T22

Depuis la racine, utiliser un cache de qualification sans exclusions personnelles. L’objectif « conserver » ci-dessous sert uniquement à exercer la règle de préférence du lacet. Sans objectif explicite, cette règle demande la préférence et s’abstient.

```sh
./run.sh --cache build/response-audit --advisor --yaw-objective preserve data/blackbox/chirp/*.bbl good_tune.BBL stock_tune.BFL > build/advisor.json
.venv/bin/python scripts/summarize_advisor.py < build/advisor.json > doc/diagnostic-advisor.csv
```

Le [relevé des 198 cartes](diagnostic-advisor.csv) compte 22 évaluations par session non vide. Sept règles s’exécutent sur trois axes et une sur le lacet uniquement. Les tests vérifient les 237 références de mesure, notamment l’identité du fichier, la trame repérée et l’inclusion dans un segment Acro libre. Plusieurs mesures peuvent pointer vers le même passage.

| Règle révision 1.0 | Cas vérifié | À examiner | Sans écart | Abstentions |
|---|---|---:|---:|---:|
| `notches.rpm` | Piste H1 persistante, rang actif, eRPM et pôles connus. Relief et largeur de la piste principale sur les classes de régime | 21 | 0 | 6 |
| `motors.low` | Contact moteur sur arrêt complet à gaz bas. Durée maximale et marge de l’arrêt correspondant | 11 | 5 | 11 |
| `filters.gyro` | Retard de groupe apparent ≥ 5 ms sur les raies centrales qualifiées de 20 à 90 Hz | 0 | 21 | 6 |
| `filters.attenuation` | Atténuation ≤ 3 dB entre 100 et 400 Hz avec excitation et cohérence suffisantes | 3 | 0 | 24 |
| `pid.stop` | Rebond candidat avec P actif, sur au moins deux arrêts complets du même axe. Pic inverse et erreur RMS du même arrêt | 6 | 8 | 13 |
| `feedforward.attack` | Front avec F actif et non nul. Pic F et erreur moyenne du même front, du neutre ≤ 20 °/s à ≥ 100 °/s en 60 ms au plus | 0 | 0 | 27 |
| `transients.relax` | I-Term Relax actif et reprise retenue par le diagnostic 20–90 Hz. Variation signée de I sur la fenêtre après reprise et puissance gyro | 13 | 0 | 14 |
| `yaw.feel` | Objectif pilote, rates et expo connus. Quantile 95 des intervalles entre changements RC et erreur RMS de suivi sur les paires RC valides | 6 | 0 | 3 |
| **Total** | | **60** | **34** | **104** |

Les seuils de détection suivent les [critères des diagnostics](#diagnostics-en-acro-libre). Les deux règles de filtrage requièrent le LPF2 gyro actif. Le transfert mesuré est celui de l’ensemble de la chaîne. Les trois vérifications d’atténuation ne reposent chacune que sur une raie du lacet. Les pistes H1 indiquent une association avec le régime. Leur présence ne démontre ni panne ni défaut de filtrage. Les six vols à F nul et les deux journaux anciens ne permettent pas d’évaluer l’avance. Sur KayouMini, F est actif mais aucun front ne satisfait le profil. Le cas positif de l’avance et celui du retard élevé sont vérifiés sur signaux synthétiques.

### Lire les cartes

- `review` appelle une vérification exploratoire. Chercher la consigne de contrôle dans `rules[].check` via `rule_id`. Seule l’action `inspect` est possible.
- `no_deviation` signifie que le critère local n’a rencontré aucun cas sur les observations admissibles. Il ne qualifie jamais le réglage global. Ainsi, un retard faible peut coexister avec une atténuation faible.
- `insufficient` donne le motif de refus. Une version inconnue, une version reconnue mais hors périmètre, un champ manquant, une valeur désactivée, une ambiguïté et une couverture insuffisante restent distincts. Une expo nulle est valide. Un poids F nul désactive la vérification sur l’axe.
- `pending` est réservé au moteur tant que les observations ne sont pas prêtes. La CLI synchrone attend la fin des calculs.
- Les effectifs `count/eligible` portent sur la base `basis` indiquée. Pour les reprises, le dénominateur est le nombre de reprises déjà retenues par le diagnostic, le numérateur celles avec I exploitable. Pour le lacet, ce sont les intervalles RC, indépendamment de la disponibilité du suivi. Le taux décrit une couverture ou une fréquence observée, jamais une probabilité de panne.
- Les `evidence_ids` pointent vers les mesures de `evidence`. Chaque référence restaurable désigne un exemple natif. Un quantile ou un transfert agrégé peut s’appuyer sur plusieurs plages. Les limites indiquent le caractère représentatif de la plage ouverte.

Sur le premier AOS Mini, contrôler 3 rebonds candidats sur 8 arrêts complets en roulis. Exclure dans Événements l’arrêt de la preuve retenue puis relancer avec le même cache. Le résultat passe à 2/7. Seules les règles fondées sur les événements annotés utilisent ces exclusions. Les mesures continues et les fronts indépendants du suivi PID conservent leurs propres populations.

### Preuves et contre-exemples du conseil

En 0.7-E, **Diagnostics → Preuves Advisor…** affiche les 22 contrôles de la session. La fenêtre utilise le même moteur que `--advisor` sans objectif de lacet. Pour les six règles hors arrêt, chaque mesure disponible ouvre son passage source. Le champ `not_applicable` indique que la méthode de comparaison des arrêts ne convient pas à ces règles.

Pour `pid.stop` et `motors.low`, `passage_ids` énumère la population complète de la carte. Le premier identifiant correspond à la preuve représentative de `evidence_ids`. Chaque entrée de `passages` donne une référence native, les mesures, le résultat du critère local (`hit`) et les liens `witnesses`. Le statut de la carte porte sur son passage représentatif. Chaque autre passage possède son propre statut.

1. Classer les entrées de la session en mode normal, hors exclusions. Garder les cinq premiers candidats avant toute lecture de leurs résultats pour l’appariement.
2. Exiger une réponse complète de même méthode sur 250 ms. Pour les moteurs, exiger aussi les gaz bas et une marge mesurable. Un candidat retiré conserve sa place vide dans le classement.
3. Marquer `counterexample` uniquement si la source présente le critère et le témoin en est exempt. Pour le rebond, le critère est le pic inverse maintenu sans commande opposée. Pour les moteurs, c’est un contact détecté. Un contre-exemple limite la généralisation du constat sans démontrer sa cause ni modifier la confiance dans une action.

Le statut `no_source` indique l’absence de passage évaluable, `source_unavailable` une identité introuvable, `no_eligible_input` l’absence de geste admissible et `no_qualified_response` l’absence de réponse exploitable parmi les candidats affichables. `matched` indique au moins un lien qualifié.

À partir du JSON de la recette T21, reproduire le [relevé des témoins](temoins-advisor.csv).

```sh
.venv/bin/python scripts/summarize_advisor.py --witnesses < build/advisor.json > build/temoins.csv
cmp build/temoins.csv doc/temoins-advisor.csv
```

| Contrôle | Sources | Avec témoin | Sans entrée comparable | Sans réponse qualifiée | Liens orientés | Dont contre-exemples |
|---|---:|---:|---:|---:|---:|---:|
| Rebond candidat | 83 | 54 | 24 | 5 | 144 | 21 |
| Moteurs à gaz bas | 79 | 54 | 20 | 5 | 144 | 17 |

Ces effectifs se recouvrent. Un arrêt peut intervenir dans les deux règles et servir à plusieurs comparaisons. Les 198 cartes conservent les mêmes résultats que la recette T21.

Sur `20250907_aosmini_00.bbl`, choisir **Rebond candidat → Roulis**. Le passage à 229,751 s a trois témoins, dont un contre-exemple au rang 3 à 232,647 s. Ouvrir les courbes et vérifier les curseurs. Sur le lacet, vérifier le refus de comparaison faute de réponse qualifiée.

- Masquer la carte puis la réafficher depuis **Inclure masqués**. Les mesures, liens et révisions restent identiques.
- Écarter cette paire. Pendant le recalcul, les anciennes preuves deviennent inaccessibles. Le passage conserve deux témoins et la carte reste à 3/8 avec une nouvelle `revision`. Réintégrer la paire depuis les refus.
- Exclure l’arrêt représentatif dans Événements puis rouvrir les preuves. Le taux passe à 2/7 et l’arrêt disparaît aussi des témoins. Relancer la CLI pour actualiser tout export antérieur.

## Diagnostics en Acro libre

Le profil expérimental `acro-diagnostics-v1` de la 0.6-C s’applique aux seuls segments Acro libre de la session. Relancer `python scripts/diagnose_diagnostics.py > doc/diagnostics.csv` dans l’environnement du projet. Le [relevé par axe et famille](diagnostics.csv) conserve les lignes sans résultat. La couverture porte sur la famille entière, le dénominateur de chaque constat se limite à sa règle et à son régime.

### Critères de lecture

- **Contrôle** — Regrouper les symptômes d’un même arrêt. Retenir le rebond du profil 0.6-B ou au moins trois alternances de l’erreur au-delà de ±20 °/s sur au moins 20 ms. Sur réponse complète, relever aussi une stabilisation après 150 ms ou une erreur qui reste au-delà de 20 °/s du même côté sur les 40 dernières ms. Sur les 150 ms précédant l’arrêt, relever un gyro transverse RMS atteignant 20 % du principal si celui-ci atteint 150 °/s RMS et que la consigne secondaire reste dans ±40 °/s. Afficher le RMS d’erreur après arrêt et détailler les composantes dans chaque preuve. Séparer les réponses interrompues. Pour les inversions mesurables, relever un retard de changement de signe supérieur à 50 ms.
- **Autorité** — Compter une fois chaque arrêt avec proximité moteur selon le profil 0.6-B. Rapporter le contact le plus long et accéder aux autres dans Mesures. Un moteur proche de sa borne basse à gaz coupés peut être normal.
- **Filtrage** — Utiliser les paires gyro qualifiées avec au moins huit fenêtres et une cohérence ≥ 0,8. Relever les raies de 100 à 400 Hz atténuées de 3 dB ou moins si la densité d’entrée atteint 0,01 % du maximum et au moins 10⁻¹². Entre 20 et 90 Hz, retenir un retard de groupe apparent ≥ 5 ms sur la pente locale de cinq raies qualifiées. La fenêtre d’entrée la plus énergétique à cette fréquence sert à la navigation. Le transfert porte sur toutes les fenêtres appariées.
- **Mécanique** — Reprendre les pics persistants des cartes 0.4 sur le gyro brut, ou filtré si le brut manque. Chercher les pics fixes selon les gaz et les rangs 1 à 3 selon le régime mécanique si les pôles sont connus. Pour un rang et un axe, conserver les pistes concurrentes, afficher le support de celle qui couvre le plus de classes puis départager par relief. Les raies et les classes voisines sont corrélées.
- **Gaz** — Comparer la puissance gyro 20–90 Hz avant et après la transition sur 250 ms. Le fond est le 75ᵉ percentile sur au moins huit fenêtres disjointes hors des vues des variations, à gaz valides variant de moins de 10 points et consigne de l’axe dans ±40 °/s. Exiger au moins 25 (°/s)² après transition et quatre fois chacune des puissances de référence (avant, fond, consignes avant et après). Distinguer hausses et baisses. Ce fond peut provenir d’autres régimes. L’association reste compatible avec plusieurs causes, dont le propwash.

La sévérité affiche l’amplitude et distingue une seule occurrence de plusieurs, sans échelle de danger calibrée. La confiance reste limitée quand le contexte ou la réponse est incomplet, les gaz sont inconnus, moins de trois raies de filtrage sont retenues, ou l’association est indirecte (mécanique, gaz). Une mesure directe ne valide aucune causalité. Depuis la 0.7-D, les preuves associées à un arrêt proposent des témoins locaux.

### Recette sur les neuf journaux

Les sept journaux récents donnent 84 constats groupés (9 contrôle, 3 filtrage, 43 mécanique, 15 autorité, 14 gaz). Les trois constats de filtrage reposent chacun sur une seule raie du lacet. Sur KayouMini, quatre pistes mécaniques restent consultables malgré l’absence d’arrêt. Les deux anciens journaux ne produisent aucun constat. Ces effectifs servent à détecter des régressions. Le taux de faux positifs reste à mesurer sur des extraits annotés indépendamment.

Sur `20250907_aosmini_00.bbl`, vérifier 14 lignes, dont 4 arrêts sur 8 en roulis à gaz bas pour le contrôle complet. Parcourir les preuves, ouvrir les mesures puis les courbes. Masquer une ligne annotée, inclure les lignes masquées et la réafficher. Sur `20250907_apex5_00.bbl`, ouvrir la raie de filtrage et sa fenêtre source. Les essais synthétiques isolent la nouvelle commande, la réponse transverse, le fond insuffisant, la commande simultanée et la cohérence spectrale.

## Réponse après arrêt et variation de gaz

Le profil `acro-stop-v1` du lot 0.6-B mesure la réponse des événements retenus en 0.6-A. Les mesures sont descriptives. Un rebond candidat ne permet pas à lui seul d’attribuer une cause ou de modifier un PID.

### Arrêt et fin d’observation

Le temps zéro est l’entrée dans la bande neutre. La mesure se termine à 250 ms ou plus tôt à la première frontière du segment, coupure, donnée manquante, fin de session ou nouvelle commande. Une valeur absolue de consigne strictement supérieure à 40 °/s pendant au moins 10 ms confirme une nouvelle commande. La mesure s’arrête rétroactivement au début de cette sortie. On conserve la dernière valeur antérieure sur le dernier pas, sans intégrer le premier échantillon de la commande suivante. À 250 ms, si la borne tombe entre deux trames, on interpole linéairement dans le segment. Aucun prolongement à travers une coupure.

Le graphique montre les signaux avant et après l’arrêt et distingue la plage mesurée. Une mesure partielle décrit uniquement la durée indiquée. Elle ne doit pas être classée avec les observations complètes. La mention « contexte partiel » de la chronologie concerne les 150 ms de part et d’autre du geste, indépendamment de la durée de réponse.

- Intégrer par trapèzes l’excès gyro moins consigne, orienté par le signe initial. Le maximum inclut le zéro initial. Le retour est la baisse maximale après ce sommet. La part au-delà de zéro donne le dépassement intégré. Ces angles décrivent l’écart sur un axe, sans reconstruire l’attitude du drone.
- Mesurer le maximum de vitesse du gyro de sens opposé et la consigne au même instant. Une excursion inverse exige au moins 20 °/s pendant 10 ms. Par précaution, le profil écarte du décompte des rebonds candidats une excursion dont la consigne atteint déjà 20 °/s en sens inverse au pic. Ce contrôle additionnel reste à calibrer. Il ne supprime ni l’événement ni sa mesure.
- Calculer la RMS temporelle de l’erreur sur la même plage. La stabilisation commence après la dernière sortie de ±20 °/s d’erreur, avec 40 ms au minimum dans cette bande jusqu’à la fin de la mesure. En cas d’interruption, une stabilisation déjà observée reste locale à l’horizon affiché.
- Utiliser les commandes moteur normalisées par les bornes `motorOutput` du journal. Repérer les intervalles à 2 % ou moins d’une borne pendant 10 ms ou plus, par moteur et par borne. Deux moteurs sont simultanément proches des bornes si leurs intervalles qualifiés se chevauchent pendant une durée positive. Le minimum instantané peut rester inférieur à 2 % sans atteindre les 10 ms. Une marge inconnue ne vaut pas zéro. Aucune déduction de poussée disponible.

### Gaz et énergie spectrale

Pour chaque axe, comparer deux fenêtres contiguës d’environ 250 ms de part et d’autre du franchissement de 20 points de gaz. Les deux fenêtres sont calculées sur la même grille par `hann-noise-v1` avec retrait de moyenne, pondération de Hann et intégration de la densité de puissance de 20 à 90 Hz. Rapporter séparément la puissance moyenne du gyro filtré et celle de la consigne, en (°/s)². Une cadence incompatible avec Nyquist, une dérive d’horloge, un signal absent ou un contexte trop court empêchent la comparaison. Une hausse n’est pas un diagnostic de propwash.

### Recette T05 et cas temporel T16

Reproduire le [rapport par geste et par axe](diagnostic-reponses.csv) avec `.venv/bin/python scripts/diagnose_stops.py > doc/diagnostic-reponses.csv`. Les tests comparent les trames et les mesures aux sept journaux modernes et contrôlent le cadrage dans Qt.

| Observation | Arrêts complets | Interrompus par une commande |
|---|---:|---:|
| Arrêts | 83 | 19 |
| Excursions inverses ≥ 10 ms | 23 | 5 |
| Rebond candidat après contrôle de la consigne | 23 | 2 |
| Stabilisation dans la plage observée | 77 | 15 |
| Au moins une borne moteur prolongée | 41 | 8 |
| Plusieurs moteurs simultanément | 21 | 5 |

Dans `20250907_aosmini_00.bbl`, le lacet à 319,861193 s illustre la limite du seuil de neutralité. Au pic inverse de 43,4 °/s, la consigne vaut déjà −39,3 °/s. Elle quitte la bande à 137,816 ms. La réponse est partielle et le rebond n’est pas isolé. Les 312 variations de gaz donnent 936 comparaisons sur trois axes. Les 619 hausses de puissance gyro mesurées ne constituent pas un comptage d’anomalies.

Les [tests synthétiques](../tests/test_stop_response.py) vérifient 5° d’excès en 50 ms à 100 °/s, le miroir en sens négatif et l’arrêt du calcul à 70 ms pour quatre cadences. Un même pic de 50 °/s pendant 10 ms est candidat avant la commande et exclu après. Les tests couvrent aussi les seuils de durée, les pas irréguliers, un échantillon manquant, les bornes simultanées et la puissance d’un sinus connu. Les diagnostics complets restent au lot 0.6-C.

## Événements de vol en Acro libre

Le lot 0.6-A couvre la détection F04 et la navigation initiale F03 et F05. Le profil `acro-events-v1` décrit des gestes candidats, y compris ceux dont la réponse est propre. Il ne qualifie pas un rebond. Les fenêtres du suivi PID et leurs règles de regroupement restent inchangées.

### Règles de détection

- Analyser chaque intervalle Acro libre de la session séparément, dans l’ordre des trames. Conserver la grille native et les timestamps en microsecondes. Une coupure, un changement de segment ou une valeur invalide du signal déclencheur interrompt le geste. Un axe absent ne bloque pas les autres. Une horloge invalide bloque la détection.
- **Arrêt.** Ancrer le premier échantillon entrant dans ±40 °/s si la consigne y reste au moins 60 ms. Exiger un pic absolu d’au moins 150 °/s dans les 150 ms précédentes. Retenir le premier maximum et écarter un passage au-delà de 40 °/s de sens contraire depuis ce pic. Espacer les arrêts d’un même axe de 250 ms dans le segment. Signaler une valeur de pic constante pendant au moins 10 ms. Ce plateau peut tronquer la mesure pic-retour.
- **Inversion.** Exiger deux seuils de 150 °/s de signes opposés en 200 ms au plus, sans maintien au neutre de 60 ms. Utiliser le dernier échantillon fort du sens initial et le premier du sens opposé. Ancrer le premier passage par zéro entre eux. Le sens affiché est celui du mouvement initial. Le décalage gyro est signé et reste absent sans franchissement observé. Il n’intervient jamais dans la détection.
- **Gaz.** Ancrer le premier écart de 20 points ou plus depuis un extrême des 200 ms antérieures. Utiliser la dernière occurrence de cet extrême. Fusionner les transitions successives superposées de même sens. La durée totale fusionnée peut dépasser 200 ms. Le signe indique une hausse ou une baisse.
- **Contexte.** Dans les 150 ms de part et d’autre de l’ancre, afficher le minimum et la moyenne temporelle avant le geste. Signaler un contexte tronqué. Le minimum ≤ 5 % définit les gaz bas. Une reprise correspond à une hausse d’au moins 20 points dans les 200 ms après le minimum, dans ce contexte. Les deux indications peuvent coexister. Une étendue inférieure à 10 points hors gaz bas indique des gaz maintenus. Sinon les gaz sont variables. Une donnée absente ou hors plage donne un état inconnu. La commande de gaz seule ne renseigne pas sur l’arrêt des moteurs.
- **Passages.** Regrouper des axes distincts, gaz compris, à 20 ms au plus de la première ancre, sans franchir de frontière de segment. Un second événement du même axe ouvre un nouveau passage. Les numéros restent stables lors du filtrage. Ces seuils de simultanéité, de plateau et de reprise sont des choix initiaux à calibrer.

### Recette T03 et T04

Le [rejeu par fichier](diagnostic-evenements.csv) donne 414 événements en 411 passages, soit 102 arrêts, 312 variations de gaz et aucune inversion. Sur 102 arrêts, 98 atteignent les gaz bas, 9 montrent une reprise et 47 un plateau. Les ensembles se recouvrent. Aucun événement admissible sur `8.bbl`. Ce résultat ne signifie pas que le drone n’a pas manœuvré.

Les [102 ancres historiques](arrets-reference.csv) proviennent de `events(decode(path))` dans [le prototype](arrets_v1.py) avec le décodeur C historique. L’horodatage absolu est le temps de la première trame augmenté du temps relatif de l’arrêt, arrondi à la microseconde. Les 102 triplets fichier, axe et horodatage concordent exactement, sans ajout ni perte. Ce contrôle de continuité ne fournit pas d’annotation humaine indépendante. Les inversions restent à vérifier sur des vols réels.

Reproduire avec `.venv/bin/python scripts/diagnose_events.py > doc/diagnostic-evenements.csv`. La suite `PIDCORE_CORPUS=1 .venv/bin/pytest -q` vérifie les intervalles sources et la navigation Qt. Les [tests synthétiques](../tests/test_events.py) exercent les seuils de 149 et 150 °/s, les maintiens de 59 et 60 ms et le miroir de sens à 1, 2, 4 et 8 kHz. Les mêmes trames écrites par blocs Arrow de 17, 300 et 700 donnent le même arrêt, y compris au raccord exact. Deux segments contigus de part et d’autre de cette ancre ne produisent aucun arrêt.

## Confrontation CHIRP et Acro libre

**Recette T15, T27 et T28 du lot 0.5-E.** Sur sept journaux, trois axes et deux sélections, 16 comparaisons permettent un écart descriptif, dont sept limitées à une seule fréquence. Les 42 lignes du [rapport](diagnostic-confrontation.csv) sont des comparaisons. Les [42 balayages physiques](diagnostic-chirp.csv) forment 21 paires.

### Conditions et calcul

Le profil `acro-chirp-v1` utilise les deux répétitions qualifiées du même axe et de la même session. L’exclusion d’une répétition retire la synthèse. Les courbes individuelles restent consultables. La fenêtre CHIRP montre la dernière analyse Acro calculée, avec sa plage et ses filtres figés. Sans analyse préalable, elle calcule le suivi de toute la session. Une empreinte ou des bornes incompatibles bloquent le rapprochement.

- **Acro libre** reprend les fenêtres du suivi hors CHIRP, hors coupures et après contrôle d’horloge.
- **Acro modéré** conserve parmi elles les fenêtres dont les gaz restent strictement entre 12 et 45 %, les trois consignes sous 400 °/s en valeur absolue et l’écart type de la consigne étudiée au-dessus de 6 °/s. Recalculer les spectres, la cohérence, les quatre votes et le seuil de puissance sur ce sous-ensemble.
- Le graphique affiche aussi les basses fréquences sous 5 Hz. Seules les raies communes de 5 à 100 Hz peuvent contribuer au calcul. Prendre la grille la moins fine et interpoler les parties réelle et imaginaire uniquement entre voisins immédiats qualifiés. Ne jamais prolonger une bande. Écarter les références de module inférieur à 10⁻⁶.
- Le tableau indique les motifs de rejet de chaque voie. Calculer Δ = H Acro / H CHIRP − 1 puis 100 × médiane de |Δ|. La médiane ne représente ni une erreur de réglage ni un indice de stabilité. Un point isolé reste un constat local.
- Exiger un poids F connu et nul et une contribution F enregistrée nulle dans les fenêtres des deux voies. Les mesures de gaz, de régime moyen et de tension brute proviennent de l’union des fenêtres, sans double compte du recouvrement. Pour la référence, les passages ont un poids égal. Un tiret indique un champ indisponible. Une moyenne proche ne garantit pas un régime identique. Les changements de profil en cours de session ne sont pas vérifiables sur ces fichiers.

### Réconciliation avec le banc initial

Avec le décodeur C historique dans le PATH, les deux premières commandes reproduisent les 42 lignes archivées à l’identique. La troisième fonctionne avec le décodeur autonome du projet.

```sh
.venv/bin/python doc/vols_chirp.py > build/ancien.csv
cmp build/ancien.csv doc/vols_chirp.csv
.venv/bin/python scripts/diagnose_confrontation.py > doc/diagnostic-confrontation.csv
```

| Sélection | Ancien banc, raies communes | Même calcul sur Orangebox | 0.5-E, raies communes | Raies utilisées | Écarts disponibles / 21 |
|---|---:|---:|---:|---:|---:|
| Libre | 9 | 9 | 34 | 25 | 9 |
| Modérée | 24 | 24 | 21 | 11 | 7 |

Les colonnes `old_*` reprennent le CSV historique, `replay_*` rejouent son algorithme sur les échantillons Orangebox remis à l’échelle brute. Les totaux masquent des substitutions. Les listes de fréquences arrondies au dixième restent identiques sur 35 lignes sur 42. Les [trames supplémentaires](#résultats-de-laudit-des-neuf-journaux) déplacent les fenêtres. Sur KayouMini en roulis libre, le même calcul passe de 18,31 à 17,87 % avec les 455 trames récupérées. Ces deux chiffres servent uniquement à l’audit.

Le profil 0.5-E conserve les segments Acro éligibles du suivi, sans le retrait forfaitaire d’une seconde à chaque extrémité ni le minimum historique de 5 % de gaz en sélection libre. Il contrôle la dérive à chaque échantillon, borne le CHIRP par sa phase active et applique les masques de puissance et de répétabilité. Ces changements peuvent ajouter ou retirer des raies. Sur KayouMini, F actif interdit les six écarts malgré 19 raies communes. Le prototype de compensation reste hors application.

### Parcours de vérification

Dans **Suivi PID → CHIRP · session…**, sélectionner **Référence répétable de l’axe → CHIRP et vol libre** sans analyse préalable, puis basculer entre **Superposition** et **Détail par fréquence**.

1. Dans `8.bbl`, le roulis libre partage 5,92, 7,89 et 9,86 Hz. Les deux courbes sont visibles. Les colonnes de Δ restent vides car le poids F vaut 80.
2. Dans `20250907_aosmini_00.bbl`, aucune intersection en roulis libre. En tangage libre, deux fréquences donnent 16,09 %. Le passage à la sélection modérée retire la synthèse. Vérifier aussi l’exclusion et la réintégration d’une répétition.
3. Dans `20250907_apex5_00.bbl`, le tangage libre donne huit raies et 4,88 %. En modéré, il reste un point isolé à 7,82 Hz.

### Décision de fin de lot

Les seuils restent inchangés. La récupération de points en vol libre ne justifie pas de relâcher les critères de Wiener ni de publier les [échelons FIR](#identification-causale-fir-et-wiener). Les constats du conseiller sont attachés à la sélection Acro et à l’axe. Ils exposent bandes positives, résolution, seuil de puissance, fenêtres, rejets et refus Wiener. Une cohérence faible ne donne aucune préconisation de coupure. Le conseiller ne reçoit ni correction de F ni échelon FIR.

Les deux anciens journaux restent exclus du suivi faute de consigne. Les sept modernes ne fournissent pas de validation externe indépendante. Une seule machine active F et le corpus documente peu les inversions et les gaz élevés. Avant toute généralisation, il reste à acquérir des vols réservés, vérifier les changements de profil et qualifier les régimes sur plusieurs machines. Ce travail dépend de nouvelles données. La 0.6 peut exploiter les observations qualifiées sans attendre cette extension.

## Identification causale FIR et Wiener

Pour la simulation de nouveaux gains, voir l’[étude de boucle fermée sans CHIRP](identification-boucle-fermee.md) et ses résultats sur les sept journaux modernes.

**Décision T28, lot 0.5-D.** Le FIR reste au banc. Sur 15 couples session–axe évaluables en vol, il prédit mieux le gyro qu’une consigne retardée dans 12 cas. Il crée pourtant un faux dépassement sur les 15 essais de retard pur sans bruit. Aucun chiffre de réponse indicielle de ce banc ne rejoint l’interface ou le conseiller.

### Reproduire les mesures

Depuis la racine du dépôt avec l’environnement du projet, exécuter les deux commandes dans cet ordre.

```sh
.venv/bin/python scripts/diagnose_fir.py > doc/diagnostic-fir.csv
.venv/bin/python scripts/summarize_fir.py > doc/synthese-fir.csv
```

Le [détail](diagnostic-fir.csv) contient 546 essais, soit 21 couples session–axe × 13 conditions × 2 méthodes. Les valeurs sont **brutes**, y compris en cas de refus. Lire les trois champs `*_refusal` avant toute interprétation. La [synthèse](synthese-fir.csv) compte les absences dans les refus et calcule les biais médians uniquement sur les métriques calculables. Une cellule vide ne vaut jamais zéro.

### Profil acro-fir-v1

- Reprendre les 171 événements candidats d’Acro libre des sept logs modernes. Les deux anciens n’ont pas la consigne requise. Les passages CHIRP n’entrent dans aucune partition. Regrouper chronologiquement les contextes qui se chevauchent, y compris par transitivité entre axes. Fusionner les échantillons communs sur chaque axe. Les segments adjacents restent séparés. Écarter les contextes déviant de plus d’un demi-échantillon de la grille régulière.
- Le champ `groups` donne le groupe et les trames natives sous la forme `g@début-fin`, fin exclue. Les indices modulo 4 égaux à 0 ou 1 servent à l’ajustement, 2 au choix des modèles et 3 au test. Garder les fragments d’un groupe dans le même lot. Après fusion, les 167 segments couvrent six journaux. Aucun geste admissible sur les trois axes de `8.bbl` ni sur le lacet de `20250907_apex5_00.bbl` et `20250918_aosmini_01.bbl`. Le lacet de `20250918_aosmini_00.bbl` ne fournit qu’un geste. Ces six couples sur 21 n’ont pas les trois lots. Trois autres ont un seul groupe de test. La séparation ne garantit pas l’indépendance entre machines.
- Conserver les signaux en °/s sans centrage. Écarter les 100 premières millisecondes de chaque segment des équations temporelles et du score pour éviter toute amorce incomplète. Pour le FIR causal, construire les colonnes de retards à partir de la consigne actuelle et passée. Estimer le rang par les valeurs propres de la matrice de Gram dépassant 10⁻⁶ de la plus grande et 10⁻⁹ en absolu. Exiger quatre directions et limiter le nombre de coefficients à 16 fois ce rang. Comparer 32, 64 et 100 ms avec une pénalité sur les différences premières de 10⁻⁵, 10⁻³ ou 10⁻¹ multipliée par la diagonale moyenne de Gram. Un terme diagonal de 10⁻¹⁰ à la même échelle stabilise la résolution.
- Pour Wiener, réutiliser l’inversion régularisée à 10⁻⁵ et 10⁻⁴ du maximum de puissance. Les contextes imposent ici des fenêtres Hann de 512 points à 50 % de recouvrement, plus courtes que dans le suivi complet. Mesurer la fraction d’énergie dans la moitié des retards négatifs avant troncature circulaire. Ce diagnostic inclut le repliement temporel. Seuls les coefficients causaux jusqu’à 100 ms servent à prédire. Ce rejeu compare les estimateurs sur gestes, indépendamment des refus du profil Wiener de production.
- Choisir par erreur RMS de validation, avec poids égal des groupes. Évaluer une seule fois les modèles choisis sur les gestes réservés. Comparer aux consignes instantanée et retardée de 0 à 30 ms, retard également choisi en validation. Rapporter l’écart type des RMS par groupe et la corrélation à retard nul entre résidu et entrée. Celle-ci ne démontre pas la blancheur des résidus.
- Intégrer les coefficients sur 100 ms, avec coefficients nuls après la fin des modèles courts. Réutiliser les seuils de plateau, montée 10–90 % et stabilisation à ±2 %. Comparer les modèles dont la RMS de validation reste sous 1,05 fois celle du modèle considéré plus 0,5 °/s, en incluant au minimum les deux meilleurs de sa famille quand ils existent.
- Exiger deux groupes de test, une erreur inférieure aux deux références, un rang ≥ 8 et deux modèles comparables. Refuser séparément les valeurs absentes ou dont l’étendue dépasse 2 ms pour la montée, 2 points pour le dépassement ou 5 ms pour la stabilisation. La bande d’entrée continue depuis la première raie positive doit atteindre 80 Hz au seuil de 10⁻⁵ du maximum. Pour la montée et le pic, exiger aussi une bande au moins égale à l’inverse de la montée en secondes. Ces critères exploratoires ont été affinés après observation du faux pic. Ils nécessitent une validation externe.

### Rejeu sur systèmes connus

Appliquer aux commandes réelles un retard pur de 3 ms arrondi à la trame, puis deux systèmes du second ordre de fréquence propre 30 Hz avec le même retard et des amortissements de 1 et 0,45. Rejouer chaque système sans perturbation, avec bruit gaussien d’écart type 5 °/s (graine 42), avec sortie écrêtée à ±120 °/s ou avec une coupure centrale de 10 ms. Cette saturation simplifiée ne reproduit pas le mélangeur moteur. Pour l’écrêtage, les écarts sont rapportés au système linéaire initial. Les coupures ne laissent aucune fenêtre Wiener complète. Le FIR conserve 15 prédictions par système dans ce cas.

| Système sans bruit | Méthode | Biais montée (ms) | Biais pic (points) | Biais stabilisation (ms) | Faux pics > 2 points / pics calculés |
|---|---|---:|---:|---:|---:|
| Retard pur | FIR | +1,76 | +7,91 | +8,50 | 15/15 |
| Retard pur | Wiener | +4,96 | +12,27 | +36,46 | 13/13 |
| Critique | FIR | −0,02 | +0,0005 | 0 | 0/15 |
| Critique | Wiener | −5,26 | +13,35 | +36,45 | 8/8 |
| Amorti à 0,45 | FIR | −0,02 | −0,007 | 0 | Pic attendu |
| Amorti à 0,45 | Wiener | +1,05 | +7,81 | +12,48 | Pic attendu |

Sur le retard pur, la RMS médiane du FIR est de seulement 0,074 °/s malgré le faux pic. Les entrées lentes contraignent mal la forme de l’impulsion. Sur le système amorti, un témoin synthétique indépendant à large bande retrouve un dépassement de 20,5 % et passe les trois critères dans les tests automatisés.

### Prédiction du gyro réel

| Modèle | RMS médiane sur 15 couples (°/s) | Meilleur que le retard seul |
|---|---:|---:|
| Consigne instantanée | 74,10 | — |
| Consigne retardée | 27,68 | — |
| FIR | 14,10 | 12/15 |
| Wiener causal tronqué | 87,68 | 1/15 |

Pour les 15 couples mesurables, la bande de consigne continue en apprentissage varie de 50,76 à 66,49 Hz. **Montée, dépassement et stabilisation sont chacun refusés dans 100 % des cas du corpus**, simulations comprises. Aucun faux pic ne passe, mais les vrais pics sont eux aussi masqués. Les refus de dépassement FIR en vol se répartissent entre six partitions incomplètes, trois tests à groupe unique, deux prédictions insuffisantes, neuf plateaux ou seuils incertains et une bande insuffisante. Le premier motif bloquant est conservé. Une qualification utile demande des gestes plus riches et répétés sur d’autres vols, sans ajuster les seuils sur ce même jeu.

## Référence CHIRP et Bode

### Ce que mesure le transfert

Le profil expérimental `bf-chirp-h1-v1` couvre les révisions Betaflight [9d3558c3f](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/flight/pid.c#L1314) et [db7df6e48](https://github.com/betaflight/betaflight/blob/db7df6e48/src/main/flight/pid.c#L1314). Le calcul PID ajoute le CHIRP à la consigne avant l’erreur de vitesse. [Blackbox](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/blackbox/blackbox.c#L1278) enregistre cette consigne et le gyro filtré en °/s. Le [feedforward](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/flight/pid.c#L1396) dépend de la voie radio. La réponse mesurée en boucle fermée inclut donc les actions simultanées du pilote. Elle ne donne ni les marges de stabilité ni une compensation de F.

### Qualification des répétitions

- Partir des passages demandés dans la chronologie. Exiger une révision vérifiée, le debug CHIRP, une horloge exploitable et un passage armé en Acro sans interruption ni défaut de réception. Garder les passages incertains pour inspection.
- Retirer les zéros de début et de fin de `debug[0]`. Le mode peut rester actif après l’excitation. Dérouler la phase en radians après division par 5 000 et vérifier sa progression selon la [loi exponentielle](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/common/chirp.c). Tolérer au plus le plus grand de 3 échantillons ou 0,1 % de la longueur nominale, et de 1 cycle ou 0,2 % du nombre total de cycles pour la phase. Exiger une fréquence finale sous Nyquist. Convertir les fréquences programmées par le rapport cadence mesurée / cadence nominale.
- Vérifier l’axe inféré à l’import par projection de la consigne centrée sur la phase dans la plage 10–60 Hz. Exiger au moins 32 points et un module moyen multiplié par √2 atteignant la moitié de l’écart type, avec un plancher de 10⁻⁶ °/s.
- Estimer H1 par le rapport du spectre croisé consigne–gyro à la densité de puissance de la consigne. Reprendre le fenêtrage Hann, le recouvrement de 50 % et le contrôle de dérive de Welch. Exiger 12 fenêtres, une fréquence parcourue dans une fenêtre retenue, une puissance d’entrée ≥ 10⁻⁵ du maximum avec plancher absolu de 10⁻¹² et une cohérence ≥ 0,80. Le balayage ne visite chaque fréquence qu’une fois. La répétabilité est donc évaluée entre passages distincts. La cohérence seule peut être élevée avec une seule fenêtre dominante.
- Sur la même grille et le même axe, prendre la moyenne complexe à poids égaux des passages inclus et la cohérence minimale. Exiger au moins deux passages disjoints et, pour chaque paire, |H₁ − H₂| / |(H₁ + H₂) / 2| ≤ 15 %. Écarter toute moyenne de paire quasi nulle. L’écart médian affiché inclut les raies communes avant ce dernier filtre de dispersion.

### Lecture des deux vues de Bode

Le vol libre conserve le masque du Welch historique. Chaque voie déroule la phase par bande continue. Le retard apparent vaut l’opposé de la pente locale de phase en fonction de la pulsation, par régression sur cinq raies consécutives. Il comprend la dynamique de la boucle. Les deux raies de chaque bord restent vides.

Le plateau est la médiane des trois premières raies positives en dB, toutes qualifiées, sous 12 Hz ou à 12 Hz et d’étendue ≤ 1,5 dB. Interpoler linéairement en dB et en Hz le premier franchissement descendant à −3 dB sous ce plateau. Distinguer une bande interrompue avec reprise ultérieure et une fin de couverture sans franchissement. Aucun trou n’est comblé.

### Recette T03 et T15 · référence

Reproduire le [tableau par session et par axe](diagnostic-chirp.csv) avec `.venv/bin/python scripts/diagnose_chirp.py > doc/diagnostic-chirp.csv`. Les sept fichiers modernes donnent 42 passages de 39 999 ou 40 000 échantillons, 77 fenêtres par passage et aucun rejet d’horloge. Les 21 paires donnent 908 raies communes, dont 838 répétables et 693 avec retard calculable. Les fréquences sont comptées séparément pour chaque axe et chaque session.

La coupure est mesurable sur 20 paires. Sur `8.bbl` en roulis, la première bande s’arrête à 27,62 Hz et la suivante commence à 35,51 Hz. La coupure reste indéterminée. La cadence mesurée de 2 020,02 Hz explique les durées proches de 19,8 s pour 20 s programmées.

Les tests synthétiques contrôlent le signe du retard, le franchissement interpolé, les trous, les désaccords de phase et les refus. La recette Qt couvre l’exclusion, la réintégration et l’accès à une fenêtre native. Ces seuils restent exploratoires sur ce corpus. La comparaison chiffrée avec le vol libre et la confrontation au banc historique relèvent du lot 0.5-E.

## Gestes candidats en Acro libre

Le profil exploratoire [acro-gestures-v1](../src/pid_tune/analysis/maneuvers.py) complète le suivi PID. Les seuils de détection et d’influence sont à calibrer. Les résultats restent distincts des contributions de la 0.3-C, de la qualification de Welch, des reconstructions de Wiener et des faits du conseiller.

### Sélection temporelle

- Partir des paires admissibles du suivi en Acro libre. Respecter les filtres de la sélection, les valeurs manquantes, les interruptions et les segments. Un filtre appliqué à la consigne avant détection peut retirer le neutre. Pour comparer les sens, préférer le filtre du dialogue.
- Déclencher uniquement sur la consigne. Le neutre exige |consigne| ≤ 20 °/s pendant au moins 50 ms. Un état fort exige au moins 100 °/s dans le même sens pendant 10 ms. Passer du neutre à un état fort ou inversement en 60 ms au plus définit une attaque ou un arrêt. Deux états forts opposés séparés de 120 ms au plus sans neutre stable définissent une inversion. Le changement RMS de consigne par rapport au début de transition doit atteindre 20 °/s.
- Centrer le contexte sur la première trame du nouvel état. La largeur visée vaut la moitié de la fenêtre de Welch, soit 512 trames autour de 2 kHz. Un contexte tronqué peut alimenter les mesures temporelles. Le spectre exige le contexte complet et une dérive maximale d’un demi-échantillon. Fusionner transitivement les contextes qui partagent une trame sur le même axe avant les filtres locaux. Exclure un groupe retire tous ses candidats de cet axe, y compris les autres familles, jusqu’à réintégration ou fermeture.
- Le pic signé concerne la consigne après l’attaque ou l’inversion et avant l’arrêt. L’erreur RMS porte sur le contexte. L’écart de transition est la moyenne temporelle de consigne moins gyro, orientée selon le signe de la variation. L’intégration est trapézoïdale. Pendant les 50 ms de neutre après un arrêt, relever le maximum gyro opposé au sens initial, avec plancher à zéro, et compter les alternances de signe hors de ±5 °/s. Ce comptage ne prouve pas une oscillation entretenue.
- Les gaz et les tr/min mécaniques sont des moyennes du contexte pour les canaux disponibles. Le régime exige une conversion qualifiée et des valeurs valides. La marge est la plus petite distance aux bornes de sortie moteur. Une borne atteinte ne démontre pas une saturation du contrôleur. L’axe est dit isolé si les deux autres consignes restent à 20 °/s ou moins. Les quartiles RMS par classe de gaz décrivent les candidats inclus, sans hypothèse d’indépendance.

### Répétabilité fréquentielle

1. Sur les fenêtres complètes d’une même famille, retirer les moyennes et appliquer Hann. Étudier les raies positives jusqu’à 80 Hz, communes aux indices pairs du Welch initial. La résolution et la sélection changent entre les deux estimations. Les votes historiques sur quatre blocs restent ceux de la sélection d’origine.
2. Moyenne arithmétique des auto et interspectres dans chaque groupe, puis somme sur les groupes. Calculer H = Sxy/Sxx et la cohérence quadratique. Chaque groupe apporte une part w de la puissance d’entrée. L’effectif pondéré vaut 1/Σw². Recalculer H sans chaque groupe et retenir la plus grande variation relative en module complexe, |H sans groupe − H| / |H|.
3. Exiger une puissance d’entrée cumulée au moins égale au maximum de 10⁻¹² en unités FFT et de 10⁻⁵ du pic de la bande, trois groupes spectraux, aucune part au-dessus de 50 %, un effectif pondéré ≥ 2,5, une cohérence ≥ 0,80 et une variation maximale ≤ 15 %. Le premier échec est affiché. Estimer le retard apparent par pente de phase déroulée sur cinq raies consécutives retenues. Une forte répétabilité locale ne valide ni une coupure ni un modèle large bande.

### Recette T12 et T27

Reproduire le [tableau par vol, axe et famille](diagnostic-gestes.csv) depuis la racine. Sans l’option, le diagnostic reproduit toujours les 27 lignes historiques à l’identique.

```sh
.venv/bin/python scripts/diagnose_response.py --maneuvers > build/gestes.csv
```

| Famille | Candidats | Gaz moyens sous 30 % | Borne atteinte | Autre consigne au-dessus de 20 °/s |
|---|---:|---:|---:|---:|
| Attaques | 103 | 103 | 95 | 41 |
| Arrêts | 68 | 67 | 56 | 24 |
| Inversions | 0 | 0 | 0 | 0 |

Ces effectifs comptent des transitions par axe. Une manœuvre peut inclure plusieurs transitions. Six vols modernes contribuent. Aucun candidat sur les portions Acro de `8.bbl` selon ces seuils. Les deux fichiers historiques ne fournissent pas la consigne. Le corpus renseigne très peu les gaz intermédiaires et aucun geste à gaz élevés.

Sur le tangage de `20250907_apex5_00.bbl`, les huit attaques appartiennent à huit groupes. Le diagnostic local retient 13 des 20 raies examinées, dont les cinq également retenues par Welch sur cette grille. Les huit contextes touchent une borne moteur. La comparaison décrit ces conditions et ne justifie pas de préférence générale entre méthodes.

**Faux positifs et limites.** Un pic gyro isolé, une impulsion de consigne de 5 ms ou un retour au neutre de 35 ms ne doivent pas déclencher les transitions correspondantes. Les [tests synthétiques](../tests/test_maneuvers.py) vérifient ces cas, les inversions, le retrait groupé et un retard imposé de 3 ms. Sur quatre attaques de 120, 900, 120 et 120 °/s avec gyro identique à la consigne, le vote historique accepte 18 raies sur 20. Une attaque apporte 94,94 % de la puissance, soit un effectif pondéré de 1,11. Le transfert est exact dans cet exemple, mais sa répétabilité serait surestimée en comptant les quatre gestes à parts égales. Le contrôle par groupe refuse les 20 raies. Les 65 candidats avec commandes secondaires peuvent être pris à tort pour des gestes isolés. Sans annotations indépendantes, les taux de faux positifs et de gestes manqués restent inconnus.

## Couverture du suivi

Le lot 0.5-A sépare la disponibilité du suivi temporel, du transfert de Welch et de l’échelon Wiener. Le compteur Welch exige au moins une fréquence qualifiée par axe. Une raie isolée reste un point. Une bande continue depuis zéro s’arrête à la raie précédant le premier rejet. Une composante continue rejetée laisse cette bande indéfinie, même si d’autres fréquences sont exploitables. Aucun trou n’est interpolé.

La durée du suivi est la somme des intervalles natifs admissibles. La durée de Welch correspond au nombre d’échantillons distincts couverts par ses fenêtres, divisé par la cadence mesurée. La cohérence brute reste visible pour les raies exclues, sauf si moins de deux fenêtres subsistent ou si la puissance d’un canal est nulle. Avec zéro fenêtre, les puissances et les votes sont également absents. Aucune valeur brute ne lève un rejet.

### Recette T09 et T27 · disponibilité

1. Rejouer le [diagnostic](diagnostic-welch-wiener.md) avant puis après modification. Les 27 lignes du [CSV](diagnostic-welch-wiener.csv) sont reproduites à l’identique. Les sept vols modernes donnent 21 transferts partiels et aucun échelon. Les deux journaux historiques signalent la consigne directe absente sur trois axes chacun.
2. Sur le premier AOS Mini, analyser le vol entier, sans filtre utilisateur, puis ouvrir le tangage. Les 417 fenêtres couvrent 108,156 s des 119,264 s de suivi. Les cinq premières raies sont retenues jusqu’à 7,82 Hz. À 9,78 Hz, la cohérence vaut 0,8488 et seulement deux blocs concordent. Vérifier la ligne correspondante avec **Voir les fréquences**.
3. Sur le tangage de l’Apex 5, neuf raies précèdent le premier rejet et deux autres sont admises après le trou. Vérifier leur séparation. Sur le lacet du premier AOS Mini du 18 septembre, une raie reste isolée après le trou.
4. Les [tests du noyau](../tests/test_response.py) contrôlent les intervalles, l’union des fenêtres et les valeurs indéfinies. Les [tests Qt](../tests/test_desktop.py) vérifient la sélection des lignes, l’absence de valeurs périmées après changement d’axe et les motifs des journaux historiques. La répétabilité entre gestes relève de 0.5-B.

## Essai statique

Le lot 0.4-E utilise [static-pt-v1](../src/pid_tune/analysis/trial.py). La référence est un étage actif modélisé. Une copie immuable reçoit le type PT1, PT2 ou PT3 et la coupure entière strictement comprise entre zéro et Nyquist. En 3.1.5, seul le PT1 jusqu’à 255 Hz est proposé. La bande initiale de 80 à 300 Hz sert à l’affichage. Elle ne constitue pas une consigne de réglage.

### Théorie

Le pôle réel p de chaque section doit vérifier 0 < p < 1. Pour n sections et ω = 2πf/Fs, le retard de groupe en échantillons vaut n p (cos ω − p) / (1 − 2p cos ω + p²). Le convertir en ms à la cadence de l’étage. Une valeur négative locale ne signifie pas une anticipation du signal. L’atténuation de bande vaut −10 log₁₀ de la moyenne de |H|² sur 4 096 points médians uniformément répartis. Les deux scénarios utilisent la même bande. Les écarts sont calculés avant arrondi, variante moins référence.

Exemple de vérification sur le premier AOS Mini, LPF 2 D, PT3 à 4 kHz. Passer de 120 à 160 Hz fait passer l’atténuation théorique sur 80–300 Hz de 6,71 à 4,88 dB et le retard à 190 Hz de 0,899 à 0,854 ms. Il s’agit d’une hypothèse sur un étage isolé.

### Rejeu

- Sur les deux révisions modernes vérifiées, gyroUnfilt est admissible pour le gyro avec un diviseur PID de 1. Pour la branche D, gyroADC représente le signal avant les filtres D. Tout étage actif ou incertain entre le canal et l’entrée visée interdit le rejeu. Les unités doivent être en °/s. Le journal doit avoir la cadence nominale de l’étage et une cadence mesurée à moins de 1 % de celle-ci.
- Utiliser tous les modes de la sélection de Courbes. Ne franchir ni interruption ni changement de segment. Écarter les valeurs manquantes, les horodatages non croissants et les écarts cumulés dépassant un demi-échantillon de la grille mesurée sur le bloc complet.
- Appliquer le transfert discret par FFT sur chaque bloc avec prolongement périodique. Exclure en tête une amorce commune de 32 constantes de décroissance du pôle le plus lent des deux variantes, augmentée des amorces des éventuels étages aval et d’une trame pour la différence. Les états d’un bloc ne sont jamais repris sur le suivant.
- Mesurer la puissance résiduelle moyenne sur des fenêtres de Hann d’environ 250 ms, recouvrement 50 %, moyenne retirée. Intégrer les raies dont le centre tombe dans la bande en (°/s)². Si tout le trajet aval est connu, statique et à la même cadence, propager les deux signaux jusqu’à la différence arrière négative multipliée par Fs. Sa puissance en (°/s²)² est une estimation avant gain D, sans effet du gain, de la modulation ou de la boucle fermée. Une chaîne aval inconnue masque uniquement cette estimation.

### Recette T24

Les [tests numériques](../tests/test_trial.py) vérifient les trois ordres sur un sinus de 200 Hz à 4 kHz, la puissance de la dérivée, le retard par différence de phase, l’intégration, l’identité et les refus. Les [tests Qt](../tests/test_desktop.py) passent par une trace Arrow synthétique à pleine cadence, puis par un extrait décimé de `8.bbl`. Vérifier le retour à l’identité, l’effacement d’une bande invalide et l’intégrité du rapport.

Le corpus comporte 17 étages statiques modélisés. Les sept journaux modernes à 2 kHz sont décimés par rapport aux sept étages gyro à 8 kHz et aux sept étages D à 4 kHz. Les trois étages historiques restants n’ont pas d’entrée vérifiée. Le rejeu sur une vraie Blackbox à pleine cadence reste à qualifier.

## Branches gyro et D

Le lot 0.4-D utilise la table `bf-filter-chain-v1`. Une version, un identifiant de révision ou une famille non reconnus conduisent à la liste brute des clés de filtrage identifiées. Une donnée absente, invalide ou ambiguë reste inconnue quand elle est nécessaire. Le code de type 0 désigne un PT1. Une fréquence statique nulle ne désactive pas LPF 1 si le minimum dynamique est positif.

### Ordre vérifié dans les sources Betaflight

| Révision du corpus | Chaîne gyro logicielle | Branche D |
|---|---|---|
| 3.1.5 · 4646f9d | [LPF 1 puis notches 1 et 2](https://github.com/betaflight/betaflight/blob/4646f9d/src/main/sensors/gyro.c#L413-L415) | [Roulis et tangage](https://github.com/betaflight/betaflight/blob/4646f9d/src/main/flight/pid.c#L272-L286) · dérivée de la consigne pondérée moins le gyro, gain D et TPA, notch puis LPF 1 |
| 2025.12.0-beta · 9d3558c3f | [LPF 2 ou moyenne, RPM, notches 1 et 2, LPF 1, notch dynamique](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/sensors/gyro_filter_impl.c#L33-L84) | [Gyro filtré, notch, LPF 1, LPF 2](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/flight/pid.c#L1184-L1197), puis dérivée inversée et gain |
| 2025.12.3-alpha · db7df6e48 | [Même ordre gyro](https://github.com/betaflight/betaflight/blob/db7df6e48/src/main/sensors/gyro_filter_impl.c) | [Même ordre D](https://github.com/betaflight/betaflight/blob/db7df6e48/src/main/flight/pid.c) |

L’activation est celle déduite de l’en-tête. Les options de compilation, l’état instantané de la télémétrie et les corrections internes du firmware ne sont pas observés. Le [filtre RPM](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/flight/rpm_filter.c#L73-L100) requiert DShot bidirectionnel et au moins un poids positif parmi les harmoniques demandées. Les notches, les biquads, le FIR historique et les filtres adaptatifs n’ont pas de courbe dans ce lot.

### Réponse théorique et recette T14

La cadence gyro nominale vaut 10⁶ / looptime en Hz. La cadence PID la divise par pid_process_denom. La [préparation des filtres modernes](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/sensors/gyro_init.c#L239-L251) utilise la première pour LPF 2 gyro, la seconde pour le reste de la chaîne. En 3.1.5 les filtres gyro utilisent la cadence gyro et ceux de D la cadence PID. La précision dépend de l’arrondi de la période enregistrée.

Pour un PT d’ordre n, k = 2π × coupure × correction / cadence et H(z) = [k / (1 + k − z⁻¹)]ⁿ. Les [coefficients Betaflight](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/common/filter.c) correspondent à une correction de 1, 1,553773974 ou 1,961459177. La courbe s’arrête à quatre fois la coupure ou à Nyquist si cette limite est inférieure. Le [test numérique](../tests/test_chain.py) compare le transfert complexe à la FFT de 1 024 échantillons de réponse impulsionnelle obtenus par récurrence à 4 et 8 kHz, avec une tolérance absolue de 10⁻⁸.

Sur les neuf fichiers, contrôler six configurations modernes de la première révision, une de la seconde et deux historiques. Sur le premier AOS Mini, LPF 2 gyro est un PT1 à 800 Hz échantillonné à 8 kHz et LPF 2 D un PT3 à 120 Hz échantillonné à 4 kHz. Sur `8.bbl`, LPF 1 gyro est désactivé malgré le maximum de 550 Hz et LPF 1 D est dynamique entre 90 et 180 Hz. La mesure avant/après reste globale. L’essai de variantes relève du lot 0.4-E.

## Gyro avant et après filtrage

Le lot 0.4-C mesure la chaîne entre `gyroUnfilt[i]` et `gyroADC[i]` en °/s sur le même axe et les mêmes trames. La méthode `gyro-pair-h1-v1` reprend la sélection du spectrogramme, tous modes confondus. Chaque fenêtre conserve son horodatage natif et ses contrôles de continuité. Un échantillon manquant dans l’un des signaux exclut la fenêtre des deux moyennes. Aucun décalage temporel n’est corrigé artificiellement.

### Calcul et limites

- Après retrait de la moyenne et pondération par Hann, calculer les FFT X avant et Y après. Moyenner en unités linéaires les densités unilatérales Sxx, Syy et Sxy, avec le produit conjugué de X par Y. Le rapport énergétique 10 log₁₀(Sxx/Syy) reste disponible quand les deux densités sont positives.
- Le transfert H1 vaut Sxy/Sxx. L’atténuation vaut −20 log₁₀|H1| en dB. La cohérence vaut |Sxy|²/(Sxx Syy). Une atténuation positive indique une réduction. Les deux grandeurs en dB peuvent diverger en présence de composantes incohérentes.
- Seuils exploratoires du transfert : au moins huit fenêtres communes, cohérence ≥ 0,80 et chaque densité au moins égale au maximum de 10⁻¹² et de 10⁻⁸ fois son propre pic spectral. Exclure le continu et Nyquist. Les fenêtres se chevauchent de moitié et ne constituent pas huit essais indépendants.
- Dérouler la phase séparément sur chaque bande contiguë qualifiée. Le retard en ms est −1 000 fois la pente des moindres carrés de la phase en radians en fonction de 2πf. La régression est centrée sur cinq raies consécutives, deux de chaque côté. Aux bords et autour des trous la mesure est masquée. Les bornes exactes figurent dans la vue. Un retard apparent peut varier avec les conditions de vol et la décimation.
- Les traits pointillés représentent les fréquences configurées des LPF, des notches statiques et le minimum RPM. Les zones colorées indiquent les étendues configurées du LPF1 dynamique et du notch dynamique lorsqu’elles sont connues et actives. Une configuration inconnue ne donne aucun repère. Aucune mesure n’est attribuée à un étage isolé.

### Recette T14

Les [tests numériques](../tests/test_filtering.py) appliquent un FIR symétrique de coefficients 0,25 / 0,50 / 0,25 précédé de deux échantillons de retard. Le module théorique est cos²(πf/Fs) et le retard total vaut trois échantillons. À 1, 2 et 4 kHz, le contrôle entre 20 Hz et 35 % de la cadence impose un écart inférieur à 0,12 dB et 0,12 ms. Les autres cas couvrent les valeurs absentes, les signaux indépendants ou silencieux, une fenêtre unique, le passage de phase à ±π, les interruptions de bande et un firmware inconnu.

Sur les sept vols modernes entiers, les 21 paires conservent toutes les fenêtres du gyro filtré. Les densités Syy concordent avec les moyennes du spectrogramme initial. Les deux journaux historiques ne fournissent pas la paire qualifiée. Les chiffres ci-dessous décrivent les vols du dépôt et ne constituent pas des objectifs de réglage.

| Vol | Fenêtres communes | Raies H1 / retard en roulis | Retard près de 40 Hz, roulis / tangage / lacet (ms) |
|---|---:|---:|---|
| 20250907_aosmini_00 | 2 013 | 25 / 21 | 1,303 / 1,326 / 1,963 |
| 20250907_apex5_00 | 2 363 | 24 / 20 | 1,451 / 1,431 / 2,092 |
| 20250907_flipmini_00 | 1 953 | 25 / 21 | 1,566 / 1,405 / 2,122 |
| 20250908_flipmini_00 | 2 258 | 26 / 22 | 1,374 / 1,460 / 1,921 |
| 20250918_aosmini_00 | 2 392 | 24 / 20 | 1,633 / 1,621 / 1,931 |
| 20250918_aosmini_01 | 2 618 | 23 / 19 | 1,483 / 1,733 / 2,016 |
| 8.bbl | 1 607 | 27 / 15 | 1,549 / 1,658 / 1,792 |

Sur le premier AOS Mini en roulis, sélectionner la raie 10 à 40,049 Hz. Vérifier la cohérence de 0,9962, l’atténuation de 0,05845 dB et la régression sur 32,04–48,06 Hz. À 200 Hz, le transfert est masqué et le rapport de puissance reste consultable.

## Cartes de régime et pics persistants

Le lot 0.4-B réutilise les fenêtres de la [0.4-A](#spectres-et-puissance-locale). Tous les modes sont inclus dans la sélection. Les résultats décrivent les associations observées sur un signal, un axe et un moteur choisis.

### Conversion et couverture

- Utiliser la moyenne des gaz du mélangeur `setpoint[3]` si chaque valeur est comprise entre 0 et 100 %. Les 40 classes ont une largeur de 2,5 points. Aucune conversion des gaz en régime.
- Pour la famille 2025.12.x, le champ `eRPM[i]` qualifié en centaines de tours électriques par minute est multiplié par 100. Une échelle inconnue ou un DShot bidirectionnel explicitement désactivé exclut la conversion. Chaque échantillon de la fenêtre doit être strictement positif et inférieur ou égal à 1 200 000 eRPM. Ce plafond exploratoire sert à écarter des valeurs aberrantes. Une fenêtre rejetée pour un moteur ne disqualifie pas les autres.
- Avec P pôles, le régime mécanique vaut eRPM / (P/2) et H1 vaut ce régime divisé par 60 en Hz. Sur la carte RPM, une correction explicite de session prime sur le journal. À défaut de valeur dans le journal, utiliser la copie du profil confirmé puis, si nécessaire, une valeur temporaire paire de 2 à 254. Sans valeur, seules les données électriques et les gaz restent accessibles selon leur disponibilité.
- Classes de 1 000 tr/min ou 5 000 eRPM, élargies par multiples entiers pour ne pas dépasser 60 classes. Borne inférieure incluse, supérieure exclue sauf pour la dernière classe. La PSD par raie est la moyenne linéaire des fenêtres de la classe, convertie en dB pour le rendu. Le gris signale l’absence de fenêtres. Les zéros mesurés restent au plancher coloré.
- H1, H2 et H3 sont tracées à partir de la rotation moyenne mesurée pour chaque classe, sans relier les lacunes ni replier les valeurs au-delà de Nyquist. Sur la carte de gaz, la population de rotation peut être plus petite que celle de la PSD. Les deux effectifs sont indiqués dans la cellule.

### Détection exploratoire

Pour chaque maximum local, estimer le fond par la médiane des raies distantes de 6 à 15 pas de chaque côté. Exclure les 15 premières et dernières raies. Retenir un relief de 6 dB ou plus, dans au moins quatre classes et la moitié des classes admissibles. Une classe compte une fois, quel que soit son nombre de fenêtres. Ces effectifs ne sont pas des répétitions indépendantes.

Un candidat fixe peut varier de ±1 raie autour d’un centre commun. La recherche d’une association à H1, H2 ou H3 est réservée à la carte mécanique. Tolérance de deux raies ou 4 % de la fréquence attendue, selon la plus grande valeur. Le rang attendu doit parcourir au moins six pas et le pic observé au moins quatre. Les classes où ce rang sort de la bande testable sont exclues du dénominateur.

Le tableau donne les médianes de largeur à mi-puissance, de densité, de relief et d’amplitude. Pour chaque classe, l’amplitude correspond à la moyenne quadratique des amplitudes crête corrigées de Hann sur la raie détectée. Une raie mobile pendant une fenêtre peut s’étaler. Un candidat fixe justifie éventuellement une inspection mécanique. Une proximité harmonique ne permet pas d’isoler un moteur fautif.

### Recette T13

Les [tests numériques](../tests/test_regimes.py) confrontent une rampe de 110 à 310 Hz à sa deuxième harmonique et une raie fixe de 720 Hz. Un sinus de crête 7 à 180 Hz vérifie séparément l’amplitude. Les tests couvrent les moteurs non consécutifs, les fenêtres vides ou de puissance nulle, les données manquantes, l’échelle inconnue, Nyquist et le retrait des pôles. Le test Qt vérifie la désactivation du mode mécanique et l’ouverture de la fenêtre native avec son champ moteur.

Sur les sept vols modernes entiers, en roulis avant filtrage, toutes les fenêtres spectrales disposent de télémétrie admissible pour les quatre moteurs. Les seuils ont été ajustés sur ces mêmes vols. Il s’agit d’une recette de reproductibilité, sans validation indépendante de la classification.

| Vol | Pôles | Fenêtres | Classes proches H1 / admissibles, moteur 1 | Moteurs avec candidat H1 |
|---|---:|---:|---:|---|
| 20250907_aosmini_00 | 12 | 2 013 | 20 / 33 | 1, 3 |
| 20250907_apex5_00 | 14 | 2 363 | 15 / 25 | 1, 3 |
| 20250907_flipmini_00 | 14 | 1 953 | 17 / 31 | 1, 3 |
| 20250908_flipmini_00 | 14 | 2 258 | 22 / 31 | 1, 3 |
| 20250918_aosmini_00 | 12 | 2 392 | 22 / 32 | 1, 2, 3 |
| 20250918_aosmini_01 | 12 | 2 618 | 16 / 31 | 1, 3 |
| 8.bbl | 12 | 1 607 | 11 / 12 | 1, 2, 3, 4 |

Sur le premier AOS Mini, moteur 1, la raie proche de H1 parcourt 124,2 à 596,7 Hz. Une autre composante entre 204,2 et 212,3 Hz reste présente dans 21 des 35 classes occupées. Les origines de ces deux observations restent à vérifier.

## Spectres et puissance locale

Le lot 0.4-A utilise la méthode `hann-noise-v1`. Les valeurs sont exprimées dans l’unité du canal, par exemple °/s pour le gyro ou unités brutes du contrôleur pour D. La sélection inclut tous les modes. Les moyennes sur vol entier incluent donc aussi les manœuvres, les passages au sol et les balayages CHIRP enregistrés.

- La cadence mesurée Fs fixe le pas H = arrondi(Fs/8) et la taille N = 2H, soit environ 250 ms avec 50 % de recouvrement. Les débuts sont ancrés à chaque frontière de segment ou interruption. Seules les fenêtres entières dans la sélection sont candidates. Une sélection de 250 ms peut donc être trop courte si ses bornes tombent entre deux pas.
- Rejeter les valeurs manquantes, l’horloge non croissante ou un décalage temporel cumulé supérieur à un demi-échantillon par rapport à la grille idéale de la fenêtre. Aucune interpolation. Les fenêtres voisines ne constituent pas des répétitions indépendantes.
- Retirer la moyenne de chaque fenêtre avant multiplication par Hann symétrique w. Pour la FFT réelle X ainsi obtenue, le facteur c vaut 1 à zéro et Nyquist, 2 ailleurs. L’amplitude crête est c|X| / somme(w). La densité est c|X|² / (Fs × somme(w²)). L’amplitude est étalonnée sur une sinusoïde centrée sur une raie intérieure. Une fréquence entre raies disperse sa puissance.
- Le pas fréquentiel vaut Fs/N. La puissance locale est la somme des densités dont les centres de raies appartiennent à la bande fermée, multipliée par ce pas. Sa racine donne la RMS de bande. Une borne supérieure au-delà de Nyquist ou une bande sans raie rend le calcul indisponible. Le canal calculé maintient chaque valeur sur la moitié centrale de la fenêtre et laisse les zones non couvertes vides.
- La densité moyenne est convertie après moyenne linéaire en 10 log₁₀ par rapport à une unité de signal au carré par Hz, avec plancher visuel à −120 dB. La carte borne les couleurs sur 90 dB au plus, avec plafond d’après le percentile 99,9 arrondi à la dizaine supérieure. Le gris est réservé aux lacunes. La lecture numérique reste linéaire et indépendante de la palette.

### Recette spectrale

Les [tests numériques](../tests/test_noise.py) utilisent à 1, 2, 4 et 8 kHz des sinus de crêtes 6 et 2 à 40 et 200 Hz, avec décalage constant. Les puissances attendues sont 18 dans la bande 20–90 Hz et 20 au total. Le contrôle de Nyquist utilise une alternance ±3 de puissance 9. Une rampe de 260 à 560 Hz coexiste avec une raie fixe de 180 Hz. L’intégrale de la densité est confrontée à la puissance temporelle pondérée de chaque fenêtre.

Résultats sur le gyro filtré du roulis, vol entier. Aucun rejet pour valeur manquante sur ces neuf sessions. Le test Qt sur le premier AOS Mini vérifie la sélection, la bande 20–120 Hz et la restitution de sa valeur dans les courbes.

| Vol | N | Fenêtres retenues | Rejets horloge | Puissance moyenne 20–90 Hz (°/s)² |
|---|---:|---:|---:|---:|
| 20250907_aosmini_00 | 500 | 2 013 | 0 | 7,926 |
| 20250907_apex5_00 | 500 | 2 363 | 0 | 6,666 |
| 20250907_flipmini_00 | 500 | 1 953 | 0 | 5,619 |
| 20250908_flipmini_00 | 500 | 2 258 | 0 | 4,954 |
| 20250918_aosmini_00 | 500 | 2 392 | 0 | 4,776 |
| 20250918_aosmini_01 | 500 | 2 618 | 0 | 8,375 |
| 8.bbl | 506 | 1 607 | 0 | 7,353 |
| good_tune.BBL | 246 | 984 | 269 | 31,206 |
| stock_tune.BFL | 1 862 | 0 | 90 | indisponible |

## Mesures pour le Tuning Advisor

Le lot 0.3-E prépare les entrées F18 sur la sélection courante en Acro libre. Tous les chiffres reposent sur les trames natives admises par le suivi. L’affichage donne les effectifs séparément pour chaque ligne. Les paires de trames ne sont pas assimilées à des gestes indépendants.

| Cible | Mesure principale | Contrepartie | Axes avec les deux valeurs sur 21 |
|---|---|---|---:|
| P | Erreur RMS pondérée par durée | Rebond médian après arrêt | 15 |
| I | Médiane des variations absolues de I pendant une erreur persistante | Médiane de l’écart absolu à la valeur de départ 100 ms après l’épisode | 21 |
| D | Médiane des pics absolus de D pendant les arrêts | Puissance moyenne de D entre 100 et 400 Hz | 15 |
| F | Médiane des pics absolus de F à l’attaque | Médiane des valeurs absolues des erreurs moyennes signées à l’attaque | 16 |
| Radio | P95 des intervalles entre variations de commande RC | Erreur RMS pondérée sur les paires RC valides | 18 |

Les effectifs viennent des sept journaux modernes entiers sans filtre, à raison de trois axes par journal. Les deux anciens sans consigne restent exclus. Les gestes suivent les [critères de la 0.3-C](#contributions-et-couplage). Un retour de I sans suivi continu à +100 ms est exclu de la seule contrepartie. Les fenêtres de puissance D sont comptées avant et après contrôle de l’horloge. La RMS du terme est affichée séparément. Les données moteur et la répétabilité restent à confronter avant toute décision.

Les 16 cas mesurables pour F ont un signal nul et un poids configuré à zéro. Sur `8.bbl`, F est actif mais les attaques admissibles manquent, de même que les champs RC et RSSI. Le corpus ne valide donc aucune direction de réglage.

**Radio.** Une variation est datée à la seconde trame d’une paire finie où la commande change. Deux variations consécutives forment un intervalle candidat. Toute coupure, donnée absente ou exclusion entre elles l’invalide. La plage consultable inclut la trame précédant la première variation. La médiane et le P95 utilisent une interpolation linéaire. Les gestes, la quantification et le lissage modifient ces durées. Elles ne donnent ni la cadence des paquets ni un taux de perte. Le RSSI minimal est brut, sans seuil de qualité. Les indicateurs RX disponibles participent déjà à l’exclusion des états non sûrs en amont.

**Recette.** Sur `20250907_aosmini_00.bbl` en roulis, vérifier sept arrêts, un pic D absolu médian de 67 unités brutes, 473 fenêtres de bruit et un rebond médian de 7,2 °/s. Pour la radio, 4 849 des 4 851 intervalles sont retenus, avec une médiane de 6,992 ms et un P95 de 66,4434 ms. Pour les médianes et le P95, l’interface sélectionne la première observation la plus proche de la valeur agrégée. Toutes les plages restent consultables.

Les [tests numériques](../tests/test_evidence.py) couvrent le zéro, les champs absents, le retour I incomplet, la dérive temporelle, les coupures et les commandes constantes. La recette sur corpus vérifie les plages et les effectifs. Les tests Qt ouvrent les trames du terme sélectionné.

## Superposition des analyses PID

Le lot 0.3-D compare les trois axes sur la sélection courante ou un axe de deux analyses d’une seule session. Les filtres conditionnent tous les résultats. Les mesures de deux sélections peuvent partager des trames et ne constituent pas nécessairement des répétitions indépendantes.

- **Pics mesurés** — Chaque source conserve les consignes et gyros natifs sur ±100 ms autour du premier maximum absolu de l’erreur, tronqués à la première paire invalide de chaque côté. Le temps zéro est propre à chaque série. Aucune déformation temporelle. Le tableau donne l’instant absolu, la durée retenue et la RMS d’erreur sur toute la sélection filtrée. Le bouton de navigation ouvre l’extrait et marque le pic.
- **Transfert de Welch** — Chaque source conserve toutes ses fréquences qualifiées. Le tracé est interrompu aux fréquences refusées et aux sauts de phase de plus de 180°. La comparaison A/B indique la racine de la moyenne des carrés de |H_B − H_A|, sans unité, sur au moins deux fréquences exactement communes, composante continue comprise si qualifiée. Une seule fréquence est identifiée sans synthèse numérique. Une intersection vide ne produit aucun écart. Cet indicateur descriptif dépend des fréquences communes et ne mesure aucune marge de stabilité.
- **Échelons reconstruits** — Chaque reconstruction qualifiée garde sa cadence, sa référence unitaire et son enveloppe min–max sur quatre blocs temporels. Une reconstruction refusée reste absente même si une autre est disponible. La dispersion entre manœuvres reste à valider ultérieurement.

### Recette de comparaison

Choisir le vol entier sans filtre pour A puis limiter B à 30–60 % de gaz du mélangeur. Les nombres de fréquences incluent la composante continue si retenue.

| Vol | Fréquences communes aux trois axes de A | Fenêtres B en roulis | Fréquences A/B communes en roulis, tangage, lacet |
|---|---:|---:|---|
| 20250907_aosmini_00 | 2 | 41 | 1, 2, 2 |
| 20250907_apex5_00 | 3 | 119 | 2, 2, 3 |
| 20250907_flipmini_00 | 3 | 95 | 2, 2, 2 |
| 20250908_flipmini_00 | 2 | 123 | 2, 2, 2 |
| 20250918_aosmini_00 | 3 | 18 | 1, 2, 1 |
| 20250918_aosmini_01 | 3 | 16 | 2, 1, 2 |
| 8.bbl | 6 | 3 | 0, 0, 0 |

Sur le premier AOS Mini, le roulis passe de 417 à 41 fenêtres. Les pics de A et B se situent à 315,137476 et 349,414130 s. La variation de RMS de 16,44 à 8,62 °/s reflète deux sélections différentes du même réglage. Elle ne démontre aucune amélioration de celui-ci.

Les tests vérifient la fidélité aux colonnes Arrow, les coupures, les grilles disjointes, la phase complexe et la navigation Qt. Les échelons superposés sont testés sur système synthétique, les sept vols entiers restant insuffisamment excités.

## Contributions et couplage

Le lot 0.3-C utilise la méthode exploratoire `acro-contributions-v1`. Les paires sont celles du suivi en Acro libre après filtrage. Une interruption, un changement de segment ou une exclusion termine la plage. Les trames sont numérotées à partir de zéro. Les tableaux affichent les deux extrémités incluses.

- **P/I/D/F** — Durée et RMS par intégration trapézoïdale du carré sur paires finies, pic signé de plus grande amplitude. Un terme absent ou sans paire exploitable ne vaut pas zéro. Un signal nul sur la sélection ne prouve pas sa désactivation. Le poids F de l’en-tête est affiché séparément.
- **Attaques et arrêts** — Transition en 60 ms maximum entre la dernière consigne au neutre (amplitude ≤ 20 °/s) et la première commande forte (≥ 100 °/s), ou inversement. Variation signée, erreur moyenne pondérée et pic signé de F ou de D sur la transition. Un arrêt exige 50 ms de neutre supplémentaires. Le rebond mesure le maximum de vitesse gyro dans le sens opposé à la commande initiale pendant ce suivi, avec plancher à zéro. Comparer des gestes de sens, durée et amplitude proches.
- **D** — Fraction de durée où D en fin de paire est opposé à la variation non nulle du gyro. La puissance moyenne entre 100 et 400 Hz est calculée sur fenêtres de 250 ms disjointes, centrées par retrait de moyenne puis pondérées par Hann. Spectre unilatéral normalisé par la taille et la somme des carrés de la fenêtre. Cadence supérieure à 800 Hz et écart à l’horloge idéale ≤ 0,5 échantillon. Le décalage des filtres peut modifier l’opposition observée.
- **I** — Une erreur de même signe d’au moins 5 °/s pendant au moins 50 ms définit un épisode. Mesurer I en fin d’épisode puis 100 ms après, relativement au début. Le second écart reste absent si la plage continue est trop courte. Le dictionnaire v2 accepte uniquement une limite `iterm_limit` entière strictement positive. Les deux extrémités doivent être à au moins 95 % de cette limite en valeur absolue pour compter la durée. Aucune déduction à partir de la limite de somme PID ou du paramètre de windup.
- **Couplage** — Les trois axes sont requis. Une commande principale d’amplitude ≥ 100 °/s et les deux consignes secondaires chacune ≤ 20 % de cette amplitude doivent coexister pendant au moins 50 ms. Calculer par axe secondaire les RMS de consigne et de gyro et le rapport des RMS gyro secondaire/principal. Masquer le rapport sous 50 °/s de RMS gyro principal. Une commande simultanée trop forte exclut les deux axes secondaires. Deux lignes issues du même intervalle correspondent à un seul mouvement. Ces associations ne prouvent aucun couplage mécanique.

### Vérifications du lot 0.3-C

Les [tests numériques](../tests/test_contributions.py) couvrent notamment les signes inversés, une sinusoïde à 200 Hz en présence de 40 Hz, les lacunes, la limite I explicite, le retour de I, les commandes simultanées et le dénominateur faible. Le test Qt contrôle la navigation vers les trames de l’observation.

Sur les sept vols modernes, les trois axes cumulés donnent 103 attaques, 68 arrêts, 1 506 épisodes d’erreur persistante et 148 intervalles de commande dominante (296 réponses secondaires). Les épisodes de différentes catégories peuvent se chevaucher. Ces effectifs servent à reproduire le calcul, sans constituer une annotation indépendante des manœuvres.

Sur les sept vols modernes entiers sans filtre, les six journaux datés ont F nul avec poids nul. Sur `8.bbl`, F est actif sur les trois axes, D est absent en lacet et aucune attaque ne satisfait les seuils. Ce corpus ne permet donc pas de comparer les attaques avec et sans F actif. Aucun de ces journaux ne fournit la limite I. Les deux journaux historiques sans consigne restent exclus. Les seuils sont des choix de détection à valider sur d’autres vols.

## Welch et Wiener

La version de développement `1.0.0a3.dev2` utilise le profil exploratoire `welch-wiener-v1`. Les critères ci-dessous sont des choix de calcul à calibrer. Le transfert décrit la relation consigne → gyro filtré en boucle fermée, feedforward compris. Il ne permet pas à lui seul de conclure à une marge de stabilité ni de conseiller un gain.

### Fenêtres et critères

- Les fenêtres restent dans un seul intervalle valide de suivi, avec les mêmes filtres de sens, d’amplitude et de gaz. Leur taille N est la puissance de deux supérieure ou égale à une demi-seconde à la cadence mesurée. Le pas est N/2. Les horodatages doivent croître et rester à moins d’un demi-échantillon inclus de la grille uniforme ancrée sur la première trame. Aucun rééchantillonnage ne franchit une lacune.
- La fenêtre de Hann est appliquée sans retrait de moyenne pour garder la composante continue. La densité unilatérale est divisée par la cadence et la somme des carrés de la fenêtre. Seules les fréquences strictement entre zéro et Nyquist sont doublées. H = Sxy/Sxx avec Sxy = moyenne de conj(X)Y. Un retard du gyro donne une phase négative aux basses fréquences.
- Au moins 12 fenêtres sont nécessaires. La densité d’entrée minimale est le maximum de 10⁻¹² (°/s)²/Hz et de 10⁻⁵ fois le pic spectral d’entrée. La cohérence globale doit atteindre 0,80. Au moins trois des quatre blocs de fenêtres consécutives doivent atteindre le seuil d’excitation, une cohérence de 0,70 et un écart complexe relatif au transfert global de 15 % au plus. Les fréquences rejetées ne sont pas reliées entre elles. Le tableau indique les votes et les motifs.
- La reconstruction exige un gain continu positif qualifié et une bande sans trou depuis zéro jusqu’à au moins 80 Hz. La bande doit aussi couvrir l’inverse du temps de montée en secondes. La régularisation vaut 10⁻⁵ fois le maximum de Sxx. La multiplier par dix ne doit pas déplacer la réponse de plus de 5 % du plateau. Les quatre reconstructions par bloc doivent rester à moins de 15 % du plateau de la courbe globale. Leur enveloppe montre une dispersion temporelle, sans prétendre estimer un intervalle de confiance entre manœuvres.
- Sur environ 100 ms, le plateau est la médiane du dernier quart. Il doit être positif, rester stable à ±2 % sur ce quart et être compatible à 10 % près avec le gain continu. Les premiers franchissements de 10 et 90 % sont interpolés linéairement entre échantillons adjacents. Le dépassement est rapporté au plateau. La stabilisation correspond au premier échantillon après la dernière sortie de la bande ±2 %, avec au moins 20 ms de maintien observé.

### Résultats T09 et T12

Les [tests numériques](../tests/test_response.py) vérifient la puissance intégrée, le gain 0,75 et le signe de phase pour un retard de six échantillons à 2 kHz. Ils couvrent également le ton isolé, une fenêtre unique, le manque d’excitation, les changements de gain, les coupures, les valeurs manquantes, la dérive de l’horloge et l’absence de plateau.

Sur un système synthétique amorti, la réponse impulsionnelle est proportionnelle à exp(−90t) sin(200t), normalisée et retardée de 3 ms. Avec 116 fenêtres de bruit blanc déterministe, les résultats sont les suivants.

| Grandeur | Système connu | Reconstruction |
|---|---:|---:|
| Plateau | 1,000 | 0,997 |
| Montée 10–90 % | 6,74 ms | 6,73 ms |
| Dépassement | 24,33 % | 24,42 % |
| Stabilisation à ±2 % | 41,5 ms | 41,0 ms |

Sur le corpus, choisir **Vol entier**, réinitialiser les filtres et analyser chaque session. Les effectifs ci-dessous excluent les passages CHIRP. Le nombre de fréquences inclut la composante continue et ne garantit pas une bande contiguë.

| Journal | Fenêtres retenues | Rejets d’horloge | Fréquences qualifiées roulis / tangage / lacet |
|---|---:|---:|---:|
| 20250907_aosmini_00 | 417 | 39 | 2 / 5 / 2 |
| 20250907_apex5_00 | 613 | 35 | 7 / 11 / 3 |
| 20250907_flipmini_00 | 435 | 0 | 3 / 6 / 3 |
| 20250908_flipmini_00 | 591 | 0 | 2 / 2 / 3 |
| 20250918_aosmini_00 | 611 | 41 | 4 / 6 / 4 |
| 20250918_aosmini_01 | 747 | 0 | 4 / 5 / 3 |
| 8.bbl | 301 | 0 | 6 / 6 / 6 |

Les 21 combinaisons vol/axe ont une bande continue insuffisante pour publier les chiffres de Wiener avec ce profil. Les deux journaux historiques ne contiennent pas de consigne directe. La validation sur système synthétique ne constitue donc pas encore une validation de ces chiffres en vol réel.

## Suivi PID en Acro libre

Le lot 0.3-A utilise la méthode `free-tracking-v1`. Une paire de trames successives contribue au calcul si ses deux extrémités se trouvent dans la sélection et dans la même plage Acro libre, sans coupure, avec consigne et gyro filtré valides en °/s. Les deux trames doivent satisfaire chaque filtre actif. Aucune durée n’est extrapolée après la dernière trame. Le nombre de plages indique les suites de paires contiguës, sans présumer qu’elles constituent des manœuvres indépendantes.

- L’erreur signée vaut consigne moins gyro filtré. La RMS est la racine de l’intégrale par trapèzes de cette erreur au carré divisée par la durée retenue. La médiane et le P95 sont les seuils où les poids cumulés de l’erreur absolue atteignent respectivement 50 % et 95 %. Le pic est la première trame atteignant le plus grand écart absolu, avec son signe.
- Le sens est le signe de la consigne de chaque axe. La consigne nulle correspond exactement à zéro. Les bornes d’amplitude et de gaz sont inclusives. Les gaz utilisent `setpoint[3]` en pourcentage. Le réglage initial de 0 à 100 % désactive ce filtre. Tout filtre de gaz plus restrictif exige des gaz qualifiés.
- L’ouverture du pic affiche jusqu’à 300 ms avant et 500 ms après, dans les limites du cadrage initial. Le contexte visible peut contenir des trames exclues du calcul. Les valeurs sont descriptives et ne justifient pas, seules, une modification des gains.

**Exemple reproductible.** Sur `20250907_aosmini_00.bbl`, choisir Vol entier puis analyser les trois axes sans filtre. Les sept plages retenues représentent 238 823 trames sur 119,263513 s. Toutes les erreurs du tableau sont en °/s.

| Axe | RMS | Médiane absolue | P95 absolu | Moyenne signée | Pic signé | Instant natif (s) |
|---|---:|---:|---:|---:|---:|---:|
| Roulis | 16,44 | 1,20 | 14,70 | +0,40 | +508,60 | 315,137476 |
| Tangage | 19,25 | 1,40 | 15,50 | +0,64 | +407,20 | 362,142266 |
| Lacet | 7,98 | 0,90 | 7,80 | −0,03 | +205,00 | 332,258016 |

Avec les gaz entre 30 et 60 %, la durée retenue tombe à 21,544744 s. Les RMS deviennent 8,62, 7,70 et 5,46 °/s. La population de commandes a changé, ce qui empêche d’attribuer cet écart à un effet causal des gaz.

Les [tests numériques](../tests/test_tracking.py) vérifient les signes, les poids sur temps irréguliers, les quantiles, les échantillons isolés, les coupures, les changements de segment et les refus. Avec `PIDCORE_CORPUS=1`, les [tests du corpus](../tests/test_import.py) comparent les RMS à des intégrales indépendantes avec NumPy sur les sept vols modernes. Les deux journaux 3.1.5 signalent l’absence de consignes. Les [tests Qt](../tests/test_desktop.py) vérifient la restauration des curseurs et l’invalidation d’un résultat tardif après changement de vol.

## Recette de la préversion 1.0.0a2

Le lot 0.2-E ajoute un [banc d’essai](../scripts/benchmark_explorer.py). Depuis la racine du dépôt sous Linux, les deux commandes suivantes rejouent les tests puis produisent le rapport de l’explorateur.

```bash
PIDCORE_CORPUS=1 uv run --locked --extra desktop --group bundle pytest -q
uv run --locked --extra desktop python scripts/benchmark_explorer.py > build-explorer.json
```

Le script vérifie les empreintes des neuf fichiers du corpus et leur nombre de trames. Il prépare le cache dans un processus séparé et utilise des préférences temporaires. Sur chaque session non vide il ouvre les sept vues, change d’axe, zoome sur la moitié du vol, décale la fenêtre de 100 trames, cadre 300 ms et restaure deux curseurs après changement de vue. L’export Moteurs est comparé aux colonnes natives Arrow après les mesures. Le parcours couvre 4 514 766 trames et 6 740 lignes CSV par plateforme. Les neuf comparaisons ont réussi sous Linux et sous Wine.

**Mesures.** AMD Ryzen 9 9950X, Qt 6.12.1 hors écran, fenêtre 1080 × 620, NumPy 2.5.5 et PyArrow 24.0.0. Les temps sont les médianes de neuf opérations, une par vol, jusqu’à la capture du tracé. Ils excluent l’import et ne constituent pas une fréquence d’affichage garantie. Le témoin utilise le moteur de `908e9a4` avec le numéro de préversion mis à jour. [Résultats détaillés par vol](qualification-0.2.json).

| Opération | Linux avant | Linux après | Windows sous Wine |
|---|---:|---:|---:|
| Ouverture depuis Arrow | 68,06 ms | 10,43 ms | 52,46 ms |
| Changement d’axe | 59,13 ms | 9,77 ms | 14,96 ms |
| Vue Moteurs | 280,73 ms | 21,28 ms | 34,06 ms |
| Zoom | 205,42 ms | 11,41 ms | 18,58 ms |
| Déplacement | 205,04 ms | 11,38 ms | 18,54 ms |
| Cadrage de 300 ms | 15,91 ms | 15,25 ms | 18,40 ms |
| Pic résident de l’explorateur | 433,4 Mio | 279,6 Mio | Non mesuré |

Le pic Linux correspond au maximum des relevés VmHWM dans `/proc/self/status`, incluant Qt, Python, Arrow et les exports, avant la relecture indépendante des CSV. Il reste 239,6 Mio résidents après les neuf sessions. Le cas le plus lent en vue Moteurs sous Linux reste `stock_tune.BFL`, avec 788 interruptions et 72,82 ms après optimisation. La lecture synchrone reste une limite pour des vols plus longs.

**Contrôles de livraison.** Sous Linux, les 90 tests avec corpus passent. Les 19 tests Qt hors corpus passent aussi sous X11 virtuel, dont un dépôt simulé de plusieurs vols avec restauration de plage. Les tests de réduction vérifient les extrêmes et les coupures contre un calcul indépendant, y compris avec cadence irrégulière et valeurs absentes. Le [workflow](../.github/workflows/desktop.yml) rejoue le corpus et archive les mesures avec le binaire sur les deux plateformes. L’essai Windows local utilise CPython Windows 3.14.8 sous Wine, Linux utilise CPython 3.14.11. Le workflow natif reste à exécuter. Vérifier également l’ouverture par le gestionnaire de fichiers, les dialogues et le glisser-déposer avec les bureaux réels avant publication.

## Bureau Linux et Windows

La [fenêtre Qt](../src/pid_tune/desktop/) utilise le même import que la CLI. Le bandeau coloré est proportionnel au nombre de trames. Les traits verticaux signalent les interruptions. L’onglet Signaux inventorie les colonnes, leurs unités et leurs facteurs de conversion. Le premier incrément du jalon 0.2 ajoute l’onglet Courbes.

Le [guide de construction](../README.md#application-de-bureau) décrit les commandes locales. La suite suivante inclut les tests Qt hors écran, le changement de session et l’export JSON. Le test du binaire doit suivre la construction sur chaque système cible.

```bash
uv run --locked --extra desktop --group bundle pytest -q
uv run --locked --extra desktop --group bundle python scripts/check_desktop.py
```

**Essais locaux.** PyInstaller 6.22.3 a produit deux exécutables x86-64 avec PySide6 Essentials 6.12.1. Le binaire Linux a été construit avec CPython 3.14.11 et testé hors écran et sous X11 virtuel. Pour Windows, la construction et le lancement ont utilisé CPython Windows 3.14.8 sous Wine, avec les roues Windows du verrou uv. Les deux binaires ont ouvert un extrait de 256 trames depuis un dossier temporaire avec un nom de fichier accentué. Sur le corpus complet, les neuf fichiers Arrow sont identiques octet pour octet et les neuf rapports de session en cache sont égaux, pour 4 514 766 trames et 42 balayages.

**Limites.** La qualification sur poste Windows natif et la vérification des dialogues et du glisser-déposer sur les deux bureaux restent à effectuer. Le binaire Linux dépend des bibliothèques graphiques et de la compatibilité système de la distribution. Les exécutables autonomes extraient leurs composants dans un répertoire temporaire au démarrage. Il faut donc suffisamment d’espace et un emplacement autorisant l’exécution. Ces builds de développement sont non signés. Vérifier les conditions de diffusion des dépendances, dont Qt, PySide6 et Orangebox, avant publication.

## Explorateur de courbes

Le lot 0.2-A lit les colonnes Arrow nécessaires à la vue courante. Les trames sont conservées en mémoire pour consulter les valeurs natives, déplacer les curseurs et exporter. Le chargement de la vue est synchrone. La mémoire dépend donc de la durée du vol et du nombre de canaux choisis. Le tracé conserve les extrêmes dans leur ordre temporel et sépare les plages aux interruptions et aux valeurs absentes.

**Recette T11 partielle.** Ouvrir `data/blackbox/chirp/20250907_aosmini_00.bbl`. Dans Courbes, saisir le début natif 198,158 s et la durée 300 ms, puis cadrer. Poser deux curseurs et passer à Moteurs. Les deux repères restent en place. La fenêtre [198 158 000, 198 458 000[ µs contient 601 trames. Les six colonnes du CSV en 0.2-A ont été vérifiées sur les 601 lignes contre les données Arrow, avec un premier temps de 198 158 323 µs et un dernier de 198 457 950 µs.

Les [tests numériques](../tests/test_explorer.py) vérifient notamment les pics voisins de signes opposés, les coupures, les cellules vides, les noms de colonnes sensibles, les horloges non monotones et l’annulation sans remplacement du fichier existant. Les [tests Qt](../tests/test_desktop.py) vérifient les curseurs, le changement de vue, l’export et la réouverture d’une sélection personnalisée avec un signal absent.

**Périmètre.** Les sept vues proposent une première sélection de courbes. L’erreur correspond à la consigne moins le gyro du même axe et nécessite des unités angulaires connues. Le nom de la somme PID énumère uniquement les contributions disponibles. Les commandes en pourcentage et les fréquences mécaniques se sélectionnent via Canaux si les conversions sont disponibles. La vue Alimentation conserve les champs bruts quand les unités électriques sont inconnues.

### Modèles et canaux calculés

Le lot 0.2-B conserve les modèles nommés et la vue personnalisée dans `explorer.ini` du cache. Les tests Qt couvrent le cycle de vie des modèles, l’ordre des pistes, le refus d’une échelle inversée, les couleurs, le masquage, le passage à un journal incomplet et le redémarrage. Un canal manquant conserve sa place dans l’éditeur. Les axes et les signaux sont enregistrés par leur nom logique.

Les tests numériques utilisent des trames synthétiques réparties sur plusieurs blocs Arrow.

- `acceleration[i]` calcule la différence arrière du gyro filtré en deg/s² avec l’intervalle natif. La première valeur et celles qui suivent une interruption sont vides. Une horloge non qualifiée désactive ce canal.
- `weightP[i]` et ses équivalents I, D et F donnent la part de la valeur absolue du terme dans la somme des valeurs absolues disponibles, en pourcentage. Une somme nulle laisse la cellule vide.
- `motorMin`, `motorMax` et `motorDelta[i,j]` utilisent les commandes brutes, avec la convention i moins j. `motorMargin` mesure la plus petite distance aux bornes sur tous les moteurs en points de pourcentage de la plage calibrée. Une valeur négative indique un dépassement. La conversion doit être connue pour tous les moteurs.
- `power` multiplie la tension en V par le courant en A sur la même trame si l’horloge est valide. Les journaux du corpus conservent leurs unités électriques brutes. Le calcul en watts a donc été testé sur des données synthétiques.

**Essai AOS Mini.** Lancer `PIDCORE_CORPUS=1 .venv/bin/pytest -qs tests/test_desktop.py -k aos_mini`. Le test cadre 300 ms à 198,158 s, pose deux repères, ouvre Moteurs, enregistre le modèle et compare les champs natifs du CSV à Arrow sur 601 lignes. Un essai local Linux hors écran à 1080 × 620 a mesuré 77,6 ms du changement de vue à la capture du rendu pour huit canaux. Les tableaux de temps et de valeurs conservés représentent 34,9 Mio. Cette mesure ponctuelle exclut le décodage initial et ne mesure pas le pic mémoire du processus.

### Navigation et références de session

Le lot 0.2-C relie les bandeaux de synthèse et de courbes à la plage affichée. Un clic cadre un segment, un glissement sélectionne les trames entre les deux extrémités incluses. Le tableau Segments accepte aussi l’activation d’une ligne. La dernière position de chaque session est conservée au changement de session et à la fermeture normale. Un modèle supprimé ou modifié peut être relu comme vue temporaire avec les canaux visibles de la référence et les couleurs par défaut.

- Sur AOS Mini, la recette T11 vérifie le passage au segment suivant puis précédent, la restitution des 300 ms et des deux curseurs, puis la réouverture de la même référence avec le modèle Moteurs AOS.
- Les tests Qt sur extraits vérifient la réouverture après renommage du fichier, le refus sur un autre vol, la suppression d’un modèle et la navigation pendant qu’un second import est maintenu en attente. Les tests numériques couvrent aussi les horloges non monotones, les références mal formées et les horodatages modifiés.
- La cadence affichée correspond au nombre de paires adjacentes valides divisé par leur durée cumulée, hors interruptions. Sans paire exploitable ou avec une horloge non monotone, elle reste indéterminée. Les états maintenus ont une cadence source inconnue. Les plages sans valeur et les interruptions sont comptées séparément. La liste montre les 500 premières de chaque catégorie et le double-clic ouvre jusqu’à dix trames de contexte de chaque côté.
- Le contrôle des exécutables ouvre l’extrait de 256 trames, relance l’import du même fichier, choisit la vue Moteurs et cadre les trames 2 à 20 incluses. Il compare la référence après rechargement du cache. Ce contrôle a été exécuté sous Linux et sous Wine. Il reste à le reproduire sur Windows natif.

### Intégrité des exports et des sélections

Le lot 0.2-D corrige un changement silencieux de vol pendant l’export CSV. Les [tests Qt](../tests/test_desktop.py) utilisent des extraits de `8.bbl` et de `good_tune.BBL` et vérifient que leurs octets restent intacts.

- Cadrer les trames 5 à 24 incluses du premier extrait. Terminer l’import du second pendant la confirmation, puis répéter pendant le choix du fichier. Avant correction, l’export reprenait 256 trames et 3 colonnes du second vol. Dans les deux cas, le CSV corrigé est identique octet pour octet à celui des 20 trames et 5 colonnes du premier vol.
- Le rapport JSON reste associé au lot initial. Une erreur simulée après écriture partielle laisse le rapport existant intact. Le test CSV simule un refus de remplacement sous Linux et maintient la cible ouverte sous Windows. Un essai complémentaire avec CPython Windows sous Wine a retourné `PermissionError` (code Windows 5) à la publication. Le fichier précédent et son contenu ont été préservés, puis la nouvelle tentative a réussi après fermeture du fichier.
- Terminer un autre import pendant l’édition des canaux, la création, le renommage ou la suppression d’un modèle ou le choix d’une lacune. La validation du dialogue initial ne doit modifier ni la nouvelle sélection ni les modèles. Une référence antérieure à la modification d’un modèle restaure les anciens signaux sans écraser la nouvelle définition.
- Simuler un accès refusé aux préférences et vérifier la reprise après rétablissement des droits. Un test utilise un fichier à la place du dossier de destination pour provoquer une erreur réelle. Les positions en attente restent disponibles en mémoire et une fermeture avec perte de positions demande confirmation.

## Essai local

L’import utilise la copie Python d’Orangebox incluse dans le dépôt. Installer uv pour gérer Python et les dépendances verrouillées. L’import ordinaire fonctionne sans Node, sans recherche de binaire dans le PATH et sans processus de décodage externe. Les fichiers Arrow sont toujours issus d’Orangebox, y compris pendant une comparaison.

Depuis la racine du dépôt, ces commandes importent neuf journaux, un doublon et une session volontairement invalide. Le dernier fichier entraîne le code de sortie 1 attendu. Retirer cet argument pour un lot valide.

```bash
uv sync --locked
work=$(mktemp -d)
printf 'H Product:Blackbox flight data recorder by Nicholas Sherlock\nH Field I name:broken\nI' > "$work/invalid.bbl"
uv run --locked pid-tune --cache "$work/cache" \
  data/blackbox/chirp/*.bbl good_tune.BBL stock_tune.BFL \
  good_tune.BBL "$work/invalid.bbl" > "$work/report.json"
echo "$work/report.json"
```

Sans option, le cache réside dans `~/.cache/pid-tune-core`. Prévoir environ 3 Go pour le corpus, copies temporaires comprises. Le rapport donne les versions, les empreintes SHA-256 des entrées et, en comparaison, les options et l’empreinte du binaire, puis les sessions par fichier. Les indices de session commencent à 1. Les intervalles de trames commencent à 0 et excluent la borne de fin. Les temps proviennent du journal en microsecondes.

- `empty` indique un marqueur de fin immédiat. `error` signale un échec local. L’import continue.
- `partial` indique des réserves dans `warnings`. Le code 0 accepte ces réserves. Même un statut `decoded` ne qualifie pas encore un vol pour le réglage.
- `chirp: null` indique une détection indisponible. Une liste vide signifie qu’aucun balayage n’a été confirmé selon la convention testée. Sur le corpus 2025.12, le détecteur utilise le mode debug 97, l’armement, le bit 6 (masque 64) et une excursion de phase d’au moins 30 000 unités. L’axe est estimé par la dispersion des consignes.
- `continuous_ranges` sépare les retours, répétitions et intervalles supérieurs à 1,5 fois la médiane des durées positives. Les ruptures du compteur, les reprises et les dommages au flux séparent aussi ces plages.
- `events` liste les types d’événements, positions absolues en octets et longueurs dans le fichier original. Chaque événement conserve son contenu décodé dans `data`. Son indice `frame` désigne la prochaine trame principale ou le nombre total de trames en fin de session. Les trames GPS ne sont pas incluses dans les mesures.
- `fields` décrit les colonnes Arrow. La valeur stockée est la valeur du décodeur multipliée par `raw_scale`. Les eRPM restent bruts. Le dictionnaire de paramètres est partiel. `unsupported` indique une interprétation non prise en charge par le noyau.

## Import par lot et reprise

Le lot 0.1-C couvre le scénario T01. Dans `files`, `index` correspond à la position de l’argument à partir de 1. Deux contenus distincts de même nom conservent leurs sessions respectives. Un contenu déjà importé dans le lot porte `duplicate: true` et `duplicate_of` désigne le premier fichier, même après renommage. La taille est donnée en octets. Les [tests du lot](../tests/test_batch.py) vérifient également un chemin inaccessible et une session d’une seule trame.

Avec `--progress`, chaque changement de phase produit une ligne JSON sur la sortie d’erreur. Pour conserver ces événements, ajouter `2> progression.jsonl` à la commande. Le rapport final reste sur la sortie standard. L’événement `snapshot` précède la copie privée et le calcul d’empreinte. Une session identifiée passe par `pending`, `reading`, puis `analyzing` si elle nécessite un décodage. Une session réutilisée passe directement de la lecture à son état final avec `cached: true`.

| Code | Statut du lot | Interprétation |
|---|---|---|
| 0 | `completed` | Toutes les entrées sont traitées, avec réserves possibles sur les sessions |
| 1 | `error` | Au moins un fichier ou une session a échoué, les autres résultats restent disponibles |
| 2 | Aucun rapport garanti | Arguments invalides ou erreur d’initialisation |
| 130 | `cancelled` | Ctrl+C pendant l’import, rapport partiel avec les éléments encore en attente |

Relancer avec les mêmes sources, options et répertoire de cache. Le noyau vérifie à nouveau les empreintes des fichiers. Les sessions publiées sont réutilisées. Chaque session annulée repart de sa première trame. Une interruption avant la découverte des sessions peut laisser uniquement le fichier marqué `cancelled`. Un arrêt forcé du processus ou une interruption pendant l’écriture du JSON peut empêcher la production du rapport.

### Cache et migration

La clé associe SHA-256 de la source, position de session, versions du noyau, du cache, du dictionnaire et des décodeurs, ainsi que le mode d’audit. Une modification incompatible des résultats impose une nouvelle version de cache. Le format 9 régénère les données à la demande et conserve les entrées précédentes.

Au premier accès, SQLite passe du schéma 0 au schéma 1 dans une transaction qui ajoute `session_checks` sans modifier la table `sessions`. Une version plus récente est refusée. Utiliser un autre dossier avec `--cache` si l’index est incompatible ou illisible. Les journaux d’origine suffisent à reconstruire les résultats.

La publication ferme le fichier Arrow avant de le renommer et enregistre le rapport et son contrôle dans une même transaction SQLite. Un fichier orphelin après interruption ne suffit pas à valider une session. Le contrôle lie le JSON au nom, à la taille, à l’inode et aux horodatages du fichier Arrow. Une entrée absente ou modifiée entraîne un nouveau décodage de la seule session concernée. Ce contrôle rapide ne relit pas le contenu Arrow et ne détecte donc pas une altération silencieuse qui conserverait toutes ces métadonnées.

## Réglages et capacités par axe

Le lot 0.1-B couvre le dictionnaire initial de F01 et les prérequis de F02. La version du dictionnaire (`versions.dictionary`) participe à la clé de cache. `family` indique la famille reconnue. `start_datetime` conserve le décalage horaire enregistré et vaut `null` pour une date absente, invalide ou d’année zéro.

Chaque entrée de `parameters` donne la clé d’en-tête `source`, la chaîne `raw`, la valeur décodée `value`, l’unité `unit` et l’état `state`. Les triplets PID portent les clés P, I et D. Les triplets de rates et de feedforward portent les clés roll, pitch et yaw. Les valeurs dépendant d’un modèle de rates restent en unités natives.

| État | Lecture |
|---|---|
| `present` | Valeur ou vecteur enregistré, éventuellement avec des composantes nulles |
| `zero` | Tous les nombres valent zéro, sans déduire une désactivation |
| `disabled` | Le zéro désactive explicitement le réglage selon le dictionnaire |
| `missing` | Clé prise en charge mais absente |
| `unsupported` | Interprétation non établie pour cette famille |
| `invalid` | Format, nombre de composantes ou contrainte contrôlée incorrects |
| `ambiguous` | La clé et son alias historique se contredisent, les deux valeurs sont conservées |

Sur les neuf sessions non vides du corpus, 50 entrées sont renseignées par session moderne et 21 par session 3.1.5. Par exemple, `dynThrPID` alimente `tpa_rate` en 3.1.5. Les valeurs RC historiques scalaires restent distinctes des triplets récents. Le dictionnaire ne vérifie pas toutes les plages configurables du firmware.

**Prérequis de mesure.** Dans `capabilities.axes`, `tracking` demande une horloge valide et une consigne directe et un gyro en degrés par seconde sur le même axe. `tracking_blockers` expose les obstacles. `free_flight_tracking` exige aussi une plage Acro candidate. La qualité de l’excitation et la durée exploitable restent à contrôler. `gyro_pair` indique la disponibilité simultanée des deux gyros pour une comparaison. La liste `contributions` ne contient que les termes enregistrés. Dans `8.bbl`, le gain D en lacet vaut zéro et les contributions enregistrées sont P, I et F. Dans `good_tune.BBL`, le gyro reste consultable malgré l’absence de consigne directe.

**Contrôle T02.** Les [tests de normalisation](../tests/test_capabilities.py) comparent les mêmes signaux en résolution standard et ×10. En 2025.12, si la résolution est absente ou invalide, les vitesses restent brutes. Les gaz du mélangeur (`setpoint[3]`) sont convertis en pourcentage indépendamment de cette résolution. La présence du canal radio `rcCommand[3]` est signalée séparément.

**Moteurs.** Les colonnes Arrow restent natives. Pour chaque canal disponible, `capabilities.conversions` décrit le calcul `(source − origin) × factor` appliqué à la demande par [convert](../src/pid_tune/analysis/capabilities.py). `motorPercent` utilise les bornes croissantes de `motorOutput` sans écrêter les dépassements. Les révisions [9d3558c3f](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/blackbox/blackbox.c) et [db7df6e48](https://github.com/betaflight/betaflight/blob/db7df6e48/src/main/blackbox/blackbox.c#L292) enregistrent des centaines de tours électriques par minute. Avec un nombre de pôles pair et valide, `motorHz` multiplie la valeur par `100 / (60 × paires de pôles)`. Les conversions impossibles figurent dans `unavailable_conversions`. La validité du nombre de pôles déclaré sur la machine et la qualité de la télémétrie restent à vérifier avant un diagnostic.

## Segmentation des vols

Le lot 0.1-A produit les données de chronologie de F03. `flight_segments` couvre chaque trame principale une seule fois. `start` est inclus, `end` est exclu et `last_us` est le temps de la dernière trame incluse. `flags` conserve le masque observé. `armed`, `mode`, `chirp_requested` et `excluded` en donnent l’interprétation et le motif d’exclusion éventuel.

- **Vol libre.** Une fenêtre doit tenir entièrement dans une seule plage de `free_flight_ranges`. Même deux plages adjacentes peuvent être séparées par une transition. Le filtre retient les trames armées en Acro, sans demande CHIRP ni alerte de réception ou de failsafe dans les champs présents. Une horloge invalide ou une cadence hors tolérance bloque la sélection. Angle, Horizon, autres assistances, masques contradictoires et états inconnus restent inspectables.
- **Limite.** Le masque RC renseigne les modes demandés. L’absence de mode stabilisé permet d’inférer Acro. Elle ne prouve ni le décollage ni la qualité du geste. `capabilities.free_flight` signale la présence de plages candidates. Vérifier séparément les signaux nécessaires à chaque mesure, notamment les consignes absentes des deux anciens journaux.
- **Transitions.** Un événement de mode E30 en désaccord avec l’état lent rend celui-ci incertain jusqu’à concordance. Un désarmement E15 annule immédiatement une indication d’armement périmée. Après une reprise E14 en cours de session, les champs lents restent inconnus jusqu’à la prochaine trame S.
- **CHIRP.** `chirp_supported_by_family` indique si la famille connaît CHIRP, sans garantir les options compilées sur la carte. `chirp_debug_configured` décrit l’en-tête. Sur un segment demandé, `chirp_confirmed` vaut vrai si un balayage détecté le couvre, faux si le contrôle échoue et `null` si la vérification est indisponible. Toute demande est exclue du vol libre, même sans confirmation.
- **Continuité.** `interruptions` donne l’indice de reprise, les écarts de temps et de boucle et les motifs cumulés. `counter_returns` concerne les horodatages et `loop_counter_returns` le compteur de boucles. `missing_frames` estime les trames attendues absentes entre compteurs croissants alignés selon les intervalles I/P. La valeur est inconnue si la cadence d’enregistrement ou le compteur manque. Une reprise explicite E14 après le début du journal compte dans `logging_pauses` et ne contribue pas aux pertes. Sans événement, la cause exacte d’une lacune reste inconnue.

Les masques modernes suivent les révisions Betaflight [9d3558c3f](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/fc/rc_modes.h) et [db7df6e48](https://github.com/betaflight/betaflight/blob/db7df6e48/src/main/fc/rc_modes.h). La [table historique du visualiseur](https://github.com/betaflight/betaflight-app/blob/9ed9a74d7091c3e2293f3f89437ae9cf1c62e28a/src/blackbox-viewer/flightlog_fielddefs.ts#L77-L114) s’applique avec le [retrait d’ANTIGRAVITY jusqu’en 3.1.6](https://github.com/betaflight/betaflight-app/blob/9ed9a74d7091c3e2293f3f89437ae9cf1c62e28a/src/blackbox-viewer/flightlog_fielddefs.ts#L458-L463). En 3.1.5, le bit 6 correspond à HEADADJ.

**Contrôle T03.** Sur 4 514 766 trames, 2 673 586 appartiennent à 843 plages candidates, sans recouvrement avec les 42 balayages confirmés. Les 788 écarts temporels de `stock_tune.BFL` séparent 789 plages sans trame manquante d’après le compteur. Les [tests synthétiques](../tests/test_segmentation.py) couvrent notamment les transitions absentes du corpus et vérifient que le découpage des blocs Arrow ne change pas les résultats.

## Récupération des sessions endommagées

Le lecteur conserve les trames complètes avant une coupure et renvoie `partial` si une partie du flux est lisible. Une session sans trame principale exploitable reste en erreur. Les autres sessions du fichier sont traitées indépendamment. Les originaux ne sont jamais réécrits.

- `missing_end_marker` signale une fin de session sans marqueur de clôture valide, y compris si la dernière trame semble complète.
- `damaged_stream` indique une ou plusieurs plages écartées. Chaque élément de `damage` donne la position absolue `offset` en octets, la longueur `bytes`, la raison `reason`, le nombre de trames conservées avant l’incident `after_frames` et la position de reprise `resume_offset` ou `null`. La longueur écartée peut dépasser la taille du défaut.
- Après une erreur, le lecteur ignore les trames prédictives P jusqu’à une trame I décodable dont le compteur respecte l’intervalle déclaré, avec horodatage et compteur en progression. Les champs lents restent inconnus jusqu’au prochain état S. Une reprise sépare les plages continues même quand l’horodatage semble régulier. L’armement et les balayages sont segmentés aux coupures.
- En mode comparaison, `skipped_corrupt_input` signale que le flux présentant des plages rejetées n’a pas été transmis au décodeur externe. Le résultat ne compte pas comme un accord de décodage.

La détection repose sur la structure du flux. Une altération qui produit encore des valeurs plausibles peut passer inaperçue. Une reprise n’atteste pas l’intégrité du vol. Le [test de récupération](../tests/test_recovery.py) utilise une copie des 1 500 000 premiers octets de `8.bbl`. Il remplace 100 octets à partir de la position 450 000, vérifie la reprise à 451 158 et compare les valeurs conservées à l’extrait initial. Il reste 39 065 trames sur 39 097.

## Performances de l’import autonome

Depuis la racine du dépôt, sous Linux, lancer un processus avec un cache de session vide.

```bash
uv run --locked python scripts/benchmark_import.py data/blackbox/chirp/20250918_aosmini_01.bbl
```

La mesure inclut la création du processus et la production du JSON. Le script échantillonne la mémoire résidente du processus dans `/proc` toutes les 10 ms. Le cache disque du système reste actif.

| Révision | Durée | Pic de mémoire résidente échantillonné |
|---|---:|---:|
| `ecc0b7e` | 18,85 s | 243,0 Mio |
| Orangebox `0.3.0+pidtune.3` | 9,76 s | 106,2 Mio |

Mesure locale indicative sur 659 380 trames, six balayages. Une seconde exécution avec le script du dépôt a donné 10,34 s et 106,3 Mio. Les résultats varient selon la machine et la charge.

### Passage à CPython 3.14

Comparaison sur le même vol avec des caches de session vides, NumPy 2.5.5 et PyArrow 24.0.0. Les deux premières lignes utilisent les mêmes sources du commit `557eb9e`. La troisième ajoute la lecture groupée des résidus signés lorsque chaque valeur tient sur un octet. Un groupe incomplet ou contenant un entier multioctet est relu par le décodeur générique sans déplacer le curseur au préalable.

| Interpréteur et décodeur | Durée | Pic de mémoire résidente |
|---|---:|---:|
| CPython 3.12.7, Orangebox pidtune.3 | 9,58 s | 105,3 Mio |
| CPython 3.14.11, Orangebox pidtune.3 | 8,84 s | 115,0 Mio |
| CPython 3.14.11, Orangebox pidtune.4 | 7,19 s | 110,0 Mio |

Chaque ligne correspond à une exécution locale. Les trois lectures donnent 659 380 trames et six balayages. Les tests de corpus comparent séparément les valeurs aux empreintes du visualiseur.

Le lecteur utilise des blocs de 256 Kio et regroupe les résidus qui partagent un prédicteur. Arrow reçoit 4 096 trames par lot. Deux passages sur les colonnes utiles calculent la cadence médiane puis les plages et les balayages. La mémoire dépend encore des événements, des intervalles distincts et des ruptures à rapporter. L’audit facultatif conserve en plus une copie temporaire des entiers et un index temporel complet. Le cache version 9 force un nouveau décodage des anciennes entrées.

## Vérification

```bash
uv run --locked pytest -q
PIDCORE_CORPUS=1 uv run --locked pytest -q
uv run --locked ruff check src tests scripts
uv run --locked ruff format --check src tests scripts
uv run --locked mypy src scripts
```

Les tests du corpus exigent les deux fichiers historiques à la racine et les sept [vols récents](../data/blackbox/chirp/). Ils vérifient les empreintes des fichiers, le nombre de trames, les colonnes, leurs valeurs, les états lents et les balayages. Une vérification manuelle de la première trame I de `8.bbl` et un vecteur synthétique I/P complètent la comparaison. Les tests ordinaires couvrent également un flux tronqué entre deux sessions valides, une interruption et une reprise.

### Qualification indépendante

Le [manifeste](../tests/viewer.json) provient du [parseur du visualiseur Betaflight](https://github.com/betaflight/betaflight-app/blob/9ed9a74d7091c3e2293f3f89437ae9cf1c62e28a/src/blackbox-viewer/flightlog_parser.ts). Il porte sur la session la plus longue de chaque journal, seule session avec données dans ce corpus. Le [générateur](../tests/viewer.mjs) traite les fichiers originaux directement. Aucun événement n’est retiré. Il conserve les noms des champs dans leur ordre, les rejets et une empreinte SHA-256 des lignes I/P complétées par le dernier état S connu. Chaque entier est représenté en flottant 64 bits petit-boutiste, avec NaN avant la première trame S. Le test Python reconstruit ces entiers depuis les valeurs physiques Arrow, contrôle la réversibilité des facteurs puis compare les empreintes.

Une seule correction numérique est appliquée à la sortie du visualiseur. Le prédicteur 4 des anciens vols peut restituer les gaz avec un excédent de 2³². Le générateur retranche cette valeur uniquement pour `rcCommand[3]` avec ce prédicteur, à partir de 2³². Cela concerne 10 333 trames de `good_tune.BBL` et 8 768 de `stock_tune.BFL`. Le vecteur binaire indépendant et le décodeur C confirment la valeur corrigée. Les sept journaux modernes n’exigent aucune correction.

Pour régénérer les empreintes, utiliser Node 24 et semver 7.8.6. Dans un répertoire temporaire, réunir sous leur nom de fichier les huit modules inchangés du commit `9ed9a74d7091c3e2293f3f89437ae9cf1c62e28a` de betaflight-app. Depuis la racine du dépôt, avec `BF_APP` pointant sur ce dépôt à cette révision, exécuter sous Bash les commandes suivantes.

```bash
viewer=$(mktemp -d)
cp "$BF_APP"/src/blackbox-viewer/{flightlog_fielddefs,flightlog_parser,tools}.ts \
   "$BF_APP"/src/js/blackbox/{datastream,decoders}.ts \
   "$BF_APP"/src/js/{data_storage,debug_annotation,debug_units}.ts "$viewer/"
node tests/viewer.mjs "$viewer" data/blackbox/chirp/*.bbl good_tune.BBL stock_tune.BFL > "$viewer/result.json"
diff -u tests/viewer.json "$viewer/result.json"
```

### Extraits courts de référence

Les tests ordinaires reconstruisent deux extraits de 256 trames à partir des journaux du dépôt. Le [manifeste court](../tests/excerpts.json) est produit par le même visualiseur indépendant. Les deux coupes précèdent la trame I suivante. Un marqueur de fin est ajouté pour vérifier un décodage sans récupération. Pour reproduire le manifeste, réutiliser le dossier `viewer` préparé ci-dessus.

```bash
head -c 15063 data/blackbox/chirp/8.bbl > "$viewer/8.bbl"
head -c 10036 good_tune.BBL > "$viewer/good_tune.BBL"
for log in "$viewer/8.bbl" "$viewer/good_tune.BBL"; do
  printf 'E\xffEnd of log\x00' >> "$log"
done
node tests/viewer.mjs "$viewer" "$viewer/8.bbl" "$viewer/good_tune.BBL" > "$viewer/excerpts.json"
diff -u tests/excerpts.json "$viewer/excerpts.json"
```

### Comparaison intégrale et compatibilité

Le mode `--audit` décode la session originale avec Orangebox, puis compare les champs I/P et les états S attachés aux trames de `blackbox_decode`, avant conversion des unités. Chaque horodatage doit être unique et croissant. Le rapport `orangebox_audit` compte les trames propres à chaque flux, les écarts par champ et les états lents inconnus. Une horloge invalide ou une erreur du candidat empêche de conclure à un accord. Les coordonnées GPS et les événements ne font pas partie des colonnes comparées.

Les options `--audit` et `--quick` activent une comparaison facultative et exigent un exécutable de confiance `blackbox_decode` dans le PATH ou fourni avec `--decoder CHEMIN`. Cette dernière option seule implique un audit intégral. Le mode rapide compare au plus les 512 premières trames. Les caches des trois modes sont distincts. Pour rejouer le corpus avec les deux contrôles, exécuter `PIDCORE_CORPUS=1 PIDCORE_AUDIT=1 uv run --locked pytest -q`.

Le binaire du 13 janvier 2019 est identifié par son SHA-256 `95bfe9382c03c46c840ff1326a254122f7d2fef5fbef2fafe466774ae15ba1e5`. Deux adaptations concernent uniquement la copie temporaire fournie à ce binaire précis. Elles figurent dans `reference_adaptations`.

1. L’intervalle P entier des journaux 2025.12 est exprimé en fraction. Par exemple, `2` devient `1/2` pour reconstruire les compteurs 0, 2, 4.
2. En audit, Orangebox indique les bornes exactes des événements de changement de mode (30) et de désarmement (15). Le décodeur ancien perd des trames autour de ces événements. La copie les omet et le rapport conserve type, position dans le fichier original et longueur. Les trames I/P/S sont inchangées. Sur le corpus, 96 changements de mode et 7 désarmements sont concernés.

Orangebox applique l’arithmétique uint32 au prédicteur de gaz des anciens journaux. Les trames GPS et d’origine GPS sont isolées de l’historique I/P. Les événements de reprise et de désarmement sont consommés avec leurs données. Le test synthétique de [test_decoders.py](../tests/test_decoders.py) réunit ces cas.

### Résultats de l’audit des neuf journaux

| Journal | Trames initiales | Trames communes après correction | Gain |
|---|---:|---:|---:|
| 20250907_aosmini_00 | 507 515 | 507 783 | 268 |
| 20250907_apex5_00 | 594 726 | 595 169 | 443 |
| 20250907_flipmini_00 | 493 085 | 493 462 | 377 |
| 20250908_flipmini_00 | 569 174 | 569 611 | 437 |
| 20250918_aosmini_00 | 602 327 | 602 761 | 434 |
| 20250918_aosmini_01 | 658 997 | 659 380 | 383 |
| 8.bbl | 411 486 | 411 941 | 455 |
| good_tune.BBL | 154 311 | 154 317 | 6 |
| stock_tune.BFL | 520 342 | 520 342 | 0 |
| **Total** | **4 511 963** | **4 514 766** | **2 803** |

Les neuf sessions avec données obtiennent `full_agreement`. Aucun horodatage orphelin et aucun écart de valeur observée ne subsistent. Pour chacun des sept vols récents, la première trame précède le premier état S. Ses cinq champs lents sont conservés comme valeurs nulles dans Arrow et comptés dans `unobserved_slow`. L’avertissement `incomplete_arming` signale cette incertitude. Les 42 balayages sont retrouvés sans trou temporel détecté sur les sept vols. Les deux anciens vols manquent de consignes. Les 788 intervalles longs de `stock_tune.BFL` sont communs aux deux décodages.

**Décision pour le jalon 0.1.** Orangebox est retenu comme décodeur principal pour les configurations testées de Betaflight 3.1.5, 2025.12.0-beta et 2025.12.3-alpha. Les neuf empreintes du visualiseur concordent, sans rejet. Le contrôle C complète ce résultat et dépend d’Orangebox pour repérer les événements. Ces essais ne couvrent pas toutes les variantes de firmware et d’encodage. Une session rejetée ne publie aucun cache et les suivantes restent accessibles. Le réglage reste bloqué. Les limites de la récupération et les mesures de mémoire sont précisées ci-dessus.

## Inventaire initial

Le dépôt porte une [licence BSD-2-Clause](../LICENSE). Le décodeur [Orangebox](../src/pid_tune/blackbox/orangebox/__init__.py) 0.3.0+pidtune.5 est sous GPL-3.0-or-later. Le binaire externe n’est pas livré avec ce noyau. Vérifier sa provenance et les conditions de diffusion de l’ensemble avant distribution. Les dépendances directes sont NumPy (BSD-3-Clause) et PyArrow (Apache-2.0). Les outils de développement sont pytest, Ruff et mypy (MIT). Les versions sont fixées dans [uv.lock](../uv.lock).
