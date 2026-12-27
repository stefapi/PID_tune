# pid_tune 1.0 · Spécifications fonctionnelles

**Proposition pour revue produit** · [Plan par version](plan-developpement.md) · [Architecture technique](architecture-technique.md) · [Analyse concurrentielle](../v1-fpvpidlab.md) · [Démonstrateur sur vols réels](../arrets_v1.html)

## 1. Résultat attendu

La V1 réunit dans neuf espaces les fonctions nécessaires pour explorer une Blackbox, analyser la dynamique et le filtrage, diagnostiquer un événement, comparer des vols et décider quels réglages examiner. Un pilote qui sent un rebond après une rotation doit pouvoir retrouver le passage, mesurer ce qui s’est produit après son geste et le comparer à un autre arrêt réalisé dans des conditions proches. Chaque chiffre doit permettre de retrouver les trames qui l’ont produit. L’application fonctionne hors ligne avec les fichiers du pilote.

**Scénario de démonstration.** Ouvrir les deux AOS Mini du 7 septembre et du 18 septembre, vol 00. Dans le prototype, les arrêts de roulis à 198,158 s et 39,240 s ont le même pic de consigne de −700 °/s et des gaz moyens nuls avant le retour. Le pilote voit les deux consignes, puis les gyroscopes et les moteurs. Il peut vérifier si les décélérations sont semblables et si une nouvelle commande interrompt l’observation. Les pics plafonnés rendent le début du freinage incertain. La V1 doit le dire et peut rejeter cette paire si les formes diffèrent.

| Utilisateur | Question | Résultat utile |
|---|---|---|
| Pilote occasionnel | Où est le passage qui m’a gêné ? | Horodatage, contexte, explication en unités physiques |
| Pilote qui règle son drone | Est-ce reproductible à gaz bas ? | Gestes témoins, différences et motifs de rejet |
| Analyste | Quelles conclusions puis-je défendre ? | Signaux natifs, règles, couverture, exclusions et incertitudes |

### Périmètre de livraison

- **V1.0** livre les neuf espaces ci-dessous, l’export CSV, les profils locaux et la comparaison descriptive de plusieurs vols. Le Tuning Advisor fournit des conseils hiérarchisés avec une fourchette de réglage personnalisée pour chaque modification recommandée, un essai hors ligne des filtres statiques et une vérification avant/après. La recherche automatique part d’un arrêt choisi. Les autres événements se comparent manuellement. Les mesures dépendent des signaux disponibles et des conditions de validité.
- **V1.1** étend la couverture des règles chiffrées et prévoit la comparaison statistique de groupes de gestes, le classement par objectif, l’historique des réglages et tendances, l’analyse approfondie des asymétries et du propwash, les rapports HTML, la vue 3D et la synchronisation DVR. L’étude des marges de stabilité reste conditionnée à la validation du modèle.
- **V2 et recherche** couvrent notamment cartes GPS, figures complexes, rejeu dynamique en boucle fermée, simulation de gains, transfert de comportement, maintenance prédictive et optimisation. La V1 ne pilote aucune carte, ne modifie aucun PID et ne déduit aucune marge de stabilité d’un vol libre.

La cible initiale proposée est un ordinateur de bureau, interface française, noms de champs Betaflight conservés dans les détails. Les seuils marqués **à calibrer** sont des paramètres initiaux de développement. Ils doivent être versionnés et évalués avant toute qualification de fiabilité.

## 2. Parcours et écrans

L’import est une action globale. Après dépôt, l’utilisateur peut ouvrir chaque session prête sans attendre la fin du lot. Les panneaux de détail d’un geste et de comparaison s’ouvrent depuis plusieurs espaces.

| Espace | Question du pilote | Actions et exigences |
|---|---|---|
| Tableau de bord · Dashboard | Que dois-je regarder en premier ? | Ouvrir les indicateurs, limites et événements sources F01, F02, F08, F17 |
| Explorateur · Flight Explorer | Que s’est-il passé à cet instant ? | Composer des pistes, lire les manches, zoomer, exporter F03, F05, F10 |
| Analyse PID · PID Analysis | Comment la machine suit-elle les commandes ? | Étudier la réponse, les contributions et le CHIRP F06, F09, F11, F13 |
| Filtres et bruit · Filters & Noise | À quelles fréquences le bruit apparaît-il ? | Examiner spectres, harmoniques et chaîne de filtrage F09, F12 |
| Événements · Flight Events | Où ce comportement se reproduit-il ? | Parcourir, annoter, rechercher un témoin F03–F08 |
| Diagnostics | Qu’est-ce qui mérite une vérification ? | Trier les constats et examiner les preuves et contre-exemples F14 |
| Conseils · Tuning Advisor | Que conserver, que vérifier en premier et comment contrôler l’effet ? | Ouvrir les preuves, arbitrer les conflits, essayer un filtre et vérifier un second vol F18–F21 |
| Comparaison · Compare | Que change le deuxième réglage sur les cas observés ? | Confronter les configurations et les mesures F07, F15 |
| Drones · Drone Profiles | Quels vols et réglages correspondent à cette machine ? | Gérer les profils et les liaisons F16 |

**Quatre parcours de référence**

1. Déposer un vol, ouvrir une alerte de rebond, inspecter l’arrêt et retrouver un témoin. Revenir au même instant dans l’explorateur.
2. Sélectionner une plage bruyante, ouvrir la carte fréquence × régime, superposer les harmoniques, puis vérifier les signaux et les filtres disponibles.
3. Choisir deux vols d’un profil, vérifier les écarts de configuration, imposer un axe et des conditions communes, comparer spectres et réponses, puis exporter les données sélectionnées.
4. Partir d’un conseil, consulter les preuves et les éventuels blocages. Préparer une vérification, ouvrir un second enregistrement et lire les écarts sur la cible et sur les effets indésirables.

Le retour à l’écran précédent restaure curseur, zoom, filtres et sélection. Une barre de contexte rappelle toujours le fichier, le numéro de session, l’axe et le temps. Le temps principal est relatif à la première trame valide de la session. Le temps d’origine reste accessible.

## 3. Exigences fonctionnelles

### F01 · Importer et qualifier les sessions

