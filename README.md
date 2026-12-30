# pid_tune

PID Tune importe des journaux Blackbox Betaflight dans une application de bureau Qt sous Linux et Windows ou en ligne de commande. Orangebox décode les vols localement. Le rapport JSON détaille les sessions, les champs disponibles, la cadence, les lacunes temporelles et les balayages CHIRP détectés. Le Tuning Advisor hiérarchise les vérifications dans le bureau et dans le rapport CLI. Des pistes de réglage chiffrées à faible confiance sont affichées séparément des propositions qualifiées.

**1.0.0rc2 · Synthèse et validation (1.0-D)** — [Notes de version](HISTORY.md) · [Recette Linux hors ligne](doc/qualification.md#recette-linux-de-la-100rc2)

## 1.1 en développement · Parcours guidé (1.1-A à 1.1-AP)

Lancez `./run.sh` ou `./run.sh --gui data/blackbox/chirp/8.bbl`. Le **mode guidé** démarre par défaut. Importez un fichier avec **Ctrl+O** ou par glisser-déposer. Chaque import ajoute les vols à **Mes vols** tant que la fenêtre reste ouverte. Le nouveau vol devient actif. Réimporter la même session, même sous un autre nom, actualise sa ligne. Les erreurs et le rapport JSON concernent le dernier import. La barre latérale se réduit aux icônes sous 1 050 pixels de largeur.

**Langue de l’interface** — PID Tune propose le français (`fr`), l’anglais (`en`), l’allemand (`de`), l’espagnol (`es`), le portugais du Brésil (`pt-BR`), le russe (`ru`), le polonais (`pl`), l’italien (`it`), le chinois simplifié (`zh-CN`), le japonais (`ja`) et le coréen (`ko`). Au premier lancement, l’application suit la langue du système. Elle utilise le portugais brésilien pour toutes les variantes du portugais, le chinois simplifié pour toutes les variantes du chinois et l’anglais pour les langues non prises en charge. Cliquez sur le code de langue dans la barre supérieure, choisissez votre langue puis relancez l’application. Le choix est enregistré dans `language.ini` dans le dossier du cache. Le guide et les rapports HTML suivent la langue de l’interface.

Pour une seule session, utilisez `./run.sh --gui --lang de` ou `./run.sh --gui --lang es`. Les exécutables acceptent la même option, par exemple `PIDTune.exe --lang pt-BR`. En ligne de commande, utilisez `./run.sh --lang fr --advisor fichier.bbl` pour obtenir les explications du Tuning Advisor en français. Les clés JSON restent inchangées.

| Étape | Fonction disponible |
|---|---|
| Vue générale | Lire le bilan du vol et ouvrir le premier contrôle à examiner. |
| Diagnostic | Parcourir les cartes du Tuning Advisor et les mesures de chaque contrôle. |
| Réglages | Choisir un axe, comprendre chaque réglage et vérifier si un essai est justifié. |
| Avant / Après | Préparer une fiche de référence ou comparer deux sessions exploitables ouvertes. |

**Mode expert** affiche les onglets techniques et la liste des sessions. Une commande qui ouvre une vue technique, par exemple **Alt+2** pour les courbes, active également ce mode. **Revenir au mode guidé** conserve la session. Les raccourcis **F1** et **F2** ouvrent respectivement les accès rapides et le guide.

### Suggestions de faible confiance (1.1-AC · 1.1.0.dev30)

Dans **Réglages → PID et Feedforward** ou **Filtres et RPM**, sélectionnez une valeur orange pour lire le motif, la variation et les compromis. **Préparer le prochain vol** reprend la mention de confiance. Vérifiez les alertes, sauvegardez le profil et comparez un seul changement à la fois. Une suggestion ne commande aucune écriture dans Betaflight.

Ces pistes utilisent des pas heuristiques, sans estimation de probabilité de réussite. Elles couvrent P en présence de rebond, I pour certaines reprises des gaz, D pour des vibrations sans alerte de rebond, et les passe-bas PT statiques pour les pics mécaniques. Les fréquences affichées s’appliquent aux trois axes. Deux lignes orange sont des alternatives indépendantes. Les mesures manquantes et les paramètres désactivés ne donnent pas lieu à une valeur inventée.

Pour **P, I, D, D Max et Feedforward**, l’explication donne aussi une plage quand plusieurs valeurs entières sont envisageables. D Max peut être réduit en présence de vibrations et de pics de D sur plusieurs arrêts, en restant au-dessus de D. Sur des mouvements isolés dans les deux sens, un dépassement répété peut justifier une baisse du Feedforward et un retard persistant une hausse si la marge moteur est suffisante. Le mode expert permet de retrouver une manœuvre représentative dans les courbes.

Exemple sur signal simulé avec un Feedforward de 80 et quatre retards concordants sur quatre manœuvres exploitables, sans alerte prioritaire. L’outil affiche une piste à 82 (+2) et une plage de 81 à 82. Cette plage décrit les pas d’essai disponibles. Elle ne prédit pas le résultat en vol. [Méthode et limites](doc/activation-conseils-v1.md#suggestions-pid-d-max-et-feedforward-11-ac).

### Fourchettes de filtrage (1.1-AD · 1.1.0.dev31)

Dans **Réglages → Filtres et RPM**, sélectionnez une valeur orange pour lire la plage d’essai, le nombre de pics pris en compte et le délai supplémentaire simulé. Le premier vol exemple affiche notamment une coupure D LPF 2 enregistrée à 120 Hz, une cible exploratoire de 115 Hz et une plage de 115 à 117 Hz. Pour un effet plus modéré, choisissez la valeur la plus proche de la coupure actuelle. Les trois axes partagent la coupure.

Pour un passe-bas dynamique, la mention **max.** désigne uniquement le plafond. Le minimum reste inchangé. La simulation compare deux plafonds fixes et ne reproduit pas l’évolution de la coupure avec les gaz. Sans pic récurrent observé à gaz élevés, aucune baisse du plafond n’est proposée. [Calcul et limites des fourchettes](doc/activation-conseils-v1.md#fourchettes-de-filtrage-11-ad).

### TPA à hauts gaz (1.1-AE · 1.1.0.dev32)

Dans **Réglages → Gaz et moteurs → TPA**, l’Advisor compare des passages où le pilote commande des mouvements similaires de part et d’autre du seuil de gaz. Il indique combien de paires montrent une oscillation plus forte à hauts gaz sur le gyro et le terme D. En mode expert, les deux fenêtres d’une paire présentant cette hausse sont accessibles dans les courbes.

Une hausse répétée en roulis ou en tangage peut donner une seule piste à faible confiance, commune aux axes. Exemple simulé avec un taux de 50 % et un seuil de 1400, la première valeur proposée est 51 % et la plage va de 51 à 52 %. Le seuil et le Low TPA restent inchangés. Vérifiez la mécanique et le filtrage avant tout essai. [Calcul, garde-fous et résultats sur les vols réels](doc/activation-conseils-v1.md#tpa-à-hauts-gaz-11-ae).

### Betaflight 4.3.1 et 4.5.1 (1.1-AF · 1.1.0.dev33)

Réimportez les anciens relevés pour bénéficier des profils **4.3.1 (8d4f005)** et **4.5.1 (77d01ba3b)**. Les autres révisions 4.x restent en lecture brute. Dans **Données du vol**, les indicateurs précisent si le journal est décodé, si les vitesses sont disponibles en °/s, si le mode a été identifié et si l’Advisor peut analyser des passages en Acro.

En **ANGLE**, le bilan donne l’erreur quadratique moyenne (RMS) entre consigne et gyroscope, axe par axe. Sur un vol mixte comme `data/blackbox/btfl_001.bbl`, ouvrez **Données du vol** pour retrouver ce bilan. Seuls les passages Acro admissibles alimentent les conseils. Une piste à faible confiance reste une hypothèse. [Résultats des 20 sessions et interprétation de D](doc/activation-conseils-v1.md#betaflight-4x--11-af).

### Suivi par mode (1.1-AG · 1.1.0.dev34)

Dans le bilan guidé, ouvrez **Suivi par mode**. Pour chaque axe en Acro ou ANGLE, comparez l’erreur sur toutes les trames admissibles à celle mesurée hors du pic le plus fort. La colonne **Trames** donne les effectifs avant et après. Sélectionnez une ligne puis **Voir le pic sur les courbes** pour examiner la consigne, le gyroscope et la marge moteur autour de l’événement.

Essayez les deux sessions de `data/blackbox/i_09.bbl`. Sur la première, l’erreur de roulis passe de 25,55 à 7,46 °/s hors pic. Sur la seconde, elle varie très peu. Cette comparaison aide à repérer un événement isolé. Elle ne modifie ni les données ni les conseils. [Méthode et résultats du lot AG](doc/activation-conseils-v1.md#suivi-par-mode-et-sensibilité-aux-pics).

### Balayages de réglage (1.1-AH · 1.1.0.dev35)

Importez ensemble `ff_0.bbl`, `ff_05.bbl` et `ff_10.bbl` depuis `data/blackbox`, puis ouvrez **Avant / Après → Balayages de réglage**. Choisissez une série ou cochez les sessions à comparer, puis choisissez l’axe.

- **Erreur RMS** affiche les gains, la tension brute médiane, le nombre de fenêtres retenues sur le total admissible, l’erreur relative et l’effort D.
- **Classes communes** indique combien de fenêtres chaque vol apporte à chaque classe de consigne, de variation de consigne et de gaz.
- **Réglages** détaille les coefficients et curseurs qui changent. Les noms de fichiers n’interviennent pas dans la reconnaissance.

L’outil sépare les modes et signale les changements simultanés. Il suspend la comparaison si les tensions médianes diffèrent de plus de 15 %, seuil de précaution provisoire. Vérifiez que les relevés proviennent du même drone. [Méthode et résultats des quatre séries](doc/activation-conseils-v1.md#comparateur-de-balayages-de-réglage).

### Retard et effort (1.1-AI · 1.1.0.dev36)

Dans **Avant / Après → Balayages de réglage → Retard et effort**, sélectionnez une série et un axe. Chaque colonne décrit une session et un mode à partir de 15 % de gaz. Comparez **RMS avant alignement** et **RMS résiduelle** sur les mêmes trames. La première ligne d’erreur inclut aussi les fins de plage, où un incident peut peser lourd.

Sur la série FF en roulis, le retard apparent passe de 16 à 4 ms entre les deux extrêmes. L’erreur résiduelle passe de 4,17 à 3,33 °/s. Pour interpréter cet écart, vérifiez aussi l’effort D, les vibrations entre 80 et 300 Hz, les rebonds possibles et les limites moteur. Le tableau reste descriptif. [Méthode et résultats par session](doc/activation-conseils-v1.md#retard-résidu-et-effort).

### Retard et effort dans le Tuning Advisor (1.1-AJ · 1.1.0.dev37)

Ouvrez **Diagnostic** et choisissez un contrôle des arrêts, du feedforward ou des filtres. Sur les passages Acro à partir de 15 % de gaz, l’Advisor compare l’erreur de suivi avant et après alignement temporel. Vous pouvez ainsi voir si le décalage explique une grande partie de l’écart ou si l’erreur persiste. Si les commandes varient trop peu, le conseiller invite à refaire la mesure.

Dans **Réglages**, consultez les détails de D ou des filtres pour retrouver les niveaux de bruit, les rebonds et les limites moteur disponibles. En mode expert, le lien vers le plus long segment Acro admissible ouvre les courbes. Le rapport HTML reprend le bilan de l’axe choisi. Ces observations guident les vérifications et ne valident aucune nouvelle cible chiffrée. [Critères et résultats par firmware](doc/activation-conseils-v1.md#interprétation-du-suivi-dans-le-tuning-advisor).

### Un pic change-t-il les réglages proposés ? (1.1-AK · 1.1.0.dev38)

Dans **Diagnostic**, utilisez **Voir le pic sur les courbes** pour examiner la portion de vol écartée lors du second calcul. Le premier calcul conserve toutes les données Acro de la sélection. Le second permet de vérifier si un bref écart de suivi ou un pic du terme D influence les conseils.

Dans les **Réglages** et le rapport HTML, chaque piste indique si elle reste identique, dépend d’un autre axe, change ou disparaît hors pic. Si elle change ou disparaît, vérifiez un autre vol avant de modifier le drone. Une piste inchangée conserve son niveau de confiance. [Méthode et résultats sur les vols du dépôt](doc/activation-conseils-v1.md#sensibilité-des-conseils-à-un-pic).

### Les suggestions se répètent-elles sur plusieurs vols ? (1.1-AL · 1.1.0.dev39)

Importez plusieurs fichiers et associez-les au même profil dans **Mes drones**. Sélectionnez le vol de référence dans **Mes vols**, puis ouvrez **Réglages → Historique du réglage → Suggestions sur plusieurs vols**. Le calcul porte sur les sessions Acro entières, hors CHIRP. Vous pouvez l’annuler.

Le tableau supérieur regroupe les pistes de faible confiance du vol actif, tous axes confondus. Cliquez sur un paramètre pour retrouver les plages par session et les motifs d’exclusion. **1 / 2** signifie qu’un seul des deux autres fichiers comparables reproduit la piste, y compris hors pic. Un tiret indique qu’aucun autre fichier ne permet la comparaison. Une piste répétée reste à vérifier en vol. [Critères et exemple AOS Mini](doc/activation-conseils-v1.md#répétition-des-pistes-sur-plusieurs-vols).

### Les gestes sont-ils comparables ? (1.1-AM · 1.1.0.dev40)

Dans **Suggestions sur plusieurs vols**, choisissez un réglage puis un autre vol à configuration identique dans le tableau du bas. Cliquez sur **Vérifier les gestes**. Vous pouvez aussi examiner un vol où la piste est absente.

Lisez les valeurs dans le sens **vol actif → vol sélectionné**. Chaque ligne donne le nombre de paires d’arrêts et les médianes de rebond, de stabilisation, d’erreur de suivi et de bruit D. Sélectionnez un axe pour examiner les arrêts retenus ou refusés. **Comparer les gestes** superpose les consignes et les gaz.

Deux vols peuvent produire la même suggestion avec peu de gestes comparables. Avant de modifier le drone, recherchez des manœuvres de même sens, d’amplitude et de durée voisines, à gaz similaires. [Méthode et exemple AOS Mini](doc/activation-conseils-v1.md#gestes-comparables-à-réglages-identiques).

### Les mesures se répètent-elles à réglages identiques ? (1.1-AN · 1.1.0.dev41)

Dans **Réglages → Historique du réglage → Suggestions sur plusieurs vols**, sélectionnez une piste puis **Variabilité entre fichiers**. Choisissez un axe. Le tableau du haut compare le vol actif aux autres fichiers sur les seuls arrêts retrouvés dans toutes les sessions admissibles. Celui du bas détaille les mesures par session.

Avec un seul autre fichier, vous pouvez comparer les médianes. La plage observée apparaît à partir de deux autres fichiers et l’intervalle estimé à partir de huit si ses bornes diffèrent. Si aucun arrêt n’est commun, utilisez **Vérifier les gestes** pour examiner les vols deux par deux. [Méthode et limites](doc/activation-conseils-v1.md#variabilité-entre-fichiers-sur-les-arrêts-communs).

### Quelle baisse rechercher au prochain essai ? (1.1-AO · 1.1.0.dev42)

Dans **Suggestions sur plusieurs vols → Variabilité entre fichiers**, choisissez un axe puis cliquez sur une mesure du tableau supérieur. L’**écart absolu médian** indique de combien cette mesure s’écarte habituellement du vol actif, à réglages identiques et sur les mêmes gestes.

Avec au moins huit autres fichiers et un intervalle dont les bornes diffèrent, saisissez la **baisse minimale souhaitée**. Le logiciel retient le plus élevé de votre minimum et de la borne supérieure estimée pour l’écart médian. Par exemple, pour une borne de 1,2 °/s et un minimum de 2 °/s, recherchez une baisse supérieure à 2 °/s. Pour le rebond, passer de 5 % à 3 % représente une baisse de 2 points.

Ce repère aide à préparer la comparaison. Il ne valide aucun réglage. Les minimums restent disponibles par axe et par mesure jusqu’à la fermeture de la fenêtre. [Calcul et limites](doc/activation-conseils-v1.md#préparer-un-seuil-de-baisse-utile).

### Pourquoi cette configuration est-elle mieux classée ? (1.1-AP · 1.1.0.dev43)

Dans **Réglages → Historique du réglage → Tendances multivols → Classement par objectif**, sélectionnez une configuration ayant un score puis cliquez sur **Détail du score**. Si plusieurs fichiers partagent cette configuration, choisissez le vol à examiner dans la liste.

La colonne **Δ** donne la différence entre le vol sélectionné et le vol actif. La colonne **Contribution** indique les points gagnés ou perdus pour l’objectif choisi. Un bruit D réduit peut ainsi compenser un rebond plus important. Vérifiez aussi l’alerte de limite moteur et les autres réglages modifiés.

Le **seuil d’écart** compare la différence absolue aux écarts observés à réglages identiques, lorsque les répétitions le permettent. Un tiret indique qu’aucun seuil ne s’applique. [Calcul, seuils et exemple AOS Mini](doc/activation-conseils-v1.md#détail-du-score-par-objectif).

### Premier vol

**Découvrir un vol exemple** charge le journal réel `data/blackbox/chirp/20250907_aosmini_00.bbl`. Avec un exécutable autonome, placez ce dossier à côté du binaire ou choisissez directement un journal. Les fichiers de vol ne sont pas inclus dans le binaire. **Comment enregistrer un vol ?** explique comment récupérer son premier fichier.

En mode guidé, PID Tune privilégie une session avec une horloge valide et des passages Acro libre hors CHIRP, puis un décodage sans réserve. À priorité égale, il conserve l’ordre d’import. Le mode expert continue de sélectionner la première session contenant des trames.

L’analyse se lance sur la session sélectionnée et continue si vous changez de page dans le mode guidé. **Vue générale** indique son avancement et les réserves éventuelles. **Annuler** interrompt le calcul et **Relancer** le reprend depuis le début. Si un fichier ne peut pas être lu, sélectionnez **Choisir un autre journal** ou passez à une autre session dans **Mes vols**.

### Bilan du vol (1.1-C)

La **Vue générale** reprend les [maquettes](doc/maquettes/index.html) avec les mesures de la session active. Le bandeau suit l’ordre des contrôles visibles du Tuning Advisor. **Examiner ce contrôle** ouvre la carte de diagnostic correspondante avec les mesures déjà calculées. Le nombre de contrôles tient compte des axes. Une même vibration détectée sur trois axes peut ainsi correspondre à trois contrôles.

Les cinq lignes regroupent les arrêts, le suivi et les reprises de gaz, les vibrations liées au régime moteur, la marge moteur à gaz bas et le filtrage. Cliquez sur une ligne pour consulter le contrôle, une mesure ou les informations du journal. **Votre parcours** permet de consulter les données, le diagnostic, les réglages et la comparaison. Sur une fenêtre étroite, ce panneau se trouve sous le bilan.

| Indication | Interprétation |
|---|---|
| À examiner | Une observation justifie une vérification. |
| À revoir ensuite | Un autre contrôle doit être traité en premier. |
| Mesuré | Le chiffre décrit les mouvements observés sans qualifier le réglage. |
| Sans écart | Tous les contrôles de cette ligne sont disponibles et sans écart sur les trois axes. |
| Partiel ou non évalué | Une partie des données manque ou certains contrôles sont masqués. |

Le bouton de qualité du journal affiche la durée, la cadence, la couverture et les avertissements. Le mode expert conserve la chronologie, les mesures par axe et le choix de bande gyro. Aucun score global ni réglage numérique supplémentaire n’est déduit du bilan.

### Diagnostic guidé et Tuning Advisor (1.1-D)

Le sélecteur classe les contrôles visibles du vol par priorité et par axe. Le bilan, le menu **Diagnostic** et le bouton **Voir le diagnostic associé** de la page Réglages donnent accès aux mêmes cartes. Les mesures portent sur les passages Acro libre de la session active, indépendamment du zoom des courbes.

- **Arrêts** — chaque barre représente un arrêt complet. Les barres orange signalent la présence du critère. Cliquez sur une barre ou sélectionnez un instant pour changer de passage. Le premier arrêt est celui choisi comme exemple par l’Advisor. Le graphique compare la consigne au gyroscope ou montre les extrêmes des commandes moteur.
- **Vibrations et filtres** — le spectre affiche une fenêtre représentative du pic lié au régime. Le retard et l’atténuation utilisent les fréquences évaluables. La proportion affichée concerne des plages de régime ou des fréquences, jamais une probabilité de panne.
- **Réglage Betaflight** — la valeur actuelle vient de l’en-tête du journal. Un gain proposé à faible confiance porte une mention explicite. Les contrôles bloqués renvoient à leurs prérequis. **Voir les réglages concernés** sélectionne le paramètre principal dans la table du journal.

**Voir les preuves** ouvre le détail technique du contrôle et conserve l’arrêt choisi. **Alt+7** conserve l’accès direct à l’Advisor détaillé, notamment depuis une sélection en mode expert. Aucune commande n’est envoyée au drone.

### Réglages guidés (1.1-E)

Choisissez **PID et Feedforward**, **Filtres et RPM** ou **Gaz et moteurs**, puis l’axe à examiner. La fiche de la ligne sélectionnée explique le rôle du réglage, la décision et la prochaine vérification. Pour les réglages communs aux trois axes, l’axe sélectionne les observations du diagnostic. Le mode expert conserve la table brute du journal.

- **Actuel** reprend les paramètres du journal. Un tiret signale une valeur manquante ou inexploitable. Le ralenti dynamique est exprimé en tours par minute.
- **Cible** présente la valeur indicative en orange avec la mention **Confiance faible**, ou la plage qualifiée en vert. Un tiret signifie que l’Advisor ne propose aucune valeur.
- **Bloqué** indique les contrôles à examiner en premier. **Voir le diagnostic associé** revient au contrôle lorsqu’il est disponible. **Préparer le prochain vol** crée un plan pour la ligne sélectionnée.

### Avant / Après (1.1-F)

Importez les deux journaux avec **Ctrl+O**, en une ou deux fois. Avec deux imports successifs compatibles, le vol précédent sert de référence A et le nouveau de vol B, sauf si une autre référence est mémorisée. Choisissez A comme référence et B comme essai, puis l’axe à étudier. Si les profils ne suffisent pas à reconnaître le drone, vérifiez les fichiers avant de cocher la confirmation. Deux profils distincts empêchent la comparaison guidée. Le bouton des écarts ouvre le détail des réglages, y compris les champs non comparables.

**Comparer A et B** rapproche les arrêts Acro libre dans le même sens et le même régime de gaz. Les limites sont de 20 % sur le pic de consigne, 30 ms sur la durée et 10 points sur les gaz. Le classement utilise les entrées avant l’arrêt. Les gestes et paires exclus sont écartés. Les paires admissibles sont retenues par distance croissante, sans réutiliser un arrêt.

- Les deux courbes montrent la vitesse angulaire médiane orientée dans le sens du geste, de 100 ms avant le retour au neutre à 150 ms après. Seul le tracé est rééchantillonné à 1 ms.
- Les cartes résument les médianes par vol. Le rebond est le pic de vitesse inverse rapporté au pic de consigne. L’erreur de suivi est la valeur RMS sur les 150 ms suivantes. La stabilisation exige au moins 40 ms dans une bande de ±20 °/s. L’indice D est la valeur RMS brute entre 100 et 400 Hz sur les 250 ms du tracé.
- Une mesure manquante sur une paire rend la carte indisponible. Les variations sont relatives à A et restent indéfinies si A vaut zéro. Une différence observée ne prouve pas l’effet d’un réglage.

**Prendre B comme référence** place B dans le sélecteur A et mémorise ce choix localement. **Préparer un vol de contrôle** reprend les observations de la comparaison et donne accès aux fiches avec A et l’axe sélectionné. **Mode avancé** conserve l’analyse multivol.

### Navigation, aide et références (1.1-G)

Le sélecteur en haut à gauche indique le profil confirmé ou le nom du drone inscrit dans le journal. Son infobulle précise la source du nom, le fichier, la session et la version complète de Betaflight. Ouvrez-le pour changer de vol, gérer vos drones ou importer d’autres journaux. **Mes vols** affiche les mêmes sessions, y compris les erreurs de lecture.

**Mode guidé** et **?** expliquent la page en cours et proposent une action pour continuer. **Guide du pilote** ou **F2** ouvre les exemples et exercices hors ligne. Pour ouvrir les outils techniques, choisissez **Mode expert** en bas à gauche. En mode guidé, **Accès · F1** permet aussi d’exporter le rapport JSON.

**Retrouver une référence** — importez le journal de référence et le nouveau vol. PID Tune identifie la référence par l’empreinte du fichier et la position de la session, même si le fichier a changé de nom. Le choix reste local dans `explorer.ini`, avec une référence par profil confirmé et une référence commune pour les vols sans profil. Aucun fichier de vol n’est copié.

- Pour un profil confirmé, le vol mémorisé reprend la place A quand il est ouvert avec le même profil.
- Sans profil, la présélection utilise le nom du drone pour rapprocher les journaux. Vérifiez leur origine et confirmez le même drone à chaque nouvelle paire.
- **Oublier la référence** retire cette préférence. Les journaux, les associations de profils et les fiches de contrôle restent intacts.

### Lire les courbes d’arrêt (1.1-H)

Dans **Diagnostic**, choisissez **Rebond candidat** et un axe. Le tracé commence jusqu’à 100 ms avant le retour au neutre et s’arrête à la fin de la mesure. La consigne est en pointillés bleus et la vitesse du drone en orange. Les deux courbes sont orientées dans le sens du geste, y compris pour une rotation initialement négative. Sous zéro, le drone tourne en sens inverse.

- **0 ms** marque le retour au neutre. La zone teintée situe les 60 premières millisecondes. Elle sert de repère visuel et ne définit aucun seuil de diagnostic.
- Le cercle orange marque le pic inverse de l’arrêt sélectionné si l’Advisor y a détecté un rebond possible. Le pourcentage médian rapporte les pics inverses aux pics de consigne sur tous les arrêts complets évalués pour cet axe.
- **Après le neutre** agrandit la partie à droite de zéro. Survolez le graphique ou placez-y le focus avec **Tab** et utilisez **←** et **→** pour lire les deux vitesses au même instant. **Échap** efface le curseur.

Dans **Avant / Après**, choisissez les courbes médianes ou une paire d’arrêts. Les deux temps du sélecteur sont relatifs au début de chaque journal. Les quatre indicateurs et le bilan restent ceux de toutes les paires. La comparaison porte sur les 150 ms suivant chaque retour au neutre, contre 250 ms pour les arrêts complets du diagnostic.

### Préparer le prochain vol (1.1-I)

Dans **Réglages**, sélectionnez une ligne et un axe, puis **Préparer le prochain vol**. Le plan résume la décision, les vérifications avant le départ, les gestes à enregistrer et les mesures à comparer au retour. Le plan rappelle le niveau de confiance et les contrôles prioritaires. En l’absence de suggestion, il propose de conserver les réglages. Pour un gain qualifié, il reprend la plage et le premier essai du Tuning Advisor.

- **Copier le plan** place le texte dans le presse-papiers, avec le nom du fichier et le numéro de session. Le logiciel ne modifie aucun réglage du drone.
- **Ouvrir les fiches** présélectionne le contrôle indiqué et l’axe quand une vérification est disponible. Un prérequis peut être prioritaire sur le gain choisi. L’enregistrement de la fiche reste manuel.
- **Utiliser ce vol comme A** ouvre **Avant / Après** avec le vol actif en A pour cette comparaison. La référence mémorisée reste inchangée. Le bouton **Comparer les vols A et B** conserve les sélections existantes. Les deux parcours affichent sous les sélecteurs la valeur du réglage choisi pour chaque journal. La sélection du réglage revient au gain D lors d’un nouvel import ou d’un changement de session active.
- Dans **Avant / Après**, **Préparer un vol de contrôle** aide à répéter la comparaison. Le plan signale les changements multiples et une éventuelle hausse de l’indice de bruit du terme D. La fiche de contrôle des arrêts prend A comme référence.

### Exporter le bilan du vol en HTML (1.1-J)

Une fois l’analyse terminée, ouvrez **Accès · F1 → Exporter le bilan du vol en HTML**. Le rapport est un fichier autonome avec graphiques intégrés. Il se consulte hors ligne sur ordinateur ou téléphone. Utilisez la commande d’impression du navigateur pour l’imprimer ou l’enregistrer en PDF.

- **Vue générale** reprend les caractéristiques de la session active, ses réserves et les priorités du bilan. Si le journal est inexploitable pour le suivi, le rapport l’indique.
- **Diagnostic** reprend le contrôle et le passage sélectionnés, avec le graphique complet sans curseur, ainsi que l’état des contrôles visibles par axe.
- **Réglages** reprend les trois familles de paramètres de l’axe sélectionné dans cette page et le plan de la ligne choisie. Les règles de validation des cibles sont identiques à celles du bureau.
- **Avant / Après** contient la dernière comparaison terminée si la session active est A ou B. Le tracé respecte le choix entre médianes et paire individuelle. Les indicateurs restent ceux de toutes les paires.

Le rapport inclut les noms des journaux, le nom du drone inscrit dans le fichier, le firmware et les valeurs de réglage. Vérifiez ces informations avant de le partager. L’export JSON de l’import reste disponible sous **Accès · F1 → Exporter le rapport**.

### Historique du réglage (1.1-K)

Dans **Réglages**, choisissez un axe et une ligne, puis ouvrez **Historique du réglage**. Associez les journaux au même profil dans **Mes drones** pour retrouver les valeurs enregistrées lors des imports précédents. Deux profils de même nom restent séparés.

- Les dates proviennent des journaux. Les horodatages avec fuseau sont convertis en UTC. Les vols sans date apparaissent en dernier. Vérifiez l’horloge du drone avant de déduire un ordre de vol.
- Sélectionnez une autre session puis **Comparer les réglages** pour examiner les écarts avec le vol actif, même sans les fichiers d’origine.
- Si les deux sessions figurent dans **Mes vols**, **Avant / Après** place la ligne sélectionnée en A et le vol actif en B, en conservant l’axe et le réglage. La référence mémorisée reste inchangée. Un changement de valeur ne suffit pas à démontrer une amélioration.

### Tendances multivols (1.1-L)

Importez au moins deux vols associés au même profil. Dans **Réglages**, sélectionnez une ligne et un axe, puis **Historique du réglage → Tendances multivols**. Seules les sessions de ce profil présentes dans l’import sont analysées. Les vols sans date apparaissent en dernier.

Chaque ligne rapproche la valeur enregistrée du réglage et les médianes de rebond, de stabilisation, d’erreur de suivi et de bruit D. Les unités et fenêtres de mesure sont celles de la page **Avant / Après**. Les barres ont une échelle propre à chaque colonne. Si une mesure manque sur un seul des arrêts retenus, la médiane correspondante reste indisponible.

- **Tous les arrêts** résume les arrêts exploitables de chaque vol en Acro libre. Le type et le nombre des gestes peuvent varier.
- **Gestes communs au vol actif** apparie séparément chaque vol au vol actif selon les critères A/B, sans réutiliser un arrêt dans la même paire de vols. Seuls les gestes du vol actif retrouvés dans tous les vols sont conservés. Le choix du vol actif peut donc changer les résultats. Si un vol ne fournit aucun geste compatible, essayez une comparaison A/B ou un autre axe.

En dessous de cinq gestes communs, un message invite à répéter les manœuvres. Ce repère de lecture ne constitue pas un seuil de validation statistique. Les tendances restent descriptives et ne déclenchent aucune recommandation de réglage.

### Asymétries des arrêts (1.1-M)

Dans **Diagnostic → Comparer les deux sens**, choisissez **Roulis**, **Tangage** ou **Lacet**. Une seule session suffit. Les signes positif et négatif suivent la consigne Betaflight de l’axe choisi. L’analyse prend les passages Acro libre du vol actif, indépendamment du zoom.

- Les paires réunissent un arrêt positif et un arrêt négatif, selon les mêmes limites de vitesse, durée et gaz que dans **Avant / Après**. La sélection repose sur les commandes précédant l’arrêt. Les deux fenêtres d’une paire ne doivent pas se chevaucher. Les exclusions sont respectées et chaque arrêt ne sert qu’une fois.
- Les cartes donnent les médianes de chaque sens sur les paires retenues. Pour l’écart, le logiciel soustrait la mesure négative de la mesure positive dans chaque paire, puis prend la médiane des différences. L’écart de rebond est exprimé en points de pourcentage. Une mesure incomplète donne un tiret.
- Les courbes sont orientées dans le sens du geste et alignées au retour au neutre. Sélectionnez une paire pour examiner les deux passages et leurs instants dans le journal. Les cartes conservent le bilan de toutes les paires.
- Sous cinq paires, le logiciel invite à répéter les gestes. Ce repère ne valide aucune asymétrie. Les écarts ne permettent pas à eux seuls de diagnostiquer un défaut ou de modifier les PID.

### Propwash et variations de gaz (1.1-N)

Dans **Diagnostic → Propwash**, examinez les baisses et les reprises de gaz du vol actif en Acro libre. Le sélecteur présente les oscillations transitoires en premier, puis les oscillations prolongées. Changez d’axe pour retrouver le même instant lorsqu’il est disponible. Un passage peut apparaître sur plusieurs axes.

- **Lire le graphique** — le zéro marque une variation d’au moins 20 points de gaz en 200 ms. La zone teintée correspond aux 250 ms suivantes. Les courbes montrent la consigne et le gyroscope en °/s ainsi que les gaz en pourcentage. Les cartes comparent la puissance gyro de 20 à 90 Hz avant, juste après et entre 250 et 500 ms. Une fenêtre manquante ou irrégulière empêche de conclure.
- **Comparer au fond** — la référence est le 75ᵉ percentile d’au moins huit fenêtres de 250 ms sans chevauchement, hors variations détectées. Les gaz y varient de moins de 10 points, leur moyenne est à ±10 points de la moyenne après le changement et la consigne de l’axe reste dans ±40 °/s. Les passages exclus manuellement restent hors des témoins.
- **Interpréter** — le repérage expérimental exige une puissance après variation d’au moins 25 (°/s)² et au moins quatre fois la puissance initiale et le fond. Une autre variation proche, une consigne dépassant ±40 °/s sur cet axe ou une puissance de consigne avant ou après supérieure au quart de la puissance gyro après empêchent de retenir un candidat. Une baisse de puissance d’au moins 50 % dans la dernière fenêtre signale un épisode transitoire. Sinon, le signal reste classé comme prolongé.
- **Limites** — des gaz similaires ne garantissent pas le même régime moteur, la même trajectoire ou le même écoulement d’air. Le journal seul ne permet pas de confirmer le propwash, une cause mécanique ou une erreur de réglage. Ce diagnostic ne modifie aucune recommandation PID ou filtre.

### Conseils liés aux mesures (1.1-O)

Dans le bandeau **Tuning Advisor** au bas du diagnostic, choisissez le paramètre à examiner puis **Voir le réglage**. La liste affiche la valeur enregistrée sur le vol actif et la décision de l’Advisor. Survolez une ligne du menu pour lire sa justification.

- **Propwash** — une oscillation transitoire donne accès au gain D, au premier filtre passe-bas du terme D et à Anti-Gravity. Une oscillation prolongée ou un fond élevé oriente vers les filtres RPM, Gyro LPF 2 et Dynamic Notch. Une commande simultanée, des variations rapprochées ou des données insuffisantes ne déclenchent aucun raccourci.
- **Comparer les deux sens** — dès qu’une paire est disponible, examinez les gains D et P ou la limite moteur. L’écart porte sur les paires de l’axe choisi. Répétez les gestes avant de conclure.
- **Tendances multivols** — dans **Gestes communs au vol actif**, retrouvez le réglage étudié et comparez le rebond médian du vol actif aux autres vols. Sans geste commun, le bandeau reste masqué.

La fiche **Réglages** conserve la mesure et la vérification proposée dans le plan du prochain vol et dans le rapport HTML. Le contexte disparaît en changeant de ligne, d’axe, de famille, de session ou en relançant l’analyse. Ces mesures exploratoires ne valident aucune nouvelle cible. Les prérequis, blocages et fourchettes de l’Advisor restent applicables.

### Fourchettes multivols (1.1-P)

Dans **Réglages → Historique du réglage → Tendances multivols → Fourchettes**, sélectionnez un gain ou un filtre passe-bas. Importez au moins deux journaux associés au même profil. Le tableau affiche la valeur, l’écart au vol actif, le nombre de gestes communs et les éventuels changements simultanés. Survolez la dernière colonne pour identifier les paramètres modifiés.

- Les répétitions à réglages enregistrés identiques permettent de lire le minimum et le maximum des rebonds médians par fichier sur les gestes communs. Cette étendue décrit les vols examinés. Les sessions du même fichier ne fournissent pas de répétitions indépendantes.
- Une valeur isolée signifie que seul ce paramètre diffère parmi les réglages enregistrés et comparables. Le matériel non renseigné et les options absentes du journal restent à vérifier. Le vol actif sert de référence visuelle et ne participe pas aux essais de validation.
- Pour les filtres PT statiques, la plage de simulation limite le retard supplémentaire à 0,1 ms et la perte d’atténuation à 0,5 dB. Seule une calibration contrôlée et confirmée sur les trois axes peut fournir une cible validée en Hz.
- Les registres de calibration livrés sont vides. Les imports locaux ne les alimentent pas. Une valeur observée, même répétée, ne suffit pas à autoriser un essai.

### Calibration personnelle (1.1-Q)

Dans **Mes drones**, associez les vols au même profil. Sélectionnez votre vol de référence dans **Mes vols**, puis une ligne P, D, D Max ou passe-bas PT statique dans **Réglages**. Ouvrez **Calibration personnelle**. Pour documenter une valeur B, prévoyez au moins sept fichiers distincts, dont la référence qui reste à part.

1. **Répétition A/A** — Deux vols aux réglages de référence permettent de mesurer les écarts naturels.
2. **Calibration A/B** — Comparez un nouveau vol de référence A à un vol B où seul le réglage choisi varie parmi les paramètres enregistrés.
3. **Validation A/B** — Reproduisez cette comparaison avec deux autres fichiers et la même valeur B.

Chaque paire exige par défaut cinq gestes appariés par axe, sur les trois axes pour un filtre commun. Le seuil est modifiable jusqu’au premier enregistrement. Vérifiez aussi les conditions de vol et le matériel. L’assistant affiche les écarts du second vol par rapport au premier, y compris les dégradations.

Pour reprendre après un autre import, ouvrez le même journal de référence avec les nouveaux fichiers et sélectionnez la même session et le même réglage. Les paires restent sur cet ordinateur. Une modification des associations ou des exclusions peut écarter une paire. Ses fichiers restent réservés dans ce dossier. La collecte ne déclenche aucune recommandation automatique.

### Bilan de calibration (1.1-R)

Ouvrez **Réglages → Calibration personnelle → Bilan de calibration** et choisissez une valeur B observée. Le bilan compare séparément chaque axe et chaque mesure. La colonne A/A donne le plus grand écart absolu observé à réglages constants. Les deux colonnes A/B montrent les écarts signés entre les vols, du minimum au maximum.

- **Gain reproduit** signifie que chaque essai de calibration et de validation dépasse le repère A/A dans le sens favorable. Le critère principal est l’erreur RMS pour P, le rebond pour D et D Max, la puissance D pour les filtres statiques sur les trois axes.
- **Dégradation** signale qu’au moins un essai dépasse ce repère dans le sens défavorable, y compris sur une autre mesure. Les axes concernés apparaissent en premier. La marge moteur est la seule mesure pour laquelle une hausse est favorable.
- **À compléter** indique qu’une étape manque. Ajoutez la paire demandée dans l’assistant. Une seule répétition A/A donne un repère fragile.

Ce bilan descriptif ne détermine ni la meilleure valeur ni la signification statistique des écarts. Il ne modifie aucune cible de l’Advisor.

### Intervalles de confiance multivols (1.1-Z · 1.1.0.dev27)

Dans **Réglages → Calibration personnelle → Bilan de calibration → Intervalles de confiance**, choisissez une valeur B. Pour chaque axe et chaque mesure, la première ligne donne la médiane des écarts. La seconde donne son intervalle de confiance approximatif à 95 %. Le nombre de paires indépendantes figure en tête de colonne.

- **Répétitions A/A** — La médiane des écarts absolus décrit la variation habituelle entre deux vols à réglages identiques. Le verdict continue d’utiliser le maximum observé.
- **Calibration et validation A/B** — Chaque colonne conserve le signe de B − A. Par exemple, une médiane de −2 °/s pour le rebond indique un rebond généralement plus faible en B. Si l’intervalle contient zéro, les données restent compatibles avec une absence de variation.
- **Tendances multivols → Fourchettes** — Pour les réglages identiques, l’étendue observée inclut le vol actif. Le calcul de l’incertitude sur le rebond médian utilise uniquement les autres fichiers comparables, sur les gestes communs. Le rebond y est exprimé en pourcentage de la consigne.

Le calcul exige au moins **8 paires par colonne**, ou **8 fichiers de répétition hors vol actif** dans les tendances. Un tiret remplace les bornes si l’effectif est insuffisant ou si les deux limites coïncident. Multiplier les gestes dans un seul vol n’augmente pas cet effectif. Ces estimations exploratoires ne qualifient aucun réglage et ne modifient aucune suggestion. [Méthode et limites](doc/activation-conseils-v1.md#intervalles-de-confiance-multivols-11-z).

### Un changement apporte-t-il un gain utile ? (1.1-AA · 1.1.0.dev28)

Ouvrez **Réglages → Calibration personnelle → Bilan de calibration → Gain utile**. Avant d’enregistrer la première validation, indiquez le gain minimal qui vous importe pour chaque mesure, puis cliquez sur **Enregistrer**. Les seuils sont communs aux valeurs B du dossier et, pour un filtre, aux trois axes. Ils se figent à la première validation. Les dossiers déjà validés sans seuil personnel restent en comparaison A/A seule.

Chaque champ représente une **amplitude positive**, dans l’unité de la mesure. Pour le rebond ou l’erreur RMS, saisissez la baisse recherchée en °/s. Pour la puissance D, saisissez une baisse en unités D au carré. Pour la marge moteur, saisissez une hausse en points. Laissez le tiret ou revenez à zéro pour ne pas fixer de minimum personnel.

Par exemple, si la variation A/A atteint 1,2 °/s et que vous souhaitez réduire le rebond d’au moins 2 °/s, le seuil retenu est 2 °/s. Une baisse médiane de 2,5 °/s reste incertaine si l’intervalle de validation chevauche ce seuil. Consultez **Intervalles de confiance** pour voir les bornes et les effectifs.

Le tableau donne une lecture par mesure. Un gain utile sur le rebond peut coexister avec une dégradation de la marge moteur. Vérifiez le bilan complet avant de conclure. Cette analyse exploratoire ne crée aucune cible PID ou filtre. [Méthode et limites](doc/activation-conseils-v1.md#gain-utile-11-aa).

### Classement par objectif (1.1-AB · 1.1.0.dev29)

Pour comparer vos configurations, ouvrez au moins deux journaux puis associez-les au même profil dans **Mes drones**. Dans **Réglages**, sélectionnez l’axe et le paramètre à examiner. Choisissez ensuite **Historique du réglage → Tendances multivols → Classement par objectif**.

1. Choisissez **Polyvalent**, **Freestyle**, **Racing**, **Cinématique** ou **Longue distance**. Les poids sous les noms des mesures indiquent les priorités du profil. Le calcul porte sur les arrêts communs de l’axe choisi.
2. Repérez le score le plus élevé, puis lisez les mesures et les alertes. Le vol actif sert de référence à zéro avant regroupement. Le score exprime un compromis en points, sans unité physique. Une marge moteur minimale nulle entraîne un avertissement de faible confiance. Le profil Longue distance ne prédit pas l’autonomie.
3. Survolez le nom du vol pour voir les fichiers regroupés sous les mêmes réglages. Sélectionnez une autre configuration et cliquez sur **Comparer les réglages** pour examiner les changements simultanés. Si une seule configuration est comparable, aucun rang n’est attribué.

Pour examiner des essais contrôlés, ouvrez **Calibration personnelle → Bilan de calibration → Classement par objectif**. Ce second tableau compare les valeurs B d’un même réglage. Seuls les gains utiles reproduits sur tous les axes requis rapportent des points. Un double-clic sur la valeur B ouvre les résultats **Gain utile** correspondants. Les deux tableaux utilisent des scores différents et n’activent aucune proposition dans l’Advisor.

[Poids, calcul et exemples sur les vols réels](doc/activation-conseils-v1.md#classement-par-objectif-11-ab).

### Influence des vols (1.1-S)

Dans **Réglages → Calibration personnelle → Bilan de calibration**, choisissez la valeur B puis ouvrez **Influence des vols**. Chaque ligne simule le retrait d’une paire complète. Sélectionnez-la pour voir quels axes et quelles mesures changent de conclusion. Survolez les noms de fichiers pour distinguer deux journaux homonymes.

- **Verdict modifié** indique que la conclusion globale dépend de cette paire. Une répétition A/A très variable peut par exemple masquer une perte de marge moteur. Le bandeau du bilan signale ce risque.
- **Lecture modifiée** indique qu’une conclusion par mesure change même si le verdict global reste le même.
- **Étape manquante** indique que le retrait prive le bilan de sa seule paire pour cette étape. Pour rendre tous les retraits comparables, prévoyez deux paires par étape pour la valeur étudiée, soit douze fichiers distincts en plus de la référence.

Aucun fichier n’est écarté par la simulation. Conservez les résultats défavorables et vérifiez les conditions des vols concernés. La stabilité du verdict ne suffit pas à autoriser un réglage.

### Préparer le prochain vol depuis le bilan (1.1-T)

Dans **Réglages → Calibration personnelle → Bilan de calibration**, sélectionnez la valeur observée puis **Préparer le prochain vol**. La fiche rappelle la référence, la prochaine paire à réunir, les axes concernés, le minimum de gestes appariés et le chemin pour reprendre la collecte. **Copier le plan** permet de conserver la fiche hors de l’application.

La prochaine étape nécessite deux fichiers distincts. Le total indiqué dans la fiche correspond à l’ensemble des fichiers restant à réunir pour disposer de deux paires par étape. Par exemple, après une répétition et une calibration, recherchez d’abord deux journaux pour la validation. Il reste alors huit fichiers à réunir au total, dont ces deux journaux.

La valeur B est celle des journaux étudiés. Le plan ne demande pas de la programmer. Si le bilan détecte une dégradation, même après retrait simulé, **Voir les vérifications** indique quelle mesure examiner. Ce bouton permet aussi de relire les conclusions une fois la collecte terminée.

### Trouver les vols du plan (1.1-U)

Après un nouvel import, ouvrez la même session de référence et le même réglage. Dans **Calibration personnelle → Bilan de calibration**, sélectionnez la valeur B si elle existe, puis ouvrez **Trouver les vols du plan**. L’onglet est disponible quand le bilan prévoit une collecte.

Le tableau explique le rôle possible de chaque journal importé et les motifs de refus. Vérifiez le profil dans **Mes drones** si nécessaire. Pour une répétition A/A, les deux vols doivent reprendre les réglages de référence. Pour une validation, B doit reprendre la valeur déjà observée. Deux sessions du même fichier ne peuvent pas former une paire.

Vérifiez les sélecteurs puis cliquez sur **Utiliser cette paire**. L’assistant ouvre la bonne étape et reprend votre sélection. Contrôlez les conditions de vol avant de cliquer sur **Analyser et enregistrer la paire**. La compatibilité des réglages ne garantit pas que les journaux contiennent suffisamment de gestes comparables.

### Vérifier les gestes avant enregistrement (1.1-V)

Dans **Réglages → Calibration personnelle**, sélectionnez deux vols compatibles puis cliquez sur **Vérifier les gestes**. Le contrôle est facultatif et peut être annulé. Pour un gain, il porte sur l’axe choisi. Pour un filtre commun, il vérifie les trois axes séparément.

- **Appariés / requis** compare le nombre d’arrêts indépendants retenus au seuil du dossier. Zéro indique une absence de correspondance. Un tiret indique que le calcul n’a pas pu aboutir.
- **Manquants** compte uniquement le déficit de gestes. Même avec assez d’arrêts, une mesure absente ou une saturation moteur peut empêcher l’enregistrement.
- **Contrôle des mesures** précise le vol concerné lorsque la marge moteur, l’erreur de suivi, le bruit D ou le rebond font défaut.

Le contrôle ne réserve aucun fichier et ne fixe pas le seuil du dossier. Cliquez sur **Retour aux essais**, puis sur **Analyser et enregistrer la paire** pour recalculer et enregistrer les mesures.

### Comprendre les arrêts non appariés (1.1-W)

Dans **Réglages → Calibration personnelle → Vérifier les gestes**, cliquez sur un axe puis choisissez **Tous les arrêts**, **Non appariés** ou **Appariés**. Le détail donne le temps depuis le début de la session, le pic signé de consigne, la durée et les gaz moyens des 150 ms précédant l’arrêt. Les numéros 1 et 2 suivent l’ordre des journaux affichés en haut de la fenêtre.

Chaque paire apparaît sur deux lignes, une par vol. La colonne de droite donne le temps de l’arrêt correspondant dans l’autre vol. Le compteur du haut compte chaque paire une seule fois.

Sélectionnez un arrêt sans correspondance pour lire le conseil associé. Deux gestes peuvent être proches et rester inutilisables si la réponse est incomplète ou si un autre arrêt a déjà mobilisé la seule correspondance disponible. Les mesures de bruit et de marge moteur sont contrôlées séparément dans le tableau du haut.

### Comparer les commandes avant l’arrêt (1.1-X)

Dans **Réglages → Calibration personnelle → Vérifier les gestes**, double-cliquez sur un arrêt ou sélectionnez **Comparer les gestes**. La courbe orange continue correspond au premier vol et la courbe verte en pointillés au second. Les deux commandes sont alignées sur l’arrêt à 0 ms. Le signe indique le sens du mouvement.

Pour un arrêt apparié, la fenêtre ouvre directement la correspondance retenue. Vous pouvez choisir un autre arrêt du même axe dans la liste. Le bandeau indique alors **Comparaison manuelle**. Ce choix temporaire ne remplace aucune paire.

Le panneau de droite compare le pic, la durée, les gaz moyens et leur régime. Deux gestes de même pic et de même durée peuvent avoir des relâchements différents. L’écart RMS mesure la différence entre les deux courbes de consigne sur les 150 ms affichées. Il ne mesure pas l’erreur de suivi du drone et ne définit aucun seuil de réglage.

### Lire le retour au neutre (1.1-Y)

Dans **Réglages → Calibration personnelle → Vérifier les gestes → Comparer les gestes**, les cercles repèrent le passage à 50 % du pic propre à chaque consigne. Les deux courbes sont alignées sur leur entrée dans la zone neutre, au temps zéro. Une valeur de −65 ms indique que la consigne a franchi la moitié de son pic 65 ms avant cette entrée.

La durée de 80 à 20 % décrit la rapidité de la descente. Deux gestes peuvent avoir des durées voisines et franchir le mi-pic à des instants différents. Le résumé compare ces instants uniquement pour deux mouvements de même sens. Un tiret indique un passage absent, ambigu ou impossible à mesurer dans la fenêtre.

Ces repères décrivent la commande enregistrée. Ils ne mesurent ni le retard du gyroscope ni la réponse des PID et ne changent pas les paires retenues.

## Essayer la RC2

**Alt+7 → Synthèse** présente les contrôles par priorité et leurs prérequis. Double-cliquer sur une ligne pour examiner les preuves. Le rapport JSON expose les plages et les conflits dans `advisor.plan.synthesis`. [Guide de la RC2](doc/RC2.md) · [Qualification](doc/qualification.md#synthèse-et-validation-10-d).

Dans **Alt+7 → Gaz, I et radio**, examiner le TPA et le Low TPA, l’Anti-Gravity, l’I-Term Relax, le Dynamic Idle et le lissage RC. Sélectionner une ligne TPA pour simuler l’effet d’un taux à une position de gaz donnée. Les contrôles et les facteurs théoriques figurent dans `advisor.plan.advanced` avec `--advisor`. [Résultats et limites du lot 1.0-C](doc/qualification.md#gaz-i-et-radio-10-c).

Dans **Alt+7 → Filtres et RPM**, sélectionner un LPF gyro ou D et une piste mesurée. Choisir un objectif de retard ou d’atténuation pour obtenir une plage théorique en Hz, puis **Simuler la variante…**. Le rapport `--advisor` contient le calcul initial sous `advisor.plan.filters`. Les valeurs personnalisées restent locales au simulateur. [Résultats et limites](doc/qualification.md#filtres-et-rpm-10-b).

Dans **Alt+7 → PID et feedforward**, sélectionner un gain puis **Voir les trames** ou **Voir le contrôle**. Le [guide de test](doc/RC2.md) explique les colonnes. Aucune plage n’est encore qualifiée sur les vols réels. Consulter les [135 décisions du corpus](doc/gains-10a.csv). Pour reproduire la RC1 historique, utiliser la révision `9813749`.

## Essayer la RC et migrer depuis la bêta

Les archives autonomes de la version courante sont produites dans `dist/`. Chaque archive contient l’exécutable, la licence, le guide de démarrage de la version, le gel des candidats, les effectifs et un manifeste. Les journaux d’exemple restent dans le dépôt. La [qualification](doc/qualification.md#bêta-de-test) distingue les effectifs du développement et les scores indépendants encore indisponibles.

Avant de migrer, fermer la bêta et sauvegarder le dossier de cache entier. Essayer la RC sur une copie avec `--cache`. Les essais automatisés couvrent Linux isolé et un démarrage sous Wine. La validation sur poste graphique vierge et sous Windows natif reste ouverte.

Après compilation et vérification du binaire correspondant, lancer `python scripts/package_beta.py linux` ou `python scripts/package_beta.py win32` avec l’environnement du projet. Le workflow Bureau accepte aussi l’option manuelle `beta` sur la révision gelée. Le contrôle refuse de mélanger un ancien exécutable et de nouvelles sources.

## Application de bureau

Ouvrir `dist/PIDTune.exe` sous Windows x64 ou `dist/PIDTune` sous Linux x86-64 après construction. L’exécutable embarque Python, Qt et le décodeur. Il fonctionne hors ligne. Les binaires de `dist/` sont exclus de Git.

Déposer les fichiers sur la fenêtre ou utiliser **Ctrl+O**. Choisir une session dans la liste pour consulter sa synthèse, la répartition des trames, les segments, les réglages et le catalogue des signaux. **Exporter le rapport** enregistre le dernier lot au format JSON. L’annulation est prise en compte entre les blocs de décodage ou d’analyse. Réouvrir les mêmes fichiers réutilise les sessions terminées.

### Découvrir les quatre parcours

**F2** ouvre le guide hors ligne depuis la fenêtre principale. Choisir **Ouvrir les deux exemples AOS Mini…** puis revenir au guide pour afficher le pas-à-pas. Les deux journaux se trouvent dans [data/blackbox/chirp](data/blackbox/chirp). Si nécessaire, sélectionner ce dossier depuis le binaire. Les exercices couvrent le rebond, le régime moteur, la comparaison et la vérification d’un conseil.

Pour un essai observé, consulter le [protocole pilote](doc/parcours-pilotes.md). **Chronométrer** lance un exercice et **F8** signale la preuve. Les relevés sont facultatifs et enregistrés localement sur demande.

### Naviguer au clavier

**F1** ouvre le menu **Accès**. Les raccourcis **Alt+1** à **Alt+6** ouvrent dans l’ordre le tableau de bord, les courbes, le suivi PID, les filtres et le bruit, les événements et les diagnostics. **Alt+7** ouvre les preuves Advisor, **Alt+8** la comparaison à partir de deux sessions et **Alt+9** les drones. Dans les événements, **F3** avance et **Maj+F3** recule.

**Alt+←** remonte les onglets visités dans le vol actif. Au retour dans Courbes, l’axe, le zoom et les curseurs sont restaurés. Le changement de session efface l’historique des onglets. Chaque vol conserve sa dernière vue des courbes à la réouverture.

Le début des courbes et le temps des événements sont exprimés en secondes depuis la première trame. La durée du cadrage est en millisecondes. Survoler **Début** pour lire le temps natif en microsecondes. Le CSV conserve les deux horloges. Si le temps n’est pas strictement croissant, les courbes utilisent les numéros de trame.

### Lire le tableau de bord

Sélectionner un vol et garder **Tableau de bord** ouvert. Les réglages P/I/D et le contexte apparaissent dès la lecture. Les arrêts, les diagnostics, le gyro, le suivi puis les contrôles Advisor se complètent en arrière-plan sur toute la session Acro libre hors CHIRP. **Annuler** interrompt le calcul. **Actualiser** relance la synthèse.

Cliquer sur une mesure ou utiliser les flèches puis **Entrée**. La ligne des arrêts sélectionne le premier rebond candidat de l’axe s’il existe. La bande gyro se choisit pour les trois axes. Le survol précise le signal et le nombre de fenêtres. **Alt+1** revient au tableau depuis les autres onglets. Les contrôles Advisor restent exploratoires. [Recette sur les neuf journaux](doc/qualification.md#tableau-de-bord).

### Organiser les vols par drone

Ouvrir **Drones…** dans la barre principale, sélectionner une session puis **Nouveau…**. Vérifier les informations reprises du journal et compléter le matériel connu. Une photo locale est facultative. Chaque drone possède un identifiant distinct, même si plusieurs portent le même nom.

Sélectionner le drone et le vol puis **Confirmer l’association**. Une suggestion par nom et carte exige toujours cette confirmation. La bibliothèque conserve une copie du matériel pour cette session. Modifier ou archiver le profil conserve les associations passées et les annotations. Filtrer par drone, firmware, date ou réglage, par exemple `motor_poles=12`.

Pour corriger le calcul du régime moteur de ce vol, saisir un nombre pair dans **Pôles de la session**, puis **Enregistrer**. Vider le champ pour rétablir la valeur du journal ou, à défaut, celle du profil confirmé. Les réglages bruts restent consultables sous la liste des vols. [Recette et limites du lot 0.8-A](doc/qualification.md#bibliothèque-de-drones).

### Comparer deux configurations

Dans **Drones…**, sélectionner le vol de référence puis **Comparer les réglages…**. Choisir le vol B. La vue affiche d’abord les changements. Filtrer par famille ou rechercher une clé, y compris un ancien nom Betaflight. Sélectionner une ligne pour retrouver les sources et les valeurs brutes. **Inverser A/B** change la référence et recalcule les écarts relatifs.

Afficher **Non comparables** pour vérifier les données absentes, les alias contradictoires ou les différences de convention. Les réglages du journal, le matériel confirmé et les pôles utilisés par la carte RPM restent distincts. La même fenêtre s’ouvre depuis **Différences de réglages…** pour un geste témoin d’une autre session. [Exemple sur trois vols AOS Mini](doc/qualification.md#comparaison-des-réglages).

### Comparer deux à quatre vols

Ouvrir les journaux puis cliquer sur **Comparer…**. Cocher les sessions, choisir la référence A et ajuster les bornes en secondes depuis le début de chaque session. Choisir l’axe et la bande du spectre puis lancer **Comparer**. Les plages restent disponibles à la réouverture de la fenêtre pour le même lot.

Changer la référence pour relire les écarts ou ouvrir **Réglages…** pour vérifier les différences de configuration. **Fréquences communes** limite le transfert aux fréquences qualifiées dans tous les vols. Si une réponse manque, consulter la couverture et le motif de refus. [Méthode et exemple sur quatre vols](doc/qualification.md#comparaison-multivol).

Dans **Comparer… → Gestes…**, choisir un arrêt de la référence A. La recherche porte sur les autres vols sélectionnés, sur le même axe. L’instant de l’arrêt doit appartenir à la plage du vol. Les mesures conservent le contexte autour de cet instant. Cette recherche fonctionne même si les plages ne permettent pas de comparer les spectres. [Exemple sur deux AOS Mini](doc/qualification.md#gestes-et-corrections-de-session).

### Vérifier une modification sur un second vol

1. Depuis **Comparer… → Avant/après…**, **Fiches…** ou une carte évaluable de **Diagnostics → Preuves Advisor…**, choisir la session A, le contrôle, l’axe, le réglage examiné et le sens attendu de la mesure. Ajouter éventuellement une note. **Figer la référence A** enregistre les preuves avant de proposer B. Le contrôle utilise tout l’Acro libre, indépendamment des plages de la fenêtre multivol.
2. Après modification externe, ouvrir A et B. Retrouver la référence dans **Fiches…** et choisir **Évaluer B**. Pour apparier des arrêts, associer les deux vols au même profil confirmé dans **Drones…** avant de figer A. Vérifier les changements lus dans **Réglages figés…** et examiner la cible avec ses contreparties. Sélectionner une preuve et cliquer sur **Ouvrir dans Courbes** pour retrouver les trames.
3. **Réévaluer A** ajoute une révision avant de choisir de nouveau B. **Archiver** et **Rouvrir** conservent l’historique dans `checks.sqlite`. Les résultats restent lisibles sans les journaux ouverts. Les évolutions sont descriptives tant que les tolérances restent à qualifier.

[Recette sur les AOS Mini et limites d’interprétation](doc/qualification.md#fiches-avantaprès).

### Trouver un geste similaire

Dans **Événements**, lancer la détection puis sélectionner un arrêt et cliquer sur **Trouver un geste similaire**. La recherche commence dans la session active. Pour comparer plusieurs sessions du lot ouvert, les sélectionner puis confirmer la même machine si nécessaire. Un profil commun confirmé est reconnu automatiquement. Deux profils distincts empêchent la qualification, même si les noms sont identiques. **Voir les refus** explique les incompatibilités. Le **mode strict** divise les tolérances par deux.

Sélectionner une ligne pour examiner les écarts de consigne et de gaz, les pics plafonnés et les différences de réglages. **Ouvrir dans Courbes** affiche le vol correspondant avec un curseur sur le retour au neutre. Les cinq candidats les plus proches sont affichés par distance croissante, avec le total admissible.

**Détail du classement** superpose les trois consignes et les gaz avant l’arrêt. Le tableau décompose la distance et signale les critères hors calcul. Voir la [méthode et la recette AOS Mini](doc/qualification.md#classement-des-témoins-en-07-b).

Choisir **Comparer A/B…** pour examiner les réponses après l’arrêt. **Superposer** affiche les courbes sur les mêmes axes. **Horizon commun seul** isole la durée utilisée pour les écarts B − A. **Inverser A/B** échange les deux gestes.

**Écarter la paire** conserve chaque geste pour les autres comparaisons. Dans **Voir les refus**, choisir **Réintégrer la paire** pour annuler cette décision ou **Comparer manuellement…** pour examiner un témoin hors tolérances. Voir la [recette de comparaison](doc/qualification.md#comparaison-des-réponses-après-arrêt).

Dans **Diagnostics**, analyser la session et sélectionner un passage associé à un arrêt. La ligne sous la sélection indique le nombre de témoins admissibles dans la session et l’instant du plus proche. **Gestes témoins…** ouvre la comparaison et permet d’étendre la recherche aux autres vols de la même machine. Voir le [protocole de relecture à l’aveugle](doc/qualification.md#témoins-dans-les-diagnostics).

### Choisir le premier contrôle dans le Tuning Advisor

Ouvrir **Alt+7**. Depuis Courbes, l’Advisor reprend l’axe et le cadrage actif. Depuis le tableau de bord, sélectionner la cellule Advisor de l’axe voulu pour retrouver les mesures de la session entière. Le calcul porte sur les intersections avec les segments Acro libres. L’objectif de lacet est facultatif.

L’onglet **PID et feedforward** indique les valeurs enregistrées et les conditions qui empêchent une proposition. Le JSON de `--advisor` contient les mêmes lignes sous `advisor.plan.gains.rows`. Les preuves se trouvent sous `advisor.context.<axe>.gains.readings`.

Dans **Contrôles**, **Premier contrôle** enlève les filtres de la liste et sélectionne la première vérification visible. Une vérification recommandée consiste à examiner les preuves. Une hypothèse à confirmer demande un contrôle supplémentaire. Une préférence est optionnelle. Les données insuffisantes sont séparées des mesures exploitables sans écart.

Sur une ligne bloquée, ouvrir **Prérequis et liens**. On peut retrouver un contrôle masqué, examiner la puissance du D ou une piste mécanique et confronter les mesures d’un réglage commun. Le masquage change uniquement la liste affichée.

Depuis une carte de filtrage, **Essai statique** reprend la preuve choisie sur le LPF 2 gyro modélisable. Une variante est locale et ne lève aucun blocage. Revenir à la session entière pour ouvrir une fiche **Avant/après…**. [Exemple et limites](doc/qualification.md#tuning-advisor-intégré).

### Valider les contrôles du Tuning Advisor

Dans **Diagnostics → Preuves Advisor…**, choisir un contrôle et ouvrir **Courbes source**. Pour un rebond candidat ou un contact moteur à gaz bas, choisir un arrêt puis un témoin de la même session. **Comparer A/B…** superpose les réponses sur demande. Un contre-exemple est un geste comparable où le critère observé sur la source est absent.

**Masquer** conserve les observations. **Écarter la paire** recalcule les liens dans les deux sens. Pour annuler, retrouver la paire sous **Gestes témoins… → Voir les refus** dans Diagnostics ou depuis Événements. Voir la [recette sur les vols réels](doc/qualification.md#preuves-et-contre-exemples-du-conseil).

La ligne de commande exporte les mêmes preuves en JSON.

```bash
./run.sh --advisor data/blackbox/chirp/20250907_aosmini_00.bbl > advisor.json
```

Lire `files[].sessions[].advisor.cards`. Chaque carte indique l’axe, le réglage lu, les cas évaluables, les preuves et le motif de vérification ou d’abstention. Retrouver la vérification dans `rules` et les mesures dans `evidence`. Pour le lacet, fournir si souhaité `--yaw-objective preserve`, `progressive` ou `responsive`. Cette préférence ne change aucune mesure.

Les [huit règles expérimentales](doc/qualification.md#moteur-de-conseil-en-ligne-de-commande) couvrent sept familles. La CLI ne propose ni cible chiffrée ni commande à appliquer au drone. Le parcours complet dans l’interface est prévu en 0.9.

### Corriger une détection

Dans **Événements**, lancer la détection, sélectionner un geste puis **Annoter**. Ajouter une note, confirmer, exclure ou préciser la correction d’un geste mal classé. Le filtre **Annotations** permet de retrouver ces décisions. Les gestes exclus ou mal classés restent inspectables et sortent des décomptes temporels des diagnostics. Pour revenir en arrière, sélectionner une révision ou l’état initial puis enregistrer.

Les annotations sont conservées localement dans `annotations.sqlite` dans le répertoire de données. Elles suivent le contenu du fichier après renommage. Si le détecteur change, vérifier **À réassocier** et reprendre la note depuis le nouveau geste. Les [fiches de lecture indépendante](doc/annotations/README.md) servent à évaluer le détecteur sur des plages complètes.

### Examiner les diagnostics

Ouvrir **Diagnostics → Analyser la session**. Consulter **Couverture** pour distinguer une mesure indisponible d’une recherche sans résultat. Filtrer les constats, choisir une preuve horodatée, puis ouvrir **Mesures** ou **Courbes**. Le compteur porte sur des gestes, des raies ou des classes de régime selon la famille.

Les notes et le masquage sont locaux. Pour retrouver un constat, cocher **Inclure masqués** puis choisir **Réafficher**. Les [critères expérimentaux](doc/qualification.md#diagnostics-en-acro-libre) ne permettent pas de confirmer un défaut mécanique ou du propwash.

### Parcourir les événements de vol

1. Ouvrir `20250907_aosmini_00.bbl`, puis **Événements → Détecter les gestes**. La recherche couvre toute la session en Acro libre, indépendamment de la plage des courbes.
2. Choisir **Arrêt** pour isoler 16 des 64 événements. Filtrer par axe, sens et contexte des gaz. Les lignes qui partagent un numéro de passage sont simultanées. Les flèches haut et bas parcourent le tableau. Cliquer sur un repère de la chronologie sélectionne le geste.
3. Double-cliquer sur une ligne ou choisir **Ouvrir dans Courbes**. Le curseur marque l’ancre du geste avec 300 ms avant et 500 ms après dans les limites du segment. Un glissement sur la chronologie ouvre une plage libre.

Consulter les [seuils et résultats du rejeu](doc/qualification.md#événements-de-vol-en-acro-libre). Les événements sont des candidats, sans diagnostic automatique à cette étape.

### Mesurer la réponse après un geste

Dans **Événements**, lancer la détection puis choisir un arrêt et ouvrir **Mesures…**. La plage bleue délimite la mesure. Passer à **Mesure seule** pour agrandir la réponse. Sélectionner une ligne du tableau des bornes pour isoler le moteur correspondant. **Ouvrir dans Courbes** retrouve les trames natives et épingle aussi la nouvelle commande si elle interrompt l’observation.

Essayer **Arrêts partiels** sur `20250907_aosmini_00.bbl` et examiner le lacet à 319,861193 s. Pour une variation de gaz, **Mesures…** compare la puissance du gyro et de la consigne avant et après, sur les trois axes. Voir la [recette des mesures](doc/qualification.md#réponse-après-arrêt-et-variation-de-gaz).

### Examiner le bruit et retrouver un pic

1. Dans **Courbes**, cadrer la plage ou choisir **Vol entier**. Pour un premier essai, prendre `data/blackbox/chirp/20250907_aosmini_00.bbl`.
2. Dans **Filtres et bruit**, choisir l’axe et le signal puis **Analyser cette plage**. Tous les modes de la sélection sont inclus, y compris les balayages CHIRP. Une fenêtre ne traverse aucune coupure ni frontière de segment.
3. Comparer **Spectrogramme**, **Densité moyenne** et **Amplitude FFT moyenne**. Les fréquences sont en Hz. Le gris du spectrogramme signale une absence de données. Cliquer sur un pixel pour retrouver son maximum ou parcourir les fenêtres et les raies au clavier.
4. Ajuster la bande en Hz, initialement 20–90 Hz, puis choisir **Maximum de la bande**. **Ouvrir la fenêtre dans Courbes** cadre les trames natives, place un curseur au centre et ajoute la puissance locale calculée. Le préréglage **Filtrage** inclut par défaut la puissance du gyro filtré entre 20 et 90 Hz.

Le résultat reste celui de la dernière analyse. Relancer le calcul après avoir recadré les courbes. Une composante de pilotage peut contribuer à la puissance observée. La [qualification spectrale](doc/qualification.md#spectres-et-puissance-locale) précise les unités, les effets de fenêtre et les limites.

### Lire la configuration des filtres

Dans **Filtres et bruit → Chaîne de filtrage…**, sélectionner un étage pour lire ses paramètres Blackbox et sa cadence nominale. Aucun calcul de spectre préalable n’est nécessaire. Sur `20250907_aosmini_00.bbl`, comparer le LPF 2 du gyro et celui de la branche D. Sur `8.bbl`, le LPF 1 de D varie de 90 à 180 Hz avec les gaz.

Les flèches indiquent la position des étages, y compris ceux désactivés. La courbe théorique est disponible pour les PT1, PT2 et PT3 statiques compatibles. Les filtres adaptatifs conservent leurs réglages. Pour une révision non vérifiée, une liste brute remplace le schéma. Voir les [révisions et limites](doc/qualification.md#branches-gyro-et-d).

### Essayer une variante de filtre

1. Dans **Filtres et bruit → Chaîne de filtrage…**, sélectionner une ligne portant la mention **Courbe** puis **Essayer une variante…**.
2. Choisir le type PT, la coupure et la bande d’observation. Les deux courbes sont recalculées ensemble. Le tableau de synthèse compare l’atténuation pour une entrée de densité uniforme et le retard de groupe au milieu de la bande. **Réinitialiser** rétablit le filtre de référence et la bande initiale.
3. Si le signal exact est enregistré à pleine cadence, choisir un axe et **Rejouer la plage de Courbes**. Sinon, le motif du mode **Théorie seule** apparaît à côté du bouton. Les neuf vols du dépôt permettent uniquement la comparaison théorique.

La simulation est locale et temporaire. Elle ne modifie aucun réglage et ne prédit pas la stabilité en vol. Voir les [limites du rejeu](doc/qualification.md#essai-statique).

### Mesurer l’effet de la chaîne de filtrage

1. Dans **Filtres et bruit**, choisir un gyro avant ou après filtrage puis **Analyser cette plage → Gyro avant / après…**. Les deux canaux doivent exister sur le même axe en °/s. Si un canal manque, son homologue reste analysable seul.
2. Examiner **Spectres communs**, puis **Atténuation et retard**. Essayer le zoom 0–150 Hz sur le premier AOS Mini. Cliquer sur une fréquence ou changer la raie au clavier. Le curseur est commun aux trois vues. Les pointillés orange et les zones violettes indiquent les réglages enregistrés et les plages dynamiques.
3. Vérifier la cohérence et les bornes du calcul de retard. Lorsque le transfert est masqué, **Rapport de puissance** permet encore de comparer les densités positives observées. Une valeur positive indique une réduction.
4. Choisir une fenêtre commune et cliquer sur **Ouvrir dans Courbes** pour retrouver les deux signaux synchronisés.

La mesure décrit la chaîne entre les deux signaux enregistrés. Voir les [critères et résultats de qualification](doc/qualification.md#gyro-avant-et-après-filtrage) avant d’interpréter un retard.

### Relier un pic au régime moteur

1. Sur le premier AOS Mini, choisir **Vol entier** puis **Filtres et bruit → Roulis · Gyro avant filtrage**. Cliquer sur **Analyser cette plage** puis **Gaz, RPM et pics…**.
2. Choisir **Gaz du mélangeur**, **Régime mécanique** ou **Télémétrie électrique**, puis le moteur. Quand le nombre de pôles manque, saisir une valeur paire connue du moteur dans **Pôles temporaires**. Revenir à zéro pour retirer l’hypothèse. Elle disparaît au changement de session.
3. Examiner les rangs H1 à H3 et les pics candidats. Cliquer sur une ligne pour voir les classes correspondantes, ou dans la carte pour lire la densité et le nombre de fenêtres. Le gris indique une classe sans données.
4. Parcourir les fenêtres avec **Source** puis **Ouvrir dans Courbes**. La fenêtre la plus intense de la cellule est présélectionnée. Les signaux de commande ou de télémétrie associés accompagnent les trames natives.

Une même composante peut suivre plusieurs moteurs dont les régimes sont proches. Les [seuils et résultats de qualification](doc/qualification.md#cartes-de-régime-et-pics-persistants) restent exploratoires.

### Mesurer le suivi PID

1. Ouvrir un vol, par exemple `data/blackbox/chirp/20250907_aosmini_00.bbl`. Dans **Courbes**, cadrer la plage souhaitée ou choisir **Vol entier**.
2. Ouvrir **Suivi PID**. Les trois axes sont analysés ensemble. Ajuster si besoin les gaz du mélangeur, l’amplitude absolue et le sens de la consigne. Cliquer sur **Analyser cette plage**.
3. Lire les durées et les erreurs en °/s. Le survol d’une ligne indique l’effectif et le temps du plus grand écart. Cliquer sur la ligne pour ouvrir cet échantillon dans **Courbes**, repéré par A. Pour revenir, ouvrir **Suivi PID → Revoir la plage analysée**.

La plage affichée en haut suit les courbes. Les résultats restent attachés à la plage du dernier calcul jusqu’à une nouvelle analyse, un changement de filtres ou de session. Seuls les intervalles continus en Acro libre sont retenus. Les filtres d’amplitude et de sens peuvent retenir des durées différentes par axe. Le [protocole de calcul et les résultats de référence](doc/qualification.md#suivi-pid-en-acro-libre) précisent les limites. Ces mesures descriptives sont disponibles dans l’interface et ne figurent pas dans le rapport JSON d’import.

### Comparer les gestes du pilote

1. Choisir **Vol entier** sur `20250907_apex5_00.bbl`, puis **Suivi PID → Réinitialiser → Analyser cette plage → Gestes…**. Les filtres appliqués avant le calcul peuvent couper les transitions. Pour comparer des gestes entiers, privilégier les sélecteurs du dialogue.
2. Choisir **Tangage → Attaques**. Examiner la consigne et le gyro autour du seuil. Filtrer par sens, gaz moyens, contact avec une borne moteur, amplitude ou commande des autres axes. Les arrêts indiquent aussi le pic inverse après retour au neutre.
3. Dans **Influence par fréquence**, comparer le poids du groupe sélectionné, l’effectif pondéré et la variation du transfert quand on retire un groupe. Survoler le poids pour voir toutes les contributions et le retard pour lire la bande de calcul. Le vote Welch de la sélection initiale reste affiché.
4. **Exclure le groupe** retire localement les contextes qui se chevauchent sur cet axe. **Annuler les exclusions** les rétablit. **Ouvrir dans Courbes** rejoint les trames enregistrées. La fermeture du dialogue abandonne les exclusions.

Les seuils sont exploratoires. Les candidats ne constituent ni un diagnostic de réglage ni une validation de la réponse à l’échelon. Voir la [méthode et ses limites](doc/qualification.md#gestes-candidats-en-acro-libre).

### Examiner un balayage CHIRP

1. Importer `20250907_aosmini_00.bbl` et ouvrir **Suivi PID → CHIRP · session…**. Le calcul porte sur la session entière, indépendamment de la plage Acro.
2. Choisir un passage. **Ouvrir le balayage** retrouve les signaux dans l’explorateur. Dans **Fréquences**, sélectionner une raie puis **Ouvrir la fenêtre dominante** pour retrouver la fenêtre de plus forte puissance de consigne.
3. Choisir **Référence répétable de l’axe**. Exclure puis réintégrer une répétition pour voir ce qui reste mesurable. Les exclusions disparaissent à la fermeture du dialogue.
4. Lire le gain, la phase, la cohérence, le retard apparent et la première coupure à −3 dB. En vol libre, retrouver la même présentation dans **Welch et Wiener… → Bode · vol libre** après analyse. Le feedforward radio suit une voie distincte. Les deux réponses restent séparées.

La [recette CHIRP](doc/qualification.md#référence-chirp-et-bode) précise les deux révisions prises en charge et les motifs de refus.

### Superposer CHIRP et vol libre

Dans **Suivi PID → CHIRP · session…**, choisir **Référence répétable de l’axe**, puis **CHIRP et vol libre**. L’application reprend la dernière analyse de suivi de cette session ou, à défaut, la session entière. Les traits verticaux indiquent les fréquences communes entre 5 et 100 Hz. **Détail par fréquence** donne les motifs d’exclusion et les écarts complexes autorisés.

Essayer le tangage de `20250907_apex5_00.bbl` en Acro libre puis modéré. Dans `8.bbl`, le feedforward actif empêche de chiffrer l’écart. Voir la [recette et les limites](doc/qualification.md#confrontation-chirp-et-acro-libre).

### Comparer FIR et Wiener hors ligne

Le [banc d’identification](doc/qualification.md#identification-causale-fir-et-wiener) rejoue les consignes Acro sur des systèmes connus puis prédit le gyro de gestes réservés. La [synthèse](doc/synthese-fir.csv) sépare les erreurs de prédiction des biais sur l’échelon. Le FIR reste expérimental en raison des faux dépassements sur un retard pur.

### Vérifier les mesures du futur conseiller

Après **Analyser cette plage**, ouvrir **Mesures Advisor…** et choisir l’axe puis P, I, D, feedforward ou radio. Chaque fiche associe une mesure à une contrepartie, par exemple le pic de D à l’arrêt et sa puissance entre 100 et 400 Hz. Vérifier les effectifs et les motifs d’indisponibilité avant de comparer les valeurs.

Cliquer sur une ligne, choisir une plage source puis **Ouvrir dans Courbes**. Pour une médiane ou un P95, la plage proposée est celle dont la valeur est la plus proche du résultat. Une valeur nulle est une observation. Un tiret indique un calcul indisponible. Les [critères et résultats du corpus](doc/qualification.md#mesures-pour-le-tuning-advisor) précisent les limites. Ces fiches restent descriptives.

### Superposer les axes ou deux sélections d’un vol

1. Dans **Suivi PID**, lancer une analyse puis cliquer sur **Superposer…** pour comparer roulis, tangage et lacet.
2. Pour comparer deux sélections, fermer la fenêtre, cliquer sur **Conserver comme A**, puis modifier la plage dans **Courbes** ou les filtres du suivi. Relancer **Analyser cette plage** et ouvrir **Superposer…**. Le sélecteur propose la comparaison A/B par axe.
3. **Pics mesurés** aligne chaque courbe sur son propre pic d’erreur. Les instants absolus figurent dans le tableau. Choisir une source pour l’isoler ou ouvrir les trames dans **Courbes**. Les pics peuvent correspondre à des manœuvres différentes.
4. **Transfert de Welch** et **Échelons reconstruits** affichent uniquement les résultats qualifiés. Ouvrir **Détail Welch et Wiener…** pour examiner les fréquences ou retrouver une fenêtre native de la source choisie.

**Libérer A** efface la référence. Elle disparaît aussi au changement de session. Les gaz du mélangeur ne mesurent pas la vitesse de rotation des moteurs. Voir la [recette sur sept vols](doc/qualification.md#superposition-des-analyses-pid).

### Examiner les contributions et le couplage

Après **Analyser cette plage**, ouvrir **Contributions et couplage…**. Le tableau par axe distingue le signal mesuré et la configuration du feedforward. Les pics et RMS de P, I, D et F sont en unités brutes du contrôleur.

Choisir **Attaques** pour comparer la variation de consigne, l’erreur et le pic F, **Arrêts** pour rapprocher pic D et rebond, ou **Erreurs persistantes** pour suivre l’accumulation et le retour de I. **Couplage** affiche les commandes et les réponses secondaires sur les mouvements isolés. Double-cliquer sur une observation pour ouvrir ses trames dans **Courbes**. Le préréglage **Contributions** permet ensuite de voir les quatre termes.

Essayer le roulis de `20250907_aosmini_00.bbl` sur le vol entier, sans filtre. Les filtres qui excluent le neutre empêchent de détecter les attaques et les arrêts. Consulter les [seuils et limites](doc/qualification.md#contributions-et-couplage) avant toute comparaison.

### Examiner la réponse du drone

Après **Analyser cette plage**, ouvrir **Welch et Wiener…** et choisir l’axe à examiner. La sélection et les filtres sont ceux du calcul de suivi. Commencer par un vol entier. Un extrait de 300 ms est trop court pour cette analyse.

Le bilan distingue les axes disposant de mesures temporelles, d’au moins une fréquence qualifiée par Welch et d’un échelon reconstruit par Wiener. Le dialogue reste accessible pour expliquer les données manquantes. La durée du suivi tient compte des filtres. La durée couverte par Welch compte une seule fois les échantillons des fenêtres qui se chevauchent.

- Choisir une bande ou une raie dans la liste puis **Voir les fréquences** pour sélectionner les lignes correspondantes. La cohérence brute reste consultable en cas de rejet si elle est définie. Les colonnes de gain et de phase restent alors vides. Le premier trou délimite la couverture continue depuis zéro. Il ne donne pas la coupure du drone. Voir la [recette sur les vols de référence](doc/qualification.md#couverture-du-suivi).
- **Transfert de Welch** affiche le gain, la phase et la cohérence du suivi consigne → gyro filtré. Les interruptions du tracé signalent des fréquences rejetées. **Fréquences** donne la densité de puissance de la consigne et le motif de chaque rejet.
- **Échelon reconstruit** affiche une estimation expérimentale de la réponse à une commande unitaire lorsque le vol fournit une excitation suffisamment large et répétable. Une bande trop étroite empêche de donner un temps de montée ou un dépassement fiable. Les mesures d’erreur temporelles restent consultables.
- Choisir une fenêtre en bas du dialogue et cliquer sur **Ouvrir la fenêtre dans Courbes** pour examiner les trames correspondantes. **Revoir la plage analysée** restaure le cadrage initial.

Les [critères et résultats de qualification](doc/qualification.md#welch-et-wiener) détaillent les limites de cette reconstruction en boucle fermée.

### Explorer les courbes

Ouvrir **Courbes** puis choisir une vue et, si nécessaire, un axe. **Canaux…** recherche les signaux et mémorise une sélection personnalisée de huit canaux au maximum. Un canal absent reste indiqué lors du changement de vol.

- Dans **Canaux…**, cocher les signaux puis glisser les lignes pour les réordonner. Sélectionner une ligne pour régler sa couleur, la masquer ou fixer ses bornes. À unité et échelle identiques, les courbes partagent la même piste sauf si **Piste séparée** est cochée. Les signaux masqués sont exclus du CSV. Les bornes d’affichage ne limitent pas les valeurs exportées.
- Dans **Modèles**, choisir **Enregistrer sous…**. Les modèles apparaissent avec une étoile dans la liste des vues. **Canaux…** modifie directement le modèle actif après validation. Utiliser **Dupliquer…** avant de créer une variante. **Renommer…** et **Supprimer…** agissent sur le modèle local. Les plages de temps et curseurs restent propres au vol en cours.
- Rechercher `motorDelta[0,1]` pour tracer la différence entre les commandes des moteurs 0 et 1, `motorMargin` pour la distance à la borne la plus proche ou `acceleration[0]` pour la dérivée du gyro en roulis. Le survol d’un canal dans la liste indique ses sources.
- Cliquer sur un segment du bandeau de **Tableau de bord** ou **Courbes**, ou double-cliquer sur une ligne de **Segments**, pour cadrer ses trames. Glisser sur le bandeau pour sélectionner librement. Sa largeur représente le nombre de trames. Le cadre blanc indique la sélection. **Repères** permet de passer au segment précédent ou suivant.
- Dans **Repères → Cadence et lacunes…**, choisir une courbe visible pour consulter ses sources, sa cadence et les plages sans valeur. Double-cliquer sur une lacune pour afficher son voisinage.
- **Repères → Copier la référence** copie du JSON contenant le nom et l’empreinte du fichier, la session, l’axe, les canaux, les bornes et les curseurs. Pour la relire, ouvrir la même session, copier ce texte et choisir **Ouvrir la référence copiée**. La dernière position est aussi enregistrée localement au changement de session et à la fermeture de la fenêtre.
- Survoler une courbe pour lire les valeurs de la trame la plus proche. Zoomer avec la molette, glisser avec le bouton gauche pour cadrer ou avec le bouton droit pour déplacer la fenêtre.
- Cliquer deux fois à des endroits distincts pour poser A et B. Survoler le relevé pour lire les écarts B − A par canal. **Entre A et B** cadre les deux trames incluses. Un troisième clic commence une nouvelle mesure. **Vol entier** réinitialise la plage et les curseurs.
- Pour une sélection précise, saisir le début en secondes sur l’horloge du journal et la durée en millisecondes, puis cliquer sur **Cadrer**. En cas de retour ou de répétition des horodatages, la navigation utilise les indices de trames.
- **Exporter CSV…** exporte les trames natives de la plage affichée. Les temps d’origine et relatifs au début de la session sont exprimés en microsecondes. Les cellules manquantes restent vides. Vérifier le fichier, le numéro de session, les trames et les colonnes dans l’aperçu. Même si un import se termine entre-temps, le CSV reprend la sélection confirmée. Si une erreur survient ou si vous annulez avant le remplacement, le fichier précédent reste intact.
- Si la session change pendant l’édition de canaux ou de modèles, l’application annule cette modification. Si elle ne peut pas enregistrer les préférences, elle conserve le modèle précédent. Les positions en attente restent en mémoire et l’application réessaie de les enregistrer au prochain changement de session ou à la fermeture.

Voir les [contrôles et limites de la première version de l’explorateur](doc/qualification.md#explorateur-de-courbes).

### Construire sous Windows

Installer [uv](https://docs.astral.sh/uv/), ouvrir PowerShell à la racine du dépôt puis exécuter les commandes suivantes.

```powershell
.\build-windows.cmd
.\dist\PIDTune.exe
```

Le script construit l’exécutable avec PyInstaller et vérifie son démarrage et le décodage de 256 trames. Pour lancer la version de développement directement, utiliser `uv run --locked --extra desktop pid-tune-gui`.

### Générer l’exécutable Windows depuis Linux

Sur Linux x86-64, installer [uv](https://docs.astral.sh/uv/), Wine 64 bits (`wine64` ou `wine` et `wineserver`), Xvfb, `xvfb-run`, `xauth` et `flock`. Avec uv déjà installé, les commandes suivantes conviennent à Debian.

```bash
sudo apt install wine wine64 xvfb xauth util-linux
./build-windows.sh
```

Lancer le script sans privilèges administrateur. Le premier lancement nécessite Internet. Le script prépare un préfixe Wine privé et CPython Windows x64 dans `build/wine/`, puis installe les dépendances Windows verrouillées par `uv.lock`. Les compilations suivantes réutilisent cet environnement. Aucune session graphique ni activation de `.venv` n’est nécessaire.

PyInstaller et le test de démarrage utilisent le même affichage virtuel. Le script remplace `dist/PIDTune.exe` uniquement après avoir vérifié sous Wine le décodage de 256 trames de `data/blackbox/chirp/8.bbl` et la création du cache Arrow. Un essai sur Windows reste utile pour valider l’interface et les pilotes natifs.

### Générer l’exécutable Linux

```bash
uv run --locked --extra desktop --group bundle python scripts/build_desktop.py
uv run --locked --extra desktop --group bundle python scripts/check_desktop.py
./dist/PIDTune
```

Le [workflow GitHub Actions](.github/workflows/desktop.yml) propose des tâches Windows et Linux à déclencher manuellement ou avec un tag `v*` ou `refonte-*`. Le contrôle du binaire est obligatoire avant la création des artefacts. La [qualification](doc/qualification.md#bureau-linux-et-windows) décrit les limites des essais.

## Lancer depuis les sources

Installer [uv](https://docs.astral.sh/uv/), puis exécuter depuis la racine du dépôt sous Bash.

```bash
./run.sh
./run.sh --gui data/blackbox/chirp/8.bbl
./run.sh data/blackbox/chirp/8.bbl > rapport.json
./run.sh data/blackbox/chirp/*.bbl data/blackbox/good_tune.bbl data/blackbox/stock_tune.bfl > corpus.json
```

Sans argument, le script ouvre la fenêtre Qt. Avec des fichiers seuls, il conserve la sortie JSON de la CLI. Utiliser `./run.sh --help` pour voir les options. Au premier lancement, uv prépare CPython 3.14 et les dépendances fixées dans [uv.lock](uv.lock). Les chemins relatifs sont résolus depuis le répertoire d’appel. La sortie standard contient le rapport, les journaux originaux restent intacts.

Pour analyser les vols classiques, lire `flight_segments` et `free_flight_ranges` dans chaque session décodée. Chaque plage commence à l’indice indiqué et s’arrête avant la borne de fin. Garder les plages séparées, même lorsqu’elles se touchent. La [qualification du lot 0.1-A](doc/qualification.md#segmentation-des-vols) détaille les exclusions et les contrôles sur les neuf journaux.

Pour consulter les réglages, ouvrir `parameters`. Les contributions réellement enregistrées par axe figurent dans `capabilities.axes`. Le [lot 0.1-B](doc/qualification.md#réglages-et-capacités-par-axe) explique les unités, les conversions moteur et les motifs de blocage.

Pour suivre un lot, utiliser `./run.sh --progress data/blackbox/chirp/*.bbl > rapport.json`. La progression apparaît sur la sortie d’erreur. Pendant l’import, Ctrl+C conserve le rapport partiel. Relancer la même commande réutilise les sessions déjà publiées. Voir [import par lot et reprise](doc/qualification.md#import-par-lot-et-reprise).

Le cache des sessions se trouve dans `~/.cache/pid-tune-core`. L’option `--cache DOSSIER` permet de le déplacer. Pour comparer le décodage à un exécutable de confiance `blackbox_decode`, ajouter `--audit` ou `--quick`. L’import ordinaire fonctionne sans cet exécutable.

La commande installée est `pid-tune`. Depuis la racine, `uv run --locked pid-tune --help` et `uv run --locked python -m pid_tune --help` exposent la même interface.

## Organisation

Le paquet [src/pid_tune](src/pid_tune/) contient le point d’entrée `cli.py` et l’orchestration des imports dans `importer.py`.

| Répertoire | Responsabilité |
|---|---|
| [desktop](src/pid_tune/desktop/) | Fenêtre Qt, import en arrière-plan et consultation des résultats |
| [blackbox](src/pid_tune/blackbox/) | En-têtes, paramètres, décodeur Orangebox, unités et audit facultatif |
| [analysis](src/pid_tune/analysis/) | Mesures et segmentation temporelle par blocs |
| [storage](src/pid_tune/storage/) | Index SQLite, cache de sessions et lecture/écriture Arrow |
| [tests](tests/) | Tests, corpus et empreintes de contrôle |
| [scripts](scripts/) | Construction, vérification des binaires et mesure des performances |

## Repères

- [Noyau, tests et qualification d’Orangebox](doc/qualification.md)
- [Spécifications fonctionnelles](doc/v1/specifications-fonctionnelles.md), [architecture](doc/v1/architecture-technique.md) et [plan de développement](doc/v1/plan-developpement.md)
- [Provenance des vols CHIRP](doc/vols_chirp.md) et [étude des vols classiques](doc/autotune-sans-chirp.md)
- [Contribution](CONTRIBUTING.md) et [licence](LICENSE)

Les sources graphiques historiques et le notebook sont isolés dans [research/](research/). Ils restent disponibles comme références et ne sont pas inclus dans le paquet installé.

Stéphane Apiou
