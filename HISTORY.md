# Notes de version

## 1.0.0rc2 · Lot 1.0-D

- **Synthèse** ouvre le Tuning Advisor sur les contrôles prioritaires et leurs dépendances. Les propositions incompatibles sont écartées avant affichage et export.
- Les fiches avant/après peuvent conserver une plage de gain validée et la comparer au réglage enregistré sur B, avec les effets secondaires. Les anciennes fiches restent lisibles.
- [Candidate de test](doc/RC2.md). Les essais positifs de calibration sont synthétiques. Le corpus ne qualifie aucun changement réel.

## 1.0.0rc2.dev3 · Lot 1.0-C

- Nouvel onglet **Gaz, I et radio** du Tuning Advisor. Mesures conditionnées par régime, liens vers les trames et simulation du TPA classique.
- Dix-huit nouveaux champs Blackbox. La comparaison avant/après distingue les paramètres saisis des coupures de lissage calculées et de la fréquence estimée du récepteur.
- [Recette sur les neuf journaux](doc/qualification.md#gaz-i-et-radio-10-c). La validation indépendante des modifications reste ouverte.

## 1.0.0rc2.dev2 · Lot 1.0-B

- **Alt+7 → Filtres et RPM** compare les réglages RPM et Dynamic Notch aux pistes persistantes de chaque axe.
- Simulation des plages de coupures PT1, PT2 et PT3 pour les LPF gyro et D. Choix d’un objectif au pic ou à basse fréquence, ouverture de la variante dans F20.
- [Recette sur les neuf journaux](doc/qualification.md#filtres-et-rpm-10-b). Les simulations restent distinctes des recommandations validées.

## 1.0.0rc2.dev1 · Lot 1.0-A en cours

- Tableau par axe pour P, I, D, D Max et feedforward, avec valeurs enregistrées, mesures, accès aux trames et contrôles prioritaires.
- Contrat JSON des propositions, des écarts signés et du premier essai. Tests sur essais synthétiques isolés.
- [Qualification sur le corpus](doc/qualification.md#pid-et-feedforward-10-a) en attente de vols indépendants à changement unique. Aucune plage réelle activée.

## 1.0.0rc1 · Première candidate de test

- Archives Linux et Windows avec manifeste et [guide de sauvegarde et de retour à la bêta](doc/RC.md).
- [Recette Linux hors ligne](doc/qualification.md#recette-linux-de-la-100rc1) sur le vol complet AOS Mini, avec cache vierge et migration depuis la 0.9-E.
- Aucune nouvelle direction de réglage. La qualification indépendante et la validation sur les postes cibles restent ouvertes.

## 1.0.0b1.dev5 · Jalon 0.9-E · Tuning Advisor intégré

- Accès par Alt+7 depuis la sélection ou la session, filtres, objectif de lacet et première vérification du tableau de bord.
- Plan des contrôles dans Qt et dans le rapport CLI. Priorités, regroupement des réglages communs, preuves des prérequis, liens vers la puissance D et les pics mécaniques.
- Essai statique du LPF 2 gyro et fiches avant/après depuis les cartes. Les orientations de réglage restent désactivées en attente de qualification indépendante.

## 1.0.0b1.dev4 · Jalon 0.9-D · Bêta de test

- Gel du détecteur, des diagnostics et des huit règles Advisor. Relevé reproductible par famille, axe et régime sur neuf journaux.
- Plan d’évaluation verrouillé avant calcul, rapprochement individuel, effectifs et intervalles de Wilson pour les événements arbitrés. Qualification indépendante et essais pilotes ouverts.
- Paquets Linux et Windows x64, empreintes SHA-256 et contrôle du binaire par rapport aux sources testées. Aucune direction de réglage activée.

## 1.0.0b1.dev3 · Jalon 0.9-C · En développement

- Guide hors ligne par F2, quatre parcours et accès aux deux exemples AOS Mini depuis le dépôt ou un dossier local.
- Chronométrage facultatif, signalement de preuve par F8, qualification des interprétations et synthèse des essais sans les notes libres.
- [Protocole T20](doc/parcours-pilotes.md) disponible. Campagne auprès de pilotes à réaliser.

## 1.0.0b1.dev2 · Jalon 0.9-B · En développement

- Aperçu de l’en-tête pendant l’import, menu des neuf accès par F1 et historique des onglets propre au vol.
- Temps relatif dans Courbes et Événements, contexte de la sélection, navigation clavier et contraste renforcé.
- [Mesures sur les sept vols](doc/qualification.md#navigation-et-performances) avec le banc Qt reproductible.

## 1.0.0b1.dev1 · Jalon 0.9-A · En développement

- Tableau de bord progressif par axe, du décodage aux contrôles Advisor. Les mesures de la session Acro libre ouvrent leurs vues sources.
- Trois bandes gyro communes aux axes, retour par Alt+←, annulation et rejet des résultats tardifs après changement de session.
- [Recette T19](doc/qualification.md#tableau-de-bord) et relevé sur neuf journaux. Cette préversion prépare la bêta intégrée de la 0.9.

## 1.0.0a8.dev5 · Jalon 0.8-E · En développement

- Fiches avant/après depuis la comparaison, les preuves Advisor et la barre principale. Enregistrement de A avant sélection de B, avec objectif, paramètres observés et preuves.
- Comparaison des arrêts admissibles et des classes de gaz communes. Affichage des changements simultanés, des compromis descriptifs et des motifs d’incertitude.
- Historique SQLite, archivage, réouverture et réévaluation explicite après changement de règle, de métadonnées ou d’exclusions. [Recette T25 et T26](doc/qualification.md#fiches-avantaprès).

## 1.0.0a8.dev4 · Jalon 0.8-D · En développement

- Accès à la comparaison de gestes depuis les plages multivol avec choix de l’arrêt A, mode strict, refus et navigation vers le témoin.
- Contrôle des identifiants de profil dans la recherche de témoins. Les comparaisons descriptives restent accessibles entre drones différents.
- Prise en compte des pôles de la session dans les conversions mécaniques, les diagnostics, le classement des témoins et les preuves Advisor. Les spectres gyro et les mesures de suivi multivol sont conservés.
- [Recette sur deux vols réels et vérification des corrections](doc/qualification.md#gestes-et-corrections-de-session).

## 1.0.0a8.dev3 · Jalon 0.8-C · En développement

- Comparaison de deux à quatre sessions avec plages indépendantes et référence modifiable.
- Superposition des spectres gyro par classes de gaz communes, des transferts Welch, des échelons Wiener qualifiés et des pics d’erreur mesurés.
- Tableau des écarts, couverture et motifs de refus. [Recette sur vols réels](doc/qualification.md#comparaison-multivol).

## 1.0.0a8.dev2 · Jalon 0.8-B · En développement

La bibliothèque et la recherche de témoins comparent deux configurations Betaflight. Le tableau détaille les composantes de chaque axe, les unités, les sources et les motifs de refus. La migration du schéma local en version 2 complète le contexte des vols à partir des imports disponibles.

## 1.0.0a8.dev1 · Jalon 0.8-A · En développement

La bibliothèque locale distingue les drones homonymes, conserve leurs caractéristiques et propose des associations à confirmer par session. Une correction des pôles s’applique à la carte RPM du vol sélectionné. Les réglages du journal, les notes et les copies du matériel des vols passés sont préservés.

## 1.0.0a7.dev5 · Jalon 0.7-E · En développement

Depuis Diagnostics, les cartes du Tuning Advisor ouvrent les mesures sources. Pour les arrêts complets, elles relient chaque passage aux témoins et aux contre-exemples locaux. Écarter une paire renouvelle les preuves concernées. Le masquage reste une préférence locale. Le rapport JSON détaille les liens et la révision de chaque carte.

## 1.0.0a7.dev4 · Jalon 0.7-D · En développement

Chaque arrêt cité dans un diagnostic de contrôle ou d’autorité donne accès à ses gestes témoins. Le nombre de candidats locaux suit la sélection et les exclusions. Un outil de relecture compare à l’aveugle les consignes et les gaz des témoins de rangs 1 et 5.

## 1.0.0a7.dev3 · Jalon 0.7-C · En développement

La comparaison A/B aligne les réponses sur le retour au neutre. Elle recalcule neuf mesures sur la durée commune et explique les écarts indisponibles. Les courbes peuvent être juxtaposées ou superposées. L’exclusion réversible concerne uniquement la paire. Les comparaisons manuelles hors critères portent la mention « Conditions différentes ».

## 1.0.0a7.dev2 · Jalon 0.7-B · En développement

La recherche présente jusqu’à cinq gestes témoins par distance croissante. Le détail superpose les entrées avant l’arrêt et explique le poids de chaque écart. Le régime moteur antérieur et la tension par cellule ne comptent que si toute la liste dispose de données qualifiées.

## 1.0.0a7.dev1 · Jalon 0.7-A · En développement

Depuis un arrêt, rechercher les autres gestes admissibles dans le même vol ou dans les sessions sélectionnées. Les filtres de consigne et de gaz, les exclusions et les recouvrements justifient chaque refus. Le mode strict, les écarts de réglages et la navigation vers la trame native aident à vérifier les candidats.

## 1.0.0a6.dev5 · Jalon 0.6-E · En développement

L’option `--advisor` ajoute les vérifications de sept familles de réglages au rapport JSON des sessions. Huit règles associent les paramètres du journal aux preuves de vol et aux motifs d’abstention. Les exclusions locales sont prises en compte sur les gestes concernés. Les orientations de réglage restent désactivées.

## 1.0.0a6.dev4 · Jalon 0.6-D · En développement

Les gestes acceptent une décision, une correction et une note avec historique local. Les diagnostics temporels tiennent compte des exclusions et des réintégrations. Les curseurs affichent les indices de trame pour la lecture indépendante. Sept fiches vierges et un outil de comparaison préparent la mesure de l’accord humain et des erreurs du détecteur.

## 1.0.0a6.dev3 · Jalon 0.6-C · En développement

L’onglet Diagnostics regroupe les observations de contrôle, filtrage, mécanique, autorité et variation de gaz. Chaque constat donne accès aux mesures et aux courbes sources. La couverture, les notes locales et le masquage permettent de préparer la revue des cas. Les seuils sont expérimentaux et ne déclenchent aucun conseil.

## 1.0.0a6.dev2 · Jalon 0.6-B · En développement

L’onglet Événements mesure la rotation résiduelle, le retour, le pic inverse, l’erreur RMS, la stabilisation et la proximité des bornes moteur. Le graphique indique où une nouvelle commande interrompt la mesure. Les variations de gaz donnent accès aux puissances de 20 à 90 Hz du gyro et de la consigne avant et après le geste.

## 1.0.0a6.dev1 · Jalon 0.6-A · En développement

L’onglet Événements repère les arrêts, les inversions et les variations de gaz dans les segments Acro libre. Les filtres et les repères temporels donnent accès aux trames natives. Le rejeu retrouve les 102 arrêts historiques et 312 variations de gaz.

## 1.0.0a5.dev5 · Jalon 0.5-E · En développement

Le dialogue CHIRP superpose les courbes de vol libre et les balayages de la même session. Chaque raie de 5 à 100 Hz indique sa qualification. L’application masque les écarts si les voies sont incompatibles ou insuffisamment documentées. Les mesures du conseiller exposent la couverture de Welch sans générer de conseil de réglage.

## 1.0.0a5.dev4 · Jalon 0.5-D · En développement

Le banc hors ligne compare un FIR causal régularisé, Wiener et deux prédictions simples sur des gestes séparés entre apprentissage, validation et test. Les faux pics observés sur un retard pur empêchent d’intégrer le FIR au suivi PID. Les calculs de bureau et le conseiller restent inchangés.

## 1.0.0a5.dev3 · Jalon 0.5-C · En développement

Le suivi PID isole les répétitions CHIRP, vérifie la phase et l’axe et donne accès aux fenêtres natives. Les vues de Bode du vol libre et du CHIRP indiquent les bandes exploitables et expliquent les coupures indéterminées. Le dictionnaire d’import v4 ajoute les paramètres du balayage et peut entraîner un redécodage.

## 1.0.0a5.dev2 · Jalon 0.5-B · En développement

Le suivi PID repère les attaques, arrêts et inversions candidats en Acro libre. Le pilote peut examiner et exclure des groupes de gestes, consulter la dispersion par gaz et comparer la répétabilité fréquentielle au vote historique. Le premier import peut entraîner un redécodage.

## 1.0.0a5.dev1 · Jalon 0.5-A · En développement

Le suivi affiche séparément les mesures temporelles, la couverture de Welch et la disponibilité de Wiener. Le détail par axe rend les bandes et les rejets navigables et expose la cohérence brute quand elle est définie. Le profil de calcul reste inchangé. Le premier import peut entraîner un redécodage.

## 1.0.0a4.dev5 · Jalon 0.4-E · En développement

Depuis la chaîne de filtrage, comparer un étage PT statique à une variante locale. Les courbes donnent atténuation, phase et retard de groupe. Le rejeu d’une sélection exige une entrée identifiée à pleine cadence. Le premier import peut entraîner un redécodage.

## 1.0.0a4.dev4 · Jalon 0.4-D · En développement

La vue Chaîne de filtrage présente les branches gyro et D de trois révisions Betaflight, les réglages source et la réponse théorique des PT statiques. Les autres révisions conservent une liste sans ordre supposé. Le dictionnaire passe en version 3 et entraîne un redécodage au premier import.

## 1.0.0a4.dev3 · Jalon 0.4-C · En développement

Le panneau Filtres et bruit compare les gyros sur les fenêtres communes. Il distingue le rapport des densités, l’atténuation par transfert et le retard de groupe apparent. Les repères du journal sont superposables aux courbes. Une nouvelle version du noyau peut entraîner un redécodage au premier import.

## 1.0.0a4.dev2 · Jalon 0.4-B · En développement

Les cartes fréquence × gaz, fréquence × tr/min et fréquence × eRPM réutilisent les fenêtres du spectrogramme. Elles affichent la couverture, les trois premiers rangs de rotation lorsque la conversion est connue et les candidats fixes ou proches de ces rangs. Les fenêtres contributrices restent accessibles dans Courbes. La nouvelle version du noyau peut entraîner un redécodage au premier import.

## 1.0.0a4.dev1 · Jalon 0.4-A · En développement

Nouvel onglet Filtres et bruit avec spectrogramme temporel, densité de puissance, amplitude FFT et accès aux trames de chaque fenêtre. La puissance sur une bande choisie devient un signal calculé de l’explorateur. La nouvelle version du noyau peut entraîner un redécodage au premier import.

## 1.0.0a3.dev5 · Jalon 0.3-E · En développement

Le suivi PID présente les mesures préparatoires au Tuning Advisor par axe, leurs contreparties, les paramètres lus, les effectifs et les plages sources. La vue Radio ajoute le RSSI brut quand il est enregistré. Aucun conseil automatique n’est activé. Un redécodage peut avoir lieu au premier import.

## 1.0.0a3.dev4 · Jalon 0.3-D · En développement

Le suivi PID permet de superposer les axes ou deux sélections de la session en cours. Les pics mesurés, les transferts de Welch et les échelons reconstruits ont chacun leur vue. Les fenêtres et pics restent accessibles dans les courbes natives. Une nouvelle version du noyau peut entraîner un redécodage au premier import.

## 1.0.0a3.dev3 · Jalon 0.3-C · En développement

Le suivi PID affiche les contributions P/I/D/F, les attaques et arrêts, les erreurs persistantes et les réponses transverses. Chaque observation ouvre sa plage native. Le dictionnaire v2 distingue une limite I explicite d’une limite inconnue. Le premier import peut redécoder les journaux. Les seuils restent expérimentaux et les résultats descriptifs.

## 1.0.0a3.dev2 · Jalon 0.3-B · En développement

Le suivi PID inclut les spectres de Welch, la qualification par fréquence et une reconstruction expérimentale de Wiener. L’utilisateur peut ouvrir les fenêtres retenues dans les courbes. Les chiffres de montée, dépassement et stabilisation restent masqués en cas d’excitation ou de répétabilité insuffisante. Sur les sept vols modernes entiers du corpus, les bandes retenues restent trop étroites. Les mesures temporelles du lot 0.3-A restent disponibles. La nouvelle version du noyau peut provoquer un redécodage au premier import.

## 1.0.0a3.dev1 · Jalon 0.3-A · En développement

Le nouvel onglet **Suivi PID** mesure l’erreur de suivi par axe sur une sélection explicite d’Acro libre. Il permet de filtrer par gaz, amplitude et sens de consigne, de retrouver le pic signé dans les courbes et de restaurer la sélection initiale. La réponse indicielle et l’analyse des termes PID restent à développer. Le changement de version du noyau peut entraîner un nouveau décodage au premier import.

## 1.0.0a2 · Jalon 0.2 · Préversion

Ouvrir un journal BBL ou BFL et choisir **Courbes**. Les sept vues permettent de comparer les signaux, de poser deux curseurs et de passer de la chronologie à un segment. Les modèles nommés conservent les canaux, leur ordre, leurs couleurs et leurs échelles. Les positions sont mémorisées par contenu du fichier et par session.

- **Mesures** — Erreur consigne moins gyro, sommes et poids relatifs des contributions disponibles, accélération angulaire, écarts et marges des moteurs. La puissance exige une tension en V et un courant en A. Les champs électriques du corpus restent bruts.
- **Export** — Le CSV contient une ligne par trame native de l’intervalle choisi, les temps en µs et les unités. Les valeurs absentes sont vides et les champs sensibles sont exclus. Un changement de vol pendant le dialogue conserve la sélection initiale. Les exports CSV et JSON remplacent la destination après écriture complète.
- **Affichage** — Le rendu dense conserve les extrêmes de chaque colonne de pixels et sépare les interruptions. Les tracés fins restent lissés en vue rapprochée. Les valeurs exportées et celles des curseurs sont indépendantes de la réduction graphique.
- **Compatibilité** — Validation sur sept journaux Betaflight 2025.12 et deux journaux 3.1.5 aux capacités réduites. La version du noyau fait partie de la clé de cache. La première ouverture après mise à jour peut donc redécoder les vols. Les fichiers d’origine restent intacts.
- **Limites** — Le chargement des canaux est synchrone. Les estimations PID, l’énergie par bande et les conseils de réglage sont prévus aux jalons suivants. Les essais Windows ont été effectués sous Wine. La vérification native reste ouverte.

Consulter le [guide de démarrage](README.md) et les [mesures de qualification](doc/qualification.md#recette-de-la-préversion-100a2).

## 1.0.0a1 · Jalon 0.1

Import multiple local, décodage Orangebox, cache Arrow et SQLite, rapport JSON, qualification des capacités, segmentation du vol et détection CHIRP. Interface de bureau Qt et ligne de commande.