1. Accepter le dépôt ou la sélection de plusieurs fichiers BBL/BFL, sans distinction de casse. Vérifier la signature et les en-têtes avant analyse. Dédupliquer le contenu identique même renommé. Deux contenus distincts de même nom restent séparés.
2. Repérer toutes les sessions, y compris les courtes. Afficher leur ordre d’origine, durée, taille, machine déclarée, carte, firmware, date si valide, cadence nominale et mesurée. Une date nulle devient « date inconnue ». Le nom du drone reste un indice d’identité.
3. Afficher par session « en attente », « lecture », « analyse », « prête », « partielle », « échec » ou « annulée ». Permettre l’annulation et la relance. Une session corrompue ne bloque pas les voisines. Un échec indique la cause connue et les analyses encore possibles.
4. Présenter les réglages présents dans le log par axe, dont PID, feedforward, rates, TPA, filtres et mode de débogage. Montrer les valeurs brutes et les unités interprétées. Marquer toute absence. Distinguer une valeur nulle enregistrée d’un champ non enregistré.
5. Conserver les originaux intacts. Retirer un vol de l’espace local ne supprime jamais son original. Si des annotations existent, signaler celles qui seraient perdues avant une suppression définitive des données locales.

**Compatibilité proposée.** Qualifier les sept logs 2025.12 du [corpus](../vols_chirp.md) en priorité. Traiter les deux logs 3.1.5 historiques en lecture dégradée. Pour 4.x et 2026.x, reconnaître les capacités par en-tête et jeu de champs. N’annoncer une version comme validée qu’après comparaison avec un décodage indépendant sur des fichiers représentatifs.

### F02 · Expliquer les capacités de chaque vol

| Données disponibles | Fonctions ouvertes | Limite visible |
|---|---|---|
| Temps et consigne angulaire | Détection des gestes commandés | Sans gyro, réponse inconnue |
| Temps et gyro uniquement | Traces et spectre du gyro | Impossible de calculer l’erreur de suivi |
| Consigne directe et gyro du même axe | Diagnostic temporel et suivi fréquentiel si assez d’excitation | Sans état de vol fiable, examen manuel uniquement |
| Gaz du mélangeur | Catégories de gaz et variations | Le manche des gaz est une source différente, explicitement étiquetée |
| P, I, D, F | Contributions disponibles séparément | Aucun terme manquant complété par zéro |
| Sorties moteur et bornes connues | Proximité des limites de commande | Sans bornes, valeurs brutes uniquement |
| eRPM et nombre de pôles | Fréquences de rotation mécaniques après conversion contrôlée | Sans nombre de pôles, garder les unités électriques |
| Gyro avant et après filtrage | Comparaison spectrale sur plage commune | Sans alignement fiable, aucune estimation de retard |

La reconstruction historique à partir de P reste une option expérimentale isolée. Le gyro utilisé dans cette reconstruction crée une dépendance avec la sortie. Ces données ne peuvent pas alimenter une comparaison qualifiée ni un score de cohérence présenté comme indépendant.

### F03 · Segmenter le vol et explorer sa chronologie

- Afficher sur des pistes distinctes armement, mode, CHIRP, interruptions, consignes, gaz et événements. Une sélection par glissement ouvre une plage libre. Des commandes clavier donnent accès au geste précédent et suivant. La couleur est doublée d’un libellé ou d’un symbole.
- Exclure de l’analyse ordinaire les passages désarmés, les balayages actifs et les fenêtres traversant une coupure ou un changement de mode. Distinguer un firmware capable de CHIRP, le mode de débogage configuré et l’excitation réellement active. Montrer les plages douteuses. Si l’état est ambigu, permettre l’inspection sans les assimiler à du vol libre.
- En V1, qualifier automatiquement les gestes en mode vitesse Acro. Conserver les modes stabilisés dans la chronologie pour examen séparé. Aucun remplissage artificiel entre deux segments.
- Filtrer par famille, axe, sens, état des gaz, statut de mesure et annotation. Permettre le tri temporel ou par grandeur physique. Afficher le nombre filtré sur le total et un bouton de réinitialisation. Un geste sans rebond doit pouvoir servir de témoin.
- Si aucun événement n’est trouvé, distinguer absence de mouvement correspondant, données manquantes et segments exclus. Proposer le tracé libre et les analyses encore disponibles. Ne pas assouplir les seuils en silence.

### F04 · Détecter les mouvements élémentaires

Les seuils sont calculés en temps physique, indépendamment de la cadence. La consigne décrit l’intention observée. Le gyro intervient ensuite pour mesurer la réponse. Les détecteurs produisent un instant de référence t₀, un intervalle, une famille, un axe éventuel, un sens et les conditions d’observation.

| Famille | Règle initiale à calibrer | Définition de t₀ et résultat |
|---|---|---|
| Arrêt de consigne | Pic absolu ≥ 150 °/s durant les 150 ms précédentes, entrée dans ±40 °/s maintenue 60 ms, sans inversion forte avant le retour. Espacer les arrêts d’un même axe de 250 ms | Première entrée dans la bande. Mesurer pic, sens et durée pic-retour. Signaler un plateau de consigne |
| Inversion | Passer de ≥ 150 °/s à ≤ −150 °/s ou réciproquement en 200 ms au plus, sans maintien de 60 ms au neutre | Premier franchissement de zéro dans le sens retenu. Afficher amplitudes, délai de changement de signe du gyro et axe |
| Variation de gaz | Écart signé ≥ 20 points en valeur absolue en 200 ms au plus. Fusionner les détections superposées de même sens | Premier franchissement du seuil par rapport au début de la variation. Montrer début, fin, amplitude et sens |

Un passage par zéro bref suivi d’une inversion ne compte pas comme un arrêt. Pour une inversion oscillante, retenir le premier passage menant au seuil opposé et regrouper les détections de même transition. Conserver les gestes simultanés sur deux axes et les relier visuellement. Les compteurs distinguent événements par axe et passages distincts.

**Contexte des gaz.** Sur ±150 ms autour de l’arrêt, afficher le minimum et la moyenne avant le retour. Marquer « gaz bas » si le minimum atteint 5 % ou moins, « reprise » si une hausse rapide suit ce minimum, « maintenus » si l’étendue reste sous 10 points au-dessus de 5 %, « variables » sinon. La reprise peut coexister avec les gaz bas. Si le signal manque, afficher « inconnus ». Les gaz bas ne prouvent pas que les moteurs sont arrêtés.

### F05 · Inspecter un geste

Ouvrir par défaut de t₀ − 300 ms à t₀ + 500 ms, limité aux données disponibles. Montrer d’abord consigne et gyro sur la même échelle, erreur de suivi, gaz et limites temporelles. Permettre d’ajouter les autres axes, P/I/D/F, moteurs, eRPM et gyro non filtré. Les pistes partagent zoom et curseur temporel. Les axes et unités restent lisibles.

Le curseur précise le temps absolu dans la session, le décalage à t₀ et les valeurs des échantillons d’origine. Un intervalle sans données apparaît vide. Le pilote peut épingler deux curseurs pour lire Δt et Δvaleur, rétablir le cadrage et copier une référence textuelle contenant fichier, session, axe et horodatage.

Afficher séparément **mesure**, **interprétation possible** et **limite**. Exemple de formulation fictive : « Le gyro passe à −52 °/s 34 ms après le retour au neutre. Une consigne opposée apparaît à 29 ms. Le rebond autonome ne peut pas être isolé. » Une nouvelle consigne ne prouve pas une correction involontaire.

### F06 · Mesurer la réponse après un arrêt

Pour une consigne r, un gyro filtré y et le signe d du mouvement initial, définir l’erreur de suivi e = r − y et l’excès dans le sens du geste u = d × (y − r). Toutes les vitesses sont en °/s. Calculer avec les temps réels en secondes, dans le repère de l’axe du drone.

La fenêtre d’observation commence à t₀. Elle finit au premier de ces événements : 250 ms écoulées, sortie de la consigne de ±40 °/s pendant au moins 10 ms, coupure, changement de mode ou fin du vol. Retenir le début de la sortie confirmée. Marquer le motif de fin. Les valeurs suivantes sont proposées pour la recette et restent à calibrer.

| Mesure | Définition | Restitution |
|---|---|---|
| Rotation résiduelle maximale | Intégrale cumulée de u par trapèzes depuis t₀, maximum positif incluant le point initial zéro | Degrés et instant du maximum. Il s’agit d’un écart intégré par axe, pas d’une orientation 3D |
| Retour après le maximum | Maximum précédent moins minimum ultérieur de la même intégrale | Degrés. Distinguer retour vers la cible et dépassement de celle-ci |
| Pic inverse du gyro | Maximum de −d × y après t₀, borné à zéro si aucune inversion | °/s et instant. Un rebond candidat exige aussi une excursion inverse ≥ 20 °/s pendant 10 ms avant toute nouvelle commande |
| Stabilisation observée | Première entrée durable dans une erreur absolue ≤ 20 °/s, maintenue au moins 40 ms et sans sortie ultérieure dans la fenêtre | Millisecondes, « non observée à 250 ms » ou « observation interrompue » |
| Erreur RMS | Racine de la moyenne temporelle de e² sur la fenêtre commune | °/s, plage et durée. Comparer à horizon identique |
| Limite moteur | Distance à la borne la plus proche après normalisation par la plage de commande. Marquer ≤ 2 % durant au moins 10 ms | Moteur, borne, durée et simultanéité. Aucune conclusion directe sur la poussée disponible |

Conserver les mesures partielles comme telles. Une valeur tronquée n’entre pas dans un classement de mesures complètes. Un horizon réduit doit être annoncé et recalculé des deux côtés. Pour une variation de gaz, afficher l’énergie gyro de 20 à 90 Hz avant et après sur deux fenêtres valides de 250 ms et l’activité de consigne correspondante. Signaler une hausse mesurée sans diagnostiquer automatiquement du propwash. Si la bande dépasse Nyquist, désactiver la mesure.

### F07 · Trouver et examiner un témoin

1. L’action « Trouver un geste similaire » part d’un arrêt. Chercher dans la même session en excluant le geste lui-même et toute fenêtre qui le recouvre. Le pilote peut étendre la recherche à des sessions choisies. Présenter machine, firmware, profil et différences de réglages importantes. Demander de confirmer l’identité de machine si elle est ambiguë avant de qualifier la comparaison.
2. Filtrer sur famille, axe, sens, mode, source de consigne et contexte de gaz compatibles. Seuils exploratoires issus de la démo : différence de pics ≤ 20 % du plus fort, temps pic-retour à 30 ms près et gaz moyens à 10 points près. Si le pic est plafonné, signaler la durée ambiguë et ne pas présenter un appariement certain.
3. Classer par proximité des consignes, de la pente de retour, des commandes sur les deux autres axes, des gaz et, si disponibles, de la tension par cellule et du régime avant le geste. Afficher les différences et critères inconnus. Le rebond, le gyro de sortie et les performances après le geste ne servent jamais à choisir un témoin.
4. Afficher jusqu’à cinq candidats ordonnés et le nombre total. Permettre une recherche stricte divisant les trois tolérances numériques par deux. Si aucun témoin ne passe, indiquer les motifs et proposer une sélection manuelle étiquetée « conditions différentes ».
5. Aligner les deux événements à leur propre t₀, sans déformation temporelle. Passer de la juxtaposition à la superposition avec échelles communes, deux consignes et deux gyros identifiables. Montrer A, B et B − A par mesure compatible. Inverser A/B doit inverser le signe de l’écart. Une unité ou une durée incompatible bloque le delta concerné.
6. L’utilisateur peut choisir un autre témoin, écarter un candidat et annuler l’exclusion. En V1.0 la conclusion reste attachée à la paire. Aucun classement général des configurations.

### F08 · Qualifier la couverture et annoter

Pour chaque axe et contexte, afficher le nombre de candidats, de gestes inspectables, de mesures complètes, d’exclusions par motif et de témoins disponibles pour le geste actif. Un événement peut avoir plusieurs motifs. Le total dédupliqué reste visible.

| État | Sens pour le pilote |
|---|---|
| Mesuré | Signaux nécessaires présents et observation complète |
| Partiel | Mesure limitée à un intervalle ou à un sous-ensemble des signaux |
| Indéterminé | Données présentes mais insuffisantes pour isoler le phénomène |
| Indisponible | Champ absent, unité inconnue ou décodage incompatible |

Séparer l’état d’une mesure de la qualité d’une comparaison. Un arrêt mesuré sans témoin reste mesuré. Les résultats scientifiques affichent également les fréquences retenues et les causes de rejet.

Autoriser « confirmé », « mal classé », « exclu » et une note libre. Conserver étiquette d’origine, correction, auteur local implicite et date. Exclure un événement retire sa candidature aux comparaisons et actualise les compteurs. Annuler restaure l’état. Réouvrir le même fichier retrouve ses annotations. Après changement du détecteur, proposer une vérification des annotations orphelines.

### F09 · Ouvrir les analyses scientifiques

- **Bruit.** Afficher la densité spectrale de puissance par axe en (°/s)²/Hz, son échelle logarithmique avec référence explicite, puis une carte fréquence × gaz si disponible. Permettre la comparaison gyro avant/après sur échantillons communs. Distinguer une case vide d’une puissance faible.
- **Suivi.** Présenter gain, phase et cohérence entre consigne directe et gyro filtré avec méthode de Welch. Afficher cadence, durée de fenêtre, résolution, nombre de fenêtres, excitation et bandes exploitables. Ne pas prolonger les courbes à travers les régions rejetées.
- **Réponse indicielle.** Proposer une estimation régularisée de Wiener pour les régimes comparables, clairement distincte d’un arrêt réellement mesuré. Montrer la dispersion entre manœuvres. Si la bande excitée ou la répétabilité ne permettent pas de contraindre la montée ou le pic, masquer ces chiffres et expliquer le refus. Ne jamais présenter l’IFFT d’un spectre lacunaire rempli de zéros comme une mesure.
- **CHIRP.** Isoler les balayages identifiés et permettre leur inspection. Les conserver comme référence expérimentale séparée. La comparaison descriptive avec le vol libre suit F13. Aucune correction automatique du feedforward en production V1. Voir [étude](../autotune-sans-chirp.md) et [résultats sur données réelles](../vols_chirp.md).
- Un changement d’axe, de plage ou de régime actualise les compteurs, les courbes et leurs limites ensemble. Les fenêtres à l’origine d’un résultat sont repérables sur la chronologie.

### F10 · Explorer librement les signaux et les exporter

L’explorateur fonctionne avant la fin des analyses. Un catalogue recherchable expose tous les champs décodés de la session, y compris les champs inconnus en unités brutes. Distinguer signaux enregistrés, normalisés et calculés. La sélection d’un signal affiche source, unité, cadence et plages manquantes.

| Vue fournie | Pistes initiales |
|---|---|
| Suivi PID | Consigne, gyro filtré et erreur par axe |
| Contributions | P, I, D, F et somme des termes effectivement disponibles, marquée partielle si nécessaire |
| Moteurs | Commandes, minimum, maximum, écart entre deux moteurs choisis, proximité des bornes et eRPM |
| Filtrage | Gyro avant/après, D et énergie vibratoire locale sur bande choisie |
| Radio | Positions des manches si enregistrées et consignes. Indiquer clairement les données manquantes |
| Alimentation | Tension, courant et puissance électrique V × A si les unités et horodatages le permettent |
| Personnalisée | Pistes choisies, dont accélération angulaire et poids relatif des termes PID |

- Ajouter, retirer, réordonner et masquer les courbes, régler couleur, échelle et regroupement par unité. Enregistrer, dupliquer, renommer et supprimer un modèle local. Un modèle rouvert sur un autre vol conserve les emplacements des champs absents.
- Synchroniser les curseurs, le zoom et la sélection temporelle avec F05. Ouvrir cette sélection dans PID, bruit ou comparaison. Une vue réduite doit préserver les pics et les coupures.
- **CSV** : choisir la session, les champs et la plage, avec aperçu des colonnes et du volume. Exporter une ligne par trame principale native, temps d’origine, temps relatif en µs, unités dans les en-têtes, séparateur virgule, décimales avec point et UTF-8. Les valeurs absentes restent vides. Les champs lents sont annotés comme états maintenus ou exportés dans un fichier à leur cadence. Ne jamais exporter les seuls points affichés après réduction. Exclure les coordonnées et identifiants sensibles par défaut. Un export annulé doit être signalé.

### F11 · Caractériser le suivi et les contributions PID

Sélection commune à F09, F12 et F13 : axe, session, intervalle, mode, plage de gaz, plage de régime si connue et amplitude de consigne. Indiquer combien de temps et de fenêtres restent utilisables. Tout filtre actif est visible et réinitialisable.

| Analyse | Résultat et limites |
|---|---|
| Suivi de consigne | RMS, médiane et 95e percentile de l’erreur absolue, répartition par sens, amplitude et régime. Un clic ouvre les plus grands écarts dans l’explorateur |
| Réponse indicielle | Superposer les axes ou des régimes. Afficher montée de 10 à 90 % du plateau, dépassement relatif au plateau et stabilisation à ±2 % si le plateau est identifiable. Publier horizon, dispersion et effectif |
| Feedforward | Afficher F, variation de consigne et erreur pendant l’attaque. Comparer les gestes avec ou sans contribution mesurée. Distinguer F absent, désactivé et actif |
| D et amortissement | Montrer l’opposition de D à l’accélération, l’énergie haute fréquence et les rebonds sur gestes comparables. L’efficacité est une observation contextualisée. Aucun gain causal attribué à D |
| I et dérive | Montrer accumulation, retour vers la valeur initiale, erreur persistante et temps passé près d’une limite connue. Signaler les limites inconnues |
| Couplage | Sur mouvements dominés par un axe, mesurer la réponse transverse, les consignes secondaires et le nombre de cas. Écarter les commandes simultanées trop importantes et signaler les axes insuffisamment isolés |
| Bode | Gain, phase, cohérence et première coupure descendante à −3 dB par rapport au plateau basse fréquence validé. Si la bande observée se termine avant la coupure, indiquer « franchissement non observé » |

Pour les mesures de réponse, afficher « plateau indéterminé », « seuil non atteint » ou « durée insuffisante » si nécessaire. Une courbe simulée ou reconstruite reste distinguée d’un échantillon de vol. Toutes les métriques conservent leur méthode et les exclusions.

#### Suivi partiel et gestes comparables · 0.5

1. Donner un état indépendant aux mesures temporelles, au transfert de Welch, aux reconstructions Wiener et FIR expérimentales et à la référence CHIRP. Garder les résultats disponibles lors d’un refus. Pour chaque axe, indiquer durée, nombre de fenêtres, résolution, bandes continues et premier motif de rupture. Une raie isolée reste consultable. La fin de couverture ne désigne aucune coupure.
2. Repérer sur la consigne les attaques, inversions et arrêts candidats, dont les rotations rapides en roulis ou tangage. Regrouper les fenêtres d’un même geste. Afficher avant et après le geste la consigne et le gyro, le sens, les gaz, les axes secondaires, le régime et la saturation si connus. Permettre l’exclusion et le retour aux trames. Expliquer quels gestes comparables manquent.
3. Par famille de gestes, afficher erreur RMS et erreur d’attaque, retard apparent avec bande de calcul, rebond après relâchement si consigne stabilisée, oscillations et dispersion selon les gaz. Montrer le poids des gestes dominants. Un seul geste documente un cas local. La recherche de gestes similaires entre vols reste en 0.7.
4. Distinguer pour chaque reconstruction prédiction sur gestes réservés et réponse indicielle inférée. Montrer méthode, effectif indépendant, dispersion, sensibilité et limites. Masquer séparément une montée, un pic ou une stabilisation non identifiables. Un bon suivi lent ne valide pas un pic rapide. Une reconstruction expérimentale ne justifie aucun conseil à elle seule.

### F12 · Analyser les filtres, le bruit et les résonances

1. Choisir gyro brut, gyro filtré, D ou tout signal numérique adapté. Basculer entre amplitude FFT, densité de puissance, spectrogramme temporel, cartes fréquence × gaz et fréquence × RPM par moteur. Afficher fréquence en Hz, intensité, unité, résolution, couverture par case et limites de Nyquist. Une cellule sélectionnée ouvre les plages contributrices.
2. Superposer les fréquences de rotation et leurs harmoniques dans la bande observée. Afficher le moteur, le rang et les hypothèses de conversion. Sans télémétrie fiable, désactiver la carte RPM. Sans nombre de pôles, garder uniquement la télémétrie électrique. Ne jamais assimiler les gaz au régime.
3. Repérer des pics au-dessus du bruit de fond et leur évolution avec le régime. Distinguer une composante suivant un moteur d’une fréquence persistante. Afficher largeur, amplitude, axes, régimes et récurrence. Proposer une inspection mécanique comme hypothèse seulement.
4. Comparer avant/après sur des fenêtres identiques. Afficher atténuation par fréquence et retard apparent sur les bandes cohérentes. En l’absence du gyro avant filtrage, conserver l’analyse du bruit résiduel. Un retard de la chaîne entière ne devient pas celui d’un étage particulier.
5. Afficher un schéma de la chaîne gyro et de la branche D du firmware reconnu. Pour chaque filtre, exposer type, activation, fréquence ou plage dynamique, paramètres source, réponse théorique si modélisée et mesure si les entrées/sorties existent. Distinguer « désactivé », « inconnu » et « non modélisé ». Si l’ordre des étages ne peut être vérifié, afficher la liste sans inventer d’ordre. Une coupure configurée et une coupure mesurée ont des styles distincts.

### F13 · Confronter CHIRP et vol libre

- Lister les balayages avec axe, début, durée, étendue fréquentielle, répétition et méthode de détection. Proposer l’inspection des incertains et l’exclusion manuelle. L’activation d’un mode debug ne suffit pas à valider un balayage.
- Choisir une répétition ou une référence issue de répétitions compatibles. Afficher leur dispersion et la raison du rejet d’un balayage incomplet. Sélectionner le vol libre de la même session en priorité. Une autre session nécessite contrôle de la machine, des réglages, du mode et du régime.
- Superposer les courbes de gain et phase, afficher séparément la cohérence, les bandes disponibles et l’écart complexe sur les fréquences communes uniquement. Montrer les points retenus sur les courbes et le nombre de fréquences sur le total. S’il n’y a aucun point commun, conserver les courbes séparées sans synthèse numérique.
- Signaler le feedforward, les changements de profil et les données de régime absentes. Expliquer qu’une différence peut venir de la voie de consigne ou des conditions de vol. Les deux méthodes ne sont pas déclarées équivalentes. Les marges, le réglage automatique et la compensation de F restent hors de ce calcul V1.

- En 0.5, vérifier le point d’injection et le chemin de F avant un écart numérique. Si les transferts ne sont pas comparables, montrer les résultats séparés avec le motif. Garder les balayages hors apprentissage du modèle de vol libre.

### F14 · Diagnostiquer et justifier chaque constat

Un diagnostic rassemble un phénomène, les événements concernés, les conditions, le nombre de cas observés sur les cas éligibles, les mesures et leurs unités, les hypothèses concurrentes, les limites et la prochaine vérification. La sévérité décrit l’amplitude et la répétition du phénomène. La confiance dépend de la qualité des données. Les afficher séparément avec leurs critères. Les seuils de sévérité sont à calibrer. Avant qualification, afficher « à examiner » avec valeurs mesurées.

| Famille | Déclencheur candidat | Preuves à ouvrir |
|---|---|---|
| Contrôle | Rebond après arrêt, retard, erreur persistante, oscillation, réponse transverse | Consigne, gyro, nouvelle commande, P/I/D/F, gestes témoins |
| Filtrage | Excès d’énergie après filtrage, faible atténuation ou retard apparent | Spectres alignés, plage de cohérence et filtres configurés |
| Mécanique | Pic persistant ou excès associé aux harmoniques d’un moteur | Carte RPM, autres moteurs, axes et occurrences comparables |
| Autorité | Commande près d’une borne, déséquilibre ou réponse dégradée à gaz bas | Bornes, moteurs, gaz, eRPM et état de la batterie si disponible |
| Reprise de gaz | Oscillations après une baisse ou une reprise, compatibles avec du propwash | Bande 20–90 Hz, commandes simultanées, plages témoins hors variation et niveau de bruit |

Filtrer par famille, axe, régime, sévérité et confiance. Dédupliquer les alertes qui décrivent le même passage sans supprimer les hypothèses. Chaque carte ouvre au moins une preuve au bon instant ou une fenêtre spectrale. Une alerte sans cas témoin le mentionne. Permettre de noter, masquer et réafficher un constat. Un diagnostic invalide après modification d’un profil est recalculé ou marqué obsolète. Depuis chaque constat, ouvrir les conseils associés (F18). Une corrélation isolée ne suffit ni à conseiller une modification ni à conclure à une panne.

### F15 · Comparer plusieurs vols et configurations

Proposition initiale de **deux à quatre sessions** simultanées, dont une référence A modifiable. Autoriser des machines distinctes en comparaison descriptive avec un avertissement visible. Ne pas les utiliser comme témoins qualifiés d’un même drone.

- Comparer firmware, rates, P/I/D/F, TPA, filtres, modes, matériel connu et cadence. Lister les différences et champs non comparables. Un alias entre versions n’est rapproché que si le sens et l’unité concordent. Un champ absent n’est jamais assimilé à un paramètre désactivé.
- Superposer réponses indicielles, spectres et indicateurs avec légende stable par session, échelles et conditions communes. Autoriser une plage propre à chaque session. Documenter les chevauchements de régime, les durées, les réglages d’estimation et les bandes retenues. Masquer un delta si les méthodes ou unités diffèrent.
- Pour chaque session B, afficher B − A et, si la référence est non nulle et la grandeur adaptée, le pourcentage relatif. Une différence de dB reste en dB. Ne pas superposer sur un temps absolu commun deux vols non synchronisés. Pour les gestes individuels, utiliser F07.
- Montrer les limites de comparabilité avant les résultats. Un pilote peut examiner des différences observées sans les attribuer à un changement précis. Aucune inférence de supériorité globale en V1.0.

### F16 · Gérer une bibliothèque locale de drones

Créer, modifier, archiver et restaurer un profil avec nom obligatoire, photo facultative, taille, masse avec batterie de référence, moteurs, KV, nombre de pôles, hélices, carte, ESC et batterie. Enregistrer les unités et accepter les valeurs inconnues. Refuser les grandeurs physiques impossibles, dont le nombre de pôles nul ou impair.

Proposer l’association d’un vol au profil par nom et carte. Le pilote confirme, corrige ou laisse le vol non affecté. Une session appartient à un seul profil à la fois. Une même source multisession peut alimenter différents profils. Filtrer la bibliothèque par machine, firmware, date connue ou configuration. Présenter les réglages observés et leurs fichiers sources.

Conserver les données de vol originales et les métadonnées matérielles retenues lors de l’association. Une modification ultérieure du drone ne réécrit pas les vols passés. Corriger explicitement une donnée de session déclenche le recalcul des résultats dépendants. Les contradictions avec l’en-tête restent visibles. Dissocier ou archiver un profil conserve journaux et notes.

### F17 · Synthétiser le vol dans le tableau de bord

Afficher dès la lecture la machine déclarée, le profil associé, la session, la durée, le firmware et la qualité du décodage. Compléter progressivement les réglages, le suivi par axe, le bruit, les conditions couvertes et les événements à examiner. Chaque carte indique sa plage, sa méthode et son état. Afficher aussi les gestes sans anomalie et les axes non évaluables.

Un clic ouvre la vue source avec la même plage et les mêmes filtres. Un filtre commun modifié recalcule les cartes concernées, sans réutiliser un résultat d’un autre vol. Aucun score global masquant les compromis. En l’absence de constat, distinguer « aucun écart selon les critères appliqués » et « données insuffisantes ». La carte Tuning Advisor indique la première vérification utile, les blocages et les contrôles en attente. L’accueil sans vol propose l’import et la bibliothèque.

### F18 · Conseiller le pilote dès la V1.0

Le Tuning Advisor s’ouvre depuis la navigation, le tableau de bord, un diagnostic ou une sélection de signaux. Il reprend le vol, le mode, l’axe, le régime et la plage de temps actifs. La première vue sépare **ce qui fonctionne sur cette plage**, **ce qu’il faut vérifier en premier**, **les réglages à envisager ensuite** et **les vérifications en attente**. Les filtres par famille, priorité, axe et statut gardent les blocages visibles sur les cartes concernées.

Chaque carte contient le phénomène observé, son effectif sur les cas admissibles, les mesures et unités, les liens vers les événements et les témoins disponibles, les hypothèses concurrentes, la confiance dans le diagnostic et dans l’action, les réglages concernés et leur valeur enregistrée si connue. Elle explique le sens éventuel du changement, le bénéfice attendu, la contrepartie, les prérequis, le critère à revoir et les raisons de s’abstenir. Un clic sur une preuve restaure sa sélection. Afficher la version de règle et les limites de firmware dans le détail.

En V1.0, les actions possibles sont **conserver, vérifier, envisager une hausse ou envisager une baisse**. Une direction exige une règle qualifiée pour ce contexte, des observations reproductibles, un paramètre identifié et l’absence de conflit. Toute hausse ou baisse recommandée donne une **fourchette de valeurs Betaflight** et la **variation signée** par rapport au réglage enregistré. Une valeur unique est admise si un seul cran est justifié. Aucune commande CLI Betaflight et aucune écriture sur la carte.

Dès l’ouverture, afficher les modifications proposées dans un tableau distinct des contrôles. Chaque ligne indique le réglage, les axes concernés, la valeur actuelle, le sens, la plage proposée dans l’unité du configurateur, l’écart aux deux bornes et la confiance dans la proposition. Exemple fictif de présentation pour un gain D en roulis de 32 : **augmenter à 34–36 (+2 à +4)**. Pour une baisse de 150 à 135–140 Hz, afficher **−15 à −10 Hz**. Ces exemples servent uniquement aux tests d’affichage.

- Expliquer ce qui justifie chaque borne, le compromis recherché, la première valeur à essayer au plus près de l’actuel et le critère de retour au réglage initial. Une plage d’essai ne représente ni un intervalle de confiance statistique ni une garantie de stabilité.
- Si seul le sens est étayé, classer la piste « À confirmer », expliquer ce qui manque pour chiffrer et proposer le prochain relevé utile. En cas de blocage, masquer sens et plage. Si aucune modification n’est proposée, afficher les motifs par famille dès la première vue.
- Pour un choix catégoriel, indiquer l’option à examiner sans fabriquer de plage numérique. Pour un réglage partagé, afficher une seule plage compatible avec tous les axes concernés. Transmettre sur demande une valeur de la plage à F20 pour un étage compatible ou figer la proposition dans F21.

| Famille couverte | Réglages à examiner selon firmware | Éléments à confronter avant de conseiller |
|---|---|---|
| PID et curseurs | P, I, D, D-Max, gain et avance, Master, Damping, Tracking, Stick Response, équilibre Pitch/Roll | Suivi, arrêts, erreur persistante, activité du D, bruit et limites moteur. Montrer les axes affectés par un curseur commun |
| Filtres gyro et D | LPF 1/2, type, bornes dynamiques | Bruit avant/après, retard et étendue de régime observée. Essai statique disponible selon F20 |
| Notches et RPM | Nombre, plage et Q des notches dynamiques, rangs harmoniques, Q et fréquence minimale RPM | Persistance, largeur des pics et correspondance aux moteurs. Distinguer une harmonique observée d’une cause mécanique |
| Feedforward et radio | Gain, boost, lissage, jitter, moyennage, transition, limite de vitesse et RC Smoothing | F réellement enregistré, fronts de consigne, régularité des commandes et données de liaison disponibles |
| Comportement transitoire | Anti-Gravity, I-Term Relax, TPA et Low TPA avec leurs seuils | Variations de gaz, accumulation de I et réponse à commandes comparables de part et d’autre du seuil |
| Motorisation et alimentation | Dynamic Idle, linéarisation de poussée, compensation batterie et limite de sortie moteur | Gaz bas, eRPM, bornes moteur, tension par cellule et configuration matérielle. Sans attribution défendable, demander une vérification |
| Lacet et ressenti | Filtrage du lacet, rates et expo | Distinguer commande radio, consigne et suivi. Demander l’objectif du pilote avant de qualifier une préférence |

Cette liste définit le périmètre d’examen. Elle ne garantit pas une direction pour chaque paramètre. Chaque famille dispose au minimum d’une règle de vérification documentée et d’un cas de refus. Toute piste sans règle validée reste identifiée comme telle. Pour les rates et l’expo, l’objectif facultatif est « conserver », « plus progressif » ou « plus réactif ». Il ne modifie pas les constats physiques.

### F19 · Prioriser et résoudre les contradictions

| Statut | Comportement |
|---|---|
| Recommandée | Action étayée sur la sélection. Préciser s’il s’agit d’un contrôle ou d’une orientation de réglage |
| À confirmer | Hypothèses encore concurrentes ou règle exploratoire. Afficher le test discriminant sans direction |
| Bloquée | Une autre vérification est prioritaire ou deux actions s’opposent. Montrer les dépendances et masquer le sens et les bornes |
| Optionnelle | Préférence du pilote ou compromis non nécessaire à la résolution du phénomène |
| Données insuffisantes | Identifier le champ, les conditions ou la couverture qui manquent. Ne proposer aucun changement |

Ordre par défaut : validité des données, mécanique, moteurs et RPM, filtrage, PID, feedforward et radio, fonctions dynamiques. Une dépendance explicite prime sur cet ordre. Restreindre un blocage à ses axes et régimes, sauf si un curseur partagé étend son effet. Fusionner les conseils équivalents, réunir leurs preuves et empêcher deux directions contraires sur un même réglage. Ne pas additionner une correction via curseur et une correction directe du même gain.

**Cas de référence.** Sur un arrêt Pitch, le rebond est reproductible mais le bruit D est élevé et un pic mécanique persiste. Afficher en premier la vérification du pic et des moteurs, puis la mesure du filtrage. Marquer l’orientation sur l’amortissement comme bloquée avec les preuves concernées. Masquer un conseil ne lève pas ce blocage. Seule une nouvelle évaluation des prérequis le permet.

Lorsque les mesures sont exploitables et qu’aucune règle qualifiée ne justifie une modification, afficher « Aucun changement justifié sur les conditions analysées ». Si les données sont insuffisantes ou le calcul en cours, ne pas présenter cette conclusion. Conserver les parties couvertes et non couvertes séparées.

### F20 · Essayer un filtrage statique hors ligne

Depuis F12 ou un conseil, ouvrir une copie de travail de la configuration. Comparer la référence et une variante saisie par le pilote, avec réinitialisation. Seuls les étages statiques explicitement modélisés et compatibles sont éditables. Une valeur saisie est une hypothèse. La configuration enregistrée du drone reste inchangée.

- Présenter réponse théorique, atténuation par bande, phase et retard de groupe. Indiquer cadence de calcul, domaine valide et étages absents du modèle.
- Si l’entrée de l’étage, la cadence et l’alignement sont vérifiés, rejouer les deux scénarios sur la même trace. Afficher l’énergie résiduelle et, si la branche D est connue, une estimation de l’énergie transmise à D. Distinguer mesures enregistrées et résultats simulés.
- Si le log est sous-échantillonné ou si l’entrée exacte est inconnue, rester en mode théorique et expliquer pourquoi. Un gyro déjà filtré ne remplace jamais l’entrée brute. Les filtres adaptatifs et RPM restent informatifs en V1.0.
- Ne pas extrapoler à la stabilité, à la température moteur ou à la trajectoire du drone. La variante ne peut pas débloquer une action à elle seule.

### F21 · Vérifier une modification sur un second vol

1. Depuis une carte, enregistrer une fiche locale avec le vol A, le réglage examiné, l’axe, le contexte, la métrique cible, le sens attendu, les indicateurs à surveiller et les preuves initiales. Exemple : réduire le pic inverse sans dégrader le bruit D ni le suivi.
2. Choisir le vol B après modification externe. Vérifier l’identité de machine, la version du firmware et les différences réellement lisibles dans les en-têtes. Une note du pilote reste distincte d’une modification constatée. Signaler les réglages simultanément modifiés.
3. Réutiliser F07 et F15 pour rapprocher les conditions et afficher A, B, B − A, unités, effectifs et exclusions. Afficher par indicateur « évolution favorable observée », « défavorable », « écart non discernable » ou « indéterminé ». Documenter la tolérance de mesure. Sans tolérance qualifiée, rester descriptif.
4. Si les conditions ne se recouvrent pas, si la modification n’est pas vérifiable ou si plusieurs changements empêchent l’attribution, conserver les écarts observables et marquer la conclusion sur le réglage « indéterminée ». Une amélioration accompagnée d’une dégradation est un compromis explicite. Aucun verdict statistique en V1.0.
5. Conserver la fiche après redémarrage, la rouvrir, la réévaluer explicitement ou l’archiver. Une nouvelle règle ou une source modifiée ne réécrit pas le constat initial.

## 4. Recette et décision de livraison

| Test | Exigences | Résultat attendu |
|---|---|---|
| T01 · Lot hétérogène | F01–02 | Même contenu renommé, autre contenu homonyme, fichier illisible et deux sessions dont une courte. Un seul doublon, deux sessions visibles, erreur isolée, aucun original modifié |
| T02 · Normalisation | F02 | Deux signaux physiques identiques encodés en résolution standard et ×10 donnent les mêmes mesures à la quantification près. Sans F ou debug, les pistes manquent sans bloquer le gyro |
| T03 · Modes et lacunes | F03–04 | Aucun geste ordinaire ne chevauche CHIRP, désarmement, coupure ou transition de mode. Le jeu actuel contient 42 balayages attendus |
| T04 · Frontières | F04 | Tester 149 et 150 °/s, maintien de 59 et 60 ms, inversion sans arrêt, gaz à 5 %, reprise et simultanéité sur deux axes. Répéter à plusieurs cadences |
| T05 · Intégration | F05–06 | Consigne nulle, gyro à +100 °/s pendant 50 ms après une rotation positive donnent 5° d’excès sur cette durée. Le cas miroir donne le même résultat orienté. Une commande à 70 ms interrompt la suite |
| T06 · Comparaison | F07 | Changer uniquement le gyro ne modifie ni les témoins proposés ni leur ordre. Le décalage réel de réponse est conservé. Un geste isolé ne se propose jamais lui-même |
| T07 · Absence de preuve | F07–08 | Aucune paire compatible, gaz inconnus ou observation interrompue produisent des statuts explicites. KayouMini doit rester navigable même sans arrêt rapide |
| T08 · Annotations | F08 | Exclure, relancer, rouvrir le fichier renommé, réintégrer puis changer la version du détecteur sans perte silencieuse |
| T09 · Signaux contrôlés | F09 | Sur excitation large bande et retard connu, retrouver le signe de phase et le gain dans la bande validée. Un ton isolé ou une seule fenêtre ne produit pas une réponse large bande qualifiée |
| T10 · Utilisabilité | F01–09 | Hors réseau, retrouver un arrêt, ouvrir son témoin, expliquer une mesure absente et revenir au même zoom. Annuler un second import sans perdre la première analyse |
| T11 · Explorateur et CSV | F10 | Sauver une vue, la rouvrir sans un champ, vérifier qu’un pic bref survit au zoom. Exporter une plage et comparer le nombre de lignes, les unités et les valeurs manquantes aux trames |
| T12 · Suivi PID | F11 | Signal à retard connu, plateau absent, F nul puis absent, commande transverse simultanée. Vérifier les chiffres disponibles et les refus |
| T13 · Bruit et RPM | F12 | Sinus d’amplitude connue, rampe de régime et pic fixe. Vérifier amplitude, puissance, harmonique et disparition de l’échelle mécanique sans pôles |
| T14 · Chaîne de filtrage | F12 | Filtre connu sur signal synthétique puis firmware inconnu. Comparer théorie, atténuation et retard sans attribuer un effet à un étage non observé |
| T15 · CHIRP | F13 | Deux répétitions par axe sur le corpus, puis répétition absente et bandes disjointes. Vérifier les bornes, exclusions et l’absence de delta sans intersection |
| T16 · Diagnostics | F14 | Même pic inverse avant puis après une nouvelle consigne. Seul le premier peut devenir un rebond candidat. Vérifier les liens temporels, les cas exclus et les témoins |
| T17 · Multivol | F15 | Deux puis quatre sessions à cadences différentes, réglage absent et référence nulle. Changer de référence, contrôler légendes, unités et deltas sans division par zéro |
| T18 · Profils | F16 | Deux drones homonymes, un journal multisession et une correction de pôles. Vérifier la confirmation, le recalcul ciblé et la conservation des annotations après archivage |
| T19 · Tableau de bord | F17 | Changer de session pendant le calcul, ouvrir une carte puis revenir. Aucun résultat périmé, aucune carte sans lien ni motif d’indisponibilité |
| T20 · Parcours complet | F01–F21 | Sur poste hors réseau, exécuter les quatre parcours du §2, fermer puis rouvrir, retrouver profils, modèles et notes. Vérifier l’intégrité des originaux |
| T21 · Conseil traçable | F18 | Tester chaque famille avec un cas évaluable et un refus. Vérifier les liens de preuve, les limites, la version, les bornes, les écarts signés, les unités, le cas à un seul cran, la concordance Qt/JSON et l’absence de commande applicable |
| T22 · Abstention | F18–F19 | Distinguer données suffisantes sans écart, champ absent, réglage désactivé, firmware inconnu et calcul en cours. Aucun avis rassurant par défaut |
| T23 · Conflits | F19 | Rebond, bruit D élevé et pic mécanique. Vérifier la priorité, le blocage persistant après masquage et le traitement d’un curseur partagé entre axes et le refus de plages disjointes même de même sens |
| T24 · Variante statique | F20 | Comparer un filtre connu à une référence numérique. Une variante identique donne un écart nul. Entrée inconnue ou décimée → théorie seule. Vérifier réinitialisation et intégrité de la configuration |
| T25 · Vérification | F21 | Un changement vérifiable améliore la cible et dégrade un indicateur secondaire. Afficher le compromis. Plusieurs changements ou régimes disjoints empêchent l’attribution |
| T26 · Réévaluation | F18–F21 | Rouvrir après redémarrage, corriger une métadonnée puis changer de règle. Préserver la fiche initiale, invalider les résultats dérivés et reproduire le classement à entrées identiques |
| T27 · Suivi partiel | F11, F13 | Rejouer les 21 couples modernes et les deux logs sans consigne. Vérifier la navigation sur bandes disjointes, un geste dominant et des gestes répétés, avec et sans saturation. Un refus Wiener conserve les observations valides |
| T28 · Identification causale | F11, F13 | Exciter un retard pur et des systèmes amortis par les consignes réelles. Comparer FIR et Wiener avec bruit, saturation et trous. Interdire toute fuite entre ajustement et test. Refuser un faux pic ou un pic dépendant du modèle malgré une bonne prédiction lente |

**Avant d’afficher une détection comme fiable**, faire annoter indépendamment des plages entières comprenant des cas négatifs, arbitrer les désaccords et garder une machine hors calibration. Calculer précision et rappel par famille, axe et régime avec rapprochement un à un des événements. Objectif initial proposé de 90 % de précision pour les arrêts qualifiés, avec rappel, effectif et intervalle publiés. Décider du rappel minimal et de la tolérance d’horodatage après mesure de l’accord humain, avant évaluation finale. Faute de validation, utiliser le mot « candidat ».

Les [102 candidats et 31 paires du prototype](../v1-fpvpidlab.md) servent à détecter une régression de la méthode historique. Ces effectifs ne constituent ni des annotations humaines ni un quota imposé à la V1. Le corpus contient un seul appareil avec feedforward actif et trop peu de répétitions indépendantes pour promettre un verdict de réglage.

## 5. Arbitrages proposés

| Décision | Valeur proposée | Moment de révision |
|---|---|---|
| Public de départ | Pilote Acro qui dispose déjà de Blackbox | Après les premiers essais d’usage |
| Priorité de réalisation | Socle et explorateur → mesures PID et filtres → événements et témoins → comparaison, conseils et synthèse | À chaque jalon du plan |
| Diffusion | Application de bureau Qt hors ligne sous Linux et Windows x64, validation sur les deux plateformes avant diffusion élargie | Après qualification du décodeur |
| Paramètres scientifiques | Valeurs exploratoires visibles, profils de règles versionnés | Après annotation et essais sur machines indépendantes |
| Critère de succès produit | Un pilote réalise les quatre parcours du §2 et reconnaît une comparaison indéterminée | Test à réaliser sur tâches observées |
