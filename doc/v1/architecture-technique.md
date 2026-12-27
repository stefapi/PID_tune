# pid_tune 1.0 · Architecture technique proposée

[Plan par version](plan-developpement.md) · [Spécifications fonctionnelles et recette](specifications-fonctionnelles.md) · [Prototype de comparaison](../arrets_v1.html) · [Banc de validation](../vols_chirp.py)

## 1. Décision d’architecture

Livrer une **application de bureau Qt pour Linux et Windows**. PySide6 Essentials fournit les widgets natifs de bureau et le dessin avec QPainter. L’utilisateur peut exploiter les vols hors ligne, sans serveur HTTP, navigateur ni moteur web. Les fichiers, les calculs et les annotations restent sur le poste.

Le noyau Python reste indépendant de Qt. La CLI et la fenêtre importent les mêmes journaux et partagent les caches. La fenêtre affiche les résultats produits par le noyau. Les futurs tracés interactifs pourront utiliser pyqtgraph après validation des performances sur les volumes du corpus.

### Schéma d’exécution

```mermaid
flowchart TB
    Pilote["Fenêtre Qt · PySide6"]
    CLI["CLI de validation"]
    API["Adaptateur Qt · travail en arrière-plan"]
    APP["Cas d’usage et contexte de sélection"]
    LIB["Bibliothèque · profils et configurations"]
    VIEW["Explorateur et export CSV"]
    MULTI["Comparaison multivol et synthèse"]
    JOB["Tâche de calcul annulable"]
    DEC["Adaptateur de décodage"]
    CORE["Catalogue de signaux et calculs Python"]
    ANALYSIS["PID · filtres · CHIRP · événements"]
    DIAG["Diagnostics et preuves"]
    ADV["Tuning Advisor · règles, dépendances et priorités"]
    SIM["Essai de filtres statiques"]
    CHECK["Vérification avant et après"]
    DB[("SQLite · index et annotations")]
    CACHE[("Fichiers locaux · Arrow IPC et résolutions graphiques")]
    Pilote -->|Signaux Qt| API
    API --> APP
    CLI --> APP
    APP --> LIB --> DB
    APP --> VIEW --> CACHE
    APP --> MULTI --> DB
    APP --> DB
    APP -->|Travail identifié et annulable| JOB
    JOB --> DEC --> CORE
    CORE --> ANALYSIS --> DIAG
    ANALYSIS --> CACHE
    DIAG --> CACHE
    DIAG --> ADV --> CACHE
    CORE --> SIM --> CACHE
    APP --> CHECK
    CHECK --> MULTI
    CHECK --> DB
    CORE --> CACHE
    APP -->|Lecture des extraits| CACHE
    JOB -->|Résultat et état| APP
```

L’interface et la CLI appellent les mêmes cas d’usage. Les calculs numériques ignorent Qt et SQLite. La fenêtre gère la navigation, le rendu et les sélections.

## 2. Socle technique et limites de responsabilité

| Bloc | Choix initial | Mission |
|---|---|---|
| Exécution | CPython 3.14, pyproject.toml et verrouillage uv | Environnement reproductible, commande de test et paquets |
| Calcul | NumPy, SciPy, structures de données typées | Traces colonnaires, FFT, intégrales, détection et distances |
| Distribution | PyInstaller, exécutable autonome par plateforme | Embarquer Python, Qt, Orangebox et les dépendances numériques |
| Interface | PySide6 Essentials, Qt Widgets et QThread | Rendu, événements, progression et annulation coopérative |
| Signaux | QPainter pour les segments et les courbes interactives | Curseur et zoom partagés, superpositions, tracés discontinus |
| Stockage | SQLite via sqlite3, Arrow IPC par session et bloc | Index transactionnel, annotations durables, tableaux binaires recréables et lisibles par segments |
| Tests | pytest, Qt hors écran, test du binaire autonome | Comparaison numérique, cas limites, contrats et parcours hors ligne |

**Organisation du jalon 0.1.** Un projet uv à la racine gère Python, le verrouillage des dépendances, les tests et la construction du paquet. Le point d’entrée installé `pid-tune` et `python -m pid_tune` appellent tous deux `cli.main`.

```text
src/pid_tune/
  desktop/            fenêtre Qt, synthèse et consultation des sessions
    explorer.py       sélection, navigation et export CSV en arrière-plan
    plot.py           tracé Qt et curseurs synchronisés
  cli.py              arguments, sorties JSON et codes de retour
  importer.py         orchestration par fichier et par session
  blackbox/
    headers.py        sessions, métadonnées, échelles et unités
    settings.py       dictionnaire versionné, alias et validation des réglages
    orangebox/        lecture binaire, prédicteurs, événements et reprise
    decode.py         lots Arrow et conversion des valeurs physiques
    audit.py          comparaison optionnelle avec le décodeur externe
  analysis/
    explorer.py       projection Arrow, calculs, réduction et export natif
    timeline.py       cadence, armement et balayages CHIRP
    continuity.py     contrôle des compteurs et reprises
    flight_modes.py   segmentation et exclusions du vol libre
    capabilities.py   prérequis par axe et conversions moteur à la demande
  storage/
    cache.py          instantanés, empreintes et index SQLite
    arrow.py          écriture par blocs et projection des colonnes
tests/                tests de contrats, récupération et validation du corpus
scripts/              mesures de performance
research/             références historiques hors distribution
data/blackbox/chirp/  journaux de qualification hors distribution
```

Le module `importer` relie décodage, stockage et calculs. Le stockage Arrow reçoit un itérable et une fonction de normalisation. Il fournit à l’analyse une lecture répétable des colonnes demandées. Les calculs ne lancent aucun exécutable et ne connaissent pas l’index SQLite. Le code de comparaison reste facultatif. La CLI transmet au noyau les chemins et les options choisis.

Les métriques, spectres et filtres viendront enrichir `analysis/`. Les règles du conseiller auront leur propre module. Les futures vues Qt réutiliseront les opérations du noyau.

## 3. Import et décodage — premier risque à lever

**D01.** Définir un contrat commun avant de choisir le décodeur définitif. Un adaptateur fournit une liste de sessions, leurs en-têtes et un flux de blocs de trames horodatées, avec les avertissements de décodage. Il ne réalise aucune détection de geste.

1. Lire le fichier en flux, vérifier sa structure, calculer son empreinte SHA-256 et écrire une copie de travail temporaire. Réutiliser un import identique. Un fichier inaccessible ou une limite de ressources atteinte produit un message localisé.
2. Repérer les sessions par en-têtes valides et offsets. Distinguer les trames principales, lentes, les changements d’état et événements. Les données GPS sont ignorées pour les analyses V1. Ne jamais associer une trame GPS à une ligne de mesures PID.
3. **Référence initiale de développement** : encapsuler le CLI blackbox_decode utilisé dans le [banc existant](../vols_chirp.py), sans shell, version et arguments enregistrés. Son binaire local date de 2019. Il sert à reproduire les résultats, sans présumer de sa compatibilité générale. Ne pas dépendre en production d’un exécutable pris au hasard dans le PATH.
4. **Décodeur principal du jalon 0.1.** Orangebox produit seul le cache Arrow. Les [tests de qualification](../qualification.md#qualification-indépendante) confrontent les valeurs de neuf journaux aux empreintes obtenues avec le visualiseur Betaflight. Le contrôle C reste facultatif. Étendre cette validation à chaque nouvelle configuration de firmware et bloquer les mesures touchées en cas de divergence inexpliquée.
5. Cartographier les champs par nom dans chaque session, conserver provenance, facteur d’échelle et état de présence. N’appliquer les facteurs de haute résolution qu’aux grandeurs concernées. Conserver les états lents jusqu’au prochain changement valide, sans franchir une coupure ni extrapoler avant le premier état connu.
6. Écrire les blocs normalisés, vérifier les bornes et durées, finaliser atomiquement le cache puis publier les métadonnées. Une erreur sur une session conserve les autres. Ne jamais écrire dans le dossier du fichier source.

**Import par lot en 0.1-C.** `Library.import_batch` identifie les fichiers par leur rang dans le lot et leur contenu par SHA-256. Un rappel facultatif reçoit les changements de phase. La CLI l’expose avec `--progress`. En cas d’interruption pendant le traitement, le rapport conserve les résultats publiés, la session annulée et les éléments en attente. La reprise repart de la première trame de chaque session non publiée.

**Bibliothèque 0.8-A.** `storage/profiles.py` gère `profiles.sqlite` dans le répertoire de données. Le schéma 1 distingue les profils identifiés par UUID, les sessions identifiées par SHA-256 et décalage, et l’historique daté des associations et corrections. Chaque écriture contrôle la révision de la fiche concernée dans une transaction immédiate. Les métadonnées utilisent des clés avec unité, notamment `mass_g`, `size_in` et `kv_rpm_per_v`. Qt décode et réencode la photo en PNG de 512 pixels au maximum sur son grand côté, en copiant uniquement les pixels.

À l’initialisation, la migration lit les rapports de `index.sqlite` en lecture seule et reprend les paramètres par session dans l’ordre des écritures. L’import de bureau actualise les noms de source et les paramètres observés sans remplacer la copie matérielle ni la correction. Les annotations restent dans leur propre base. Les versions futures du schéma sont refusées.

`desktop/noise.py` relit la correction en ouvrant la carte de régime. Elle remplace la valeur de pôles dans une copie de `Conditions` qui partage les tableaux de télémétrie et les fenêtres déjà calculées. La copie du profil fournit une valeur de repli quand le journal est incomplet. Depuis le lot 0.8-D, les autres analyses du régime moteur suivent la même priorité.

**Comparaison 0.8-B.** Le schéma 2 de `profiles.sqlite` conserve la famille, les cadences nominale et mesurée et les modes observés en période armée. La migration relit ces seuls éléments de contexte pour les sessions connues de l’index. La copie du matériel, le nom du fichier, les paramètres, les corrections et les révisions existantes restent inchangés. Sans index, la famille peut être retrouvée grâce à la révision du firmware. Les autres informations manquantes restent inconnues jusqu’au prochain import.

Le profil `configuration-v1` de `analysis/configuration.py` réutilise le dictionnaire de décodage v4. Il vérifie l’origine et l’unité puis analyse à nouveau la valeur brute avant d’extraire ses composantes. Les deux côtés conservent leurs propres états. Une liste explicite limite les comparaisons entre générations de firmware. Les types de rates doivent être connus et identiques pour les triplets modernes concernés.

`desktop/configuration.py` présente les mêmes différences pour les fiches archivées et les sessions ouvertes. Les empreintes SHA-256 sont calculées à la demande sur les clés, unités, états et valeurs du sous-ensemble comparable de la paire, avec versions de méthode et de dictionnaire. Elles excluent le contexte et le matériel. L’absence de clé commune laisse les deux empreintes indéterminées. Leur égalité ne permet pas de confirmer une machine.

**Comparaison multivol 0.8-C.** `desktop.multiflight` conserve les sélections pour le lot ouvert. Un `QThread` exécute `analysis.multiflight` avec annulation coopérative. Chaque session distincte est identifiée par son empreinte et son décalage. Les intervalles semi-ouverts sont exprimés en microsecondes depuis la première trame. Le changement de référence réutilise les mesures. Une modification du périmètre les invalide.

Le profil `acro-multiflight-v1` lit les traces Arrow en deux passes. Sur les segments Acro libres hors CHIRP, il classe les fenêtres continues de Hann d’environ 250 ms par gaz moyen en tranches de dix points. Il moyenne les densités spectrales en puissance linéaire par classe, puis à poids égal entre classes communes. La grille de comparaison respecte la résolution la plus grossière et la plus basse fréquence de Nyquist. Le regroupement des cellules conserve la puissance intégrée.

Le suivi RMS et le P95 utilisent la durée réelle de l’union des fenêtres retenues, sans compter deux fois le recouvrement. Welch et Wiener utilisent les portions continues correspondantes. Le transfert complexe est interpolé uniquement entre fréquences adjacentes qualifiées. Les lacunes et les refus de reconstruction restent visibles. Les classes de gaz ne garantissent ni régime moteur identique ni geste équivalent.

Le format des résultats (`CACHE_VERSION`) et le schéma SQLite (`PRAGMA user_version`) évoluent indépendamment. La [procédure de migration et de reprise](../qualification.md#import-par-lot-et-reprise) conserve les données des versions antérieures et contrôle chaque entrée avant réutilisation.

**Condition de choix.** Vérifier les sept vols, les deux historiques et des fixtures ciblées avant de retenir un adaptateur. Pour des trames correspondantes, exiger l’égalité des champs entiers bruts et des changements de mode, puis un écart au plus égal au pas de quantification après conversion. Documenter les trames perdues ou rejetées. Toute divergence inexpliquée sur le temps, le signe, le facteur ×10 ou les gaz bloque la qualification de la famille de firmware. Vérifier les licences de redistribution avant l’empaquetage des décodeurs et autres dépendances.

## 4. Données et reproductibilité

### Objets persistants et résultats dérivés

| Objet | Clé et contenu | Persistance |
|---|---|---|
| Source | SHA-256 du contenu, libellé, taille, état de disponibilité | SQLite. Copie brute temporaire purgée après normalisation par défaut |
| Session | Source + offset, ordre, profil matériel déclaré, firmware, en-têtes utiles, capacités et cadence | SQLite |
| Bloc | Session, bornes temporelles, index de trames, schéma, masques de validité | Arrow IPC sur disque |
| Segment | Session, intervalle continu, mode, lacunes et motifs de rejet | SQLite et index des blocs |
| Analyse | Session, versions du décodeur et des règles, paramètres sérialisés canoniquement, état | SQLite |
| Événement | Analyse, famille, axe, sens, t₀, bornes, contexte, qualité | SQLite, index sur analyse/axe/famille/temps |
| Mesure | Événement, identifiant de métrique, valeur nullable, unité, durée, état, motif, trames sources | SQLite ou résultat calculé à la demande |
| Annotation | Empreinte source, offset, temps d’origine, famille, axe, note, décision, version associée | SQLite, séparée des caches de calcul |
| Paire de gestes | Deux identifiants d’événements, règles et écarts de critères, horizon commun | Calcul à la demande, exclusions conservées comme annotations |
| Profil de drone | Identifiant stable, nom, matériel, valeurs optionnelles, unités, photo et archivage | SQLite, photo locale décodée et réencodée sans métadonnées |
| Association | Session, profil facultatif, copie des valeurs matérielles retenues, provenance, éventuelle correction | Une association active par session. Les modifications du profil ne changent pas la copie historique |
| Configuration | En-tête source, valeurs normalisées, alias et version de dictionnaire, empreinte du sous-ensemble comparable | SQLite. Ne pas déduire une identité matérielle de la configuration |
| Modèle de pistes | Nom, liste ordonnée de canaux logiques, couleurs, unités, échelles et révision | SQLite, sans référence aux échantillons |
| Résultat scientifique | Sélection, algorithme, métriques, fréquences ou cellules, masques et index des fenêtres | Résumés SQLite, tableaux volumineux en Arrow |
| Diagnostic | Règle, périmètre, sévérité, confiance, raisons, preuves, témoins, hypothèses et statut utilisateur | Calcul reproductible, décision utilisateur conservée séparément |
| Évaluation Advisor | Sélection, révision des preuves, dictionnaire firmware, version des règles, objectif, statuts et graphe des blocages | Résultat dérivé versionné, calculable à nouveau |
| Variante de filtrage | Référence immuable, étages modifiés, cadence, entrée, hypothèses et bandes valides | Copie de travail locale isolée du profil réel |
| Fiche de vérification | Instantané du conseil A, configuration et preuves utiles, cible, indicateurs secondaires, éventuel B, différences et verdict par indicateur | SQLite. Révisions explicites, état en attente, comparée ou archivée |
| Comparaison multivol | Deux à quatre sélections, référence, axes, méthodes et conditions communes | État de consultation, résultats par session réutilisables |

Les intervalles sont semi-ouverts [début, fin[. Conserver le temps natif et un temps relatif en entiers de 64 bits, en µs. Les mesures continues utilisent des secondes et du float64 dans les calculs. Stocker les signaux en types compacts avec unité explicite et masque de validité. Pour PID, moteurs et eRPM, garder le champ brut si l’échelle physique est inconnue. Ne pas imposer quatre moteurs ni trois termes présents par axe.

Les coordonnées GPS et les identifiants matériels inutiles ne sont pas indexés. Si des champs de localisation sont décodés, ils sont isolés dans le cache de signaux et masqués par défaut. Les diagnostics, vignettes et journaux techniques les excluent. Un cache local contient néanmoins des données de vol personnelles. Utiliser le répertoire applicatif de l’utilisateur avec accès local restreint. « Vider le cache » conserve l’index minimal et les notes, puis demande de rouvrir l’original si les signaux ont été supprimés. « Oublier le vol » retire les données locales et, après confirmation, les annotations associées. Aucune suppression de l’original.

### Contrat de sélection partagé

Chaque espace utilise le même objet immuable `Selection` : session, bornes temporelles en µs, liste des segments admissibles, axes, modes, plages de gaz ou RPM, amplitude de consigne, exclusions et profil de calcul. Le curseur graphique et le zoom restent indépendants jusqu’à l’action « Analyser cette plage ». Les bornes sont limitées à la session. Un ensemble vide est un résultat explicite. La comparaison conserve une sélection distincte par vol.

Une réponse inclut son identifiant de sélection, sa révision, l’identifiant de calcul, les unités, la couverture et les avertissements. Le tableau de bord consomme les mêmes résumés que les vues détaillées. Aucun calcul de diagnostic supplémentaire dans les widgets. Les cartes pointent vers une sélection plus une preuve, par exemple un événement ou un ensemble de fenêtres spectrales. La navigation restaure le contexte sans inclure les données brutes dans les URL.

### Tableau de bord progressif · 0.9-A

`desktop.dashboard` affiche le profil associé, la session et les réglages issus des en-têtes sans attendre les mesures. Une temporisation de 250 ms évite de lancer le calcul sur chaque session traversée. Un seul `SummaryThread` travaille pour le tableau. Une annulation ou un changement de session incrémente sa génération. Chaque publication est vérifiée avant affichage, y compris si le pilote revient sur la première session. La fermeture attend la terminaison par signal Qt.

`advisor.inspect_session` expose une publication facultative des résultats intermédiaires de `snapshot`. La chronologie, les diagnostics avec leurs spectres et le suivi alimentent les vues de détail et les contrôles. Les firmwares hors périmètre Advisor peuvent fournir des mesures indépendantes. `analysis.dashboard` résume les arrêts complets et les puissances de trois bandes pour les trois axes. Les détails reçoivent les résultats en mémoire et rétablissent l’axe, le filtre d’événements ou la bande choisie. Le tableau travaille sur la session Acro libre entière. Le cadrage manuel de Courbes ne change pas cette portée.

Les exclusions de gestes et de paires, les corrections de pôles et le changement de session invalident le tableau. Une modification de bande réutilise les puissances disponibles. La réouverture de la synthèse tient compte des masquages locaux. Le premier contrôle visible à examiner suit l’ordre des règles, sans arbitrage des conflits avant le lot 0.9-E.

### Invalidation

**Gestes et matériel 0.8-D.** `MultiDialog` transmet les intervalles semi-ouverts de chaque vol, l’axe et la référence à `WitnessDialog`. L’instant natif de l’arrêt moins le début de la session sert au filtrage. Le classement F07 conserve son historique complet et ses exclusions. Seuls les autres vols fournissent des candidats depuis cette entrée. Un UUID commun confirme la machine. Deux UUID distincts bloquent la paire. Si A est sans profil et que plusieurs profils distincts sont sélectionnés, réduire la sélection pour lever l’ambiguïté.

`storage.profiles.rpm_view` superpose les conversions mécaniques à la session importée. La correction explicite précède le journal puis la copie du profil. La famille et l’unité de télémétrie doivent être connues. Les calculs gardent les paramètres bruts et les tableaux Arrow intacts. Le conseiller lit cette vue à chaque ouverture et associe la provenance aux révisions des cartes RPM et des passages avec témoins potentiels.

Après modification des pôles de la session active, `DiagnosticsPanel` actualise les pistes RPM et le contexte moteur des arrêts dans un travailleur. Si une analyse était en cours, la mise à jour intervient avant publication. Les preuves temporelles, les pics fixes par gaz, les fenêtres FFT et les paires gyro sont partagés. Les courbes dérivées du régime sont relues à la demande. Un spectre du signal `motorHz` devenu périmé est retiré. La comparaison multivol conserve ses calculs et recharge les identités et réglages à sa réouverture.


- Clé de décodage = empreinte + offset + version du décodeur + version du schéma et des conversions.
- Clé d’analyse = clé de décodage + sélection canonique + métadonnées effectives nécessaires + identifiant du moteur + profil de paramètres + versions des algorithmes. Un changement de détecteur ne redécode pas le log.
- Clé graphique = bloc + canaux + intervalle + résolution. Un zoom ne relance jamais une analyse de vol.
- Pour chaque modification, invalider seulement les résultats dépendants. Les annotations survivent aux recalculs. Si le rapprochement avec le nouvel événement est ambigu, proposer la réassociation manuelle.
- Un seul écrivain logique gère SQLite. Le processus de calcul écrit dans un espace temporaire propre à sa tâche. Les travaux interrompus restent invisibles à la consultation. Au redémarrage, signaler les tâches inachevées et nettoyer les temporaires sans toucher aux résultats publiés.

## 5. Moteur scientifique

### Catalogue de signaux et export

Le décodeur publie un descripteur par signal : nom logique, champ natif, composante, unité, cadence, source, conversion, validité et nature continue ou discrète. Conserver les champs inconnus accessibles en brut. Le catalogue des signaux calculés forme un graphe de dépendances sans cycle. Chaque fonction déclare ses entrées, sa granularité, son contexte avant et après le bloc, ses unités et ses conditions d’indisponibilité. Les modèles d’affichage utilisent des identifiants logiques. La V1 propose un catalogue fermé, sans exécution de formules saisies.

En 0.2-B, `analysis/explorer.py` évalue les canaux sur les colonnes natives projetées et concaténées avant réduction graphique. La dérivée utilise les interruptions de session pour séparer les blocs continus. `desktop/views.py` stocke dans QSettings une liste ordonnée de pistes par modèle au format JSON versionné (`views/v1`). La clé vide désigne la vue personnalisée et reprend l’ancienne sélection `channels`. Chaque piste associe identifiant logique, couleur, visibilité, regroupement et éventuelles bornes. `desktop/plot.py` applique ces bornes au rendu uniquement. L’export utilise les colonnes visibles autorisées à leur cadence native.

En 0.2-C, `analysis/navigation.py` encode une sélection versionnée en JSON. Le SHA-256 du fichier et l’offset de session déterminent la clé locale `positions/v1/<sha256>/<offset>` dans `explorer.ini`. La fenêtre enrichit sa propre copie de chaque session sans modifier le rapport d’import. Le nom du fichier est informatif. La restauration vérifie l’identité, le nombre de trames, l’unité et les couples indice/horodatage des extrémités et curseurs. Les bornes sont semi-ouvertes en microsecondes natives ou, si l’horloge revient en arrière ou se répète, en indices de trames. La référence ne déclenche aucune ouverture de fichier externe. Les identifiants de signaux permettent de reconstruire une vue temporaire si le modèle d’origine a changé.

Depuis 0.2-E, la projection remplit les tableaux NumPy définitifs bloc par bloc. La première valeur nulle peut imposer une promotion de type, auquel cas seule la partie déjà remplie est recopiée. Le lecteur vérifie le nombre de trames annoncé. Pour le rendu au-delà de deux trames par pixel, une recherche dichotomique retrouve les bornes temporelles des pixels dans la série ordonnée. Chaque plage continue conserve ses extrémités et les indices de ses minima et maxima par pixel, triés dans l’ordre des trames. La plume Qt passe à un pixel sans anticrénelage sur ces vues denses. La sélection, le survol et l’export conservent les données natives.

Les bandeaux émettent des intervalles de trames. `Explorer.show_frames` les convertit dans le repère du tracé. En sens inverse, le signal de changement du tracé pilote le cadrage des deux bandeaux. Les statistiques de disponibilité sont calculées à la demande sur les tableaux déjà chargés. Leur coût est linéaire en nombre de trames affichées avant réduction.

En 0.2-D, le dialogue CSV conserve la référence aux tableaux `Traces` et les bornes qui ont servi à l’aperçu. Le changement de vue remplace ces tableaux sans les modifier. Le travailleur d’export ne relit donc aucun widget. Le rapport JSON conserve de même le lot d’origine. Les deux exports utilisent `storage/exports.py` pour écrire un fichier temporaire dans le dossier cible, le fermer puis le publier par remplacement. Une erreur ou une annulation avant publication déclenche le nettoyage du temporaire. Les dialogues qui modifient une vue exigent au contraire que les courbes d’origine soient toujours actives.

Les modèles sont appliqués après synchronisation réussie de QSettings. En cas d’échec, les valeurs précédentes sont rétablies dans le cache partagé de Qt. Les positions non enregistrées sont conservées en mémoire par session et réessayées ensemble à la prochaine sauvegarde.

| Calcul | Convention de départ | Cas limite |
|---|---|---|
| Somme PID | Addition des termes disponibles sur le même axe et au même instant | Nommer les termes inclus, signaler si incomplet ou si les limites de mixage sont inconnues |
| Poids d’un terme | Valeur absolue divisée par la somme des valeurs absolues des termes requis | Somme nulle ou terme nécessaire absent → indisponible |
| Accélération angulaire | Dérivée locale du gyro sur horodatages natifs, lissage éventuel documenté | Masquer les bords non calculables et les coupures |
| Puissance | Tension en volts × intensité en ampères alignées | Aucun calcul hors de la période de validité commune |
| Énergie locale | Intégrale de la densité de puissance sur la bande choisie et fenêtre identifiée | Pas de zéro pour une bande non observable |
| Moteurs | Écart des commandes sur la même échelle, proximité des bornes documentées | Un écart ne donne pas une mesure de poussée |

Évaluer seulement les colonnes demandées. Générer le CSV en flux depuis ces mêmes fonctions, avant réduction pour affichage. Un en-tête versionné décrit les unités et le temps. Les états lents ne sont maintenus que sur leur domaine valide. Échapper les chaînes non fiables destinées aux tableurs sans altérer les valeurs numériques négatives. Éviter les noms de fichier issus directement du log. Une annulation arrête le producteur et invalide le résultat incomplet.

### Temps, événements et mesures

Estimer l’intervalle attendu avec les horodatages et les diviseurs d’en-tête. Repérer les doublons, ruptures, redémarrages et retours du compteur. Un écart supérieur à 1,5 fois la période locale est un premier seuil de lacune à calibrer. Conserver le diagnostic. Les intégrales et durées emploient les timestamps réels. Rééchantillonner seulement à l’intérieur d’un bloc continu pour les opérations qui exigent un pas uniforme. Appliquer un filtre anti-repliement avant toute réduction de cadence scientifique.

Les détecteurs lisent consignes et contexte, puis les métriques lisent les sorties. Cette séparation garantit qu’un changement du gyro ne modifie pas les gestes retenus. Aux frontières des blocs, conserver l’état du détecteur et le contexte nécessaire avant/après, puis dédupliquer par instant d’ancrage. Tester explicitement l’invariance à la taille des blocs.

En 0.6-A, `analysis.events` projette uniquement le temps, les consignes, les gaz et les gyros filtrés dans `Traces`. Les blocs Arrow sont lus dans des colonnes natives contiguës avant la segmentation, avec une mémoire proportionnelle au nombre de trames de la session. Seules les limites des intervalles Acro libre et les discontinuités des signaux concernés coupent la détection. Chaque `Event` conserve les trames absolues, le contexte, l’ancre et le numéro de passage. Le travailleur Qt de `desktop.events` isole le calcul, gère l’annulation et écarte les résultats d’une session remplacée. La chronologie reste en mémoire. La navigation restaure une `Selection` avec un curseur sur l’ancre. Voir la [recette](../qualification.md#événements-de-vol-en-acro-libre).

En 0.6-B, `analysis.events.analyze_session` enrichit les événements après détection dans le même travailleur. Les conversions `motorPercent` disponibles sont projetées avec les signaux de base. `analysis.stop_response.measure` reçoit une vue continue et une ancre locale. Chaque `StopResponse` sépare le motif de fin, les indicateurs, les intervalles de proximité moteur et les traces de contexte. Les extraits sont copiés pour libérer les colonnes de la session après calcul. Les `BandChange` des variations de gaz ne conservent que les puissances et les motifs de refus. La boîte de dialogue Qt recadre les mesures sans refaire l’analyse. Voir la [recette du profil](../qualification.md#réponse-après-arrêt-et-variation-de-gaz).

En 0.6-C, `analysis.diagnostics.analyze_session` réutilise la chronologie, les réponses, les spectres, les transferts gyro et les cartes de régime. Le rapport associe chaque carte à des preuves ancrées sur les indices natifs et fournit une couverture indépendante des alertes par famille et axe. Les fenêtres spectrales restent partagées par axe pour ouvrir les dialogues existants. Le travailleur Qt est interruptible et le panneau rejette les résultats d’une autre session.

Le panneau `desktop.diagnostics` conserve dans `diagnostics.ini` du cache une note et un indicateur de masquage par empreinte de fichier, décalage de session, empreinte des paramètres, version de méthode, famille, axe, règle et régime. Toute modification des seuils impose de changer la version de méthode. Le masquage ne change aucun dénominateur. Les corrections d’événements restent séparées de ces notes.

En 0.6-D, `storage.annotations` conserve les décisions locales dans une base SQLite distincte de l’index de décodage. La clé réunit SHA-256, offset, version du détecteur, famille, axe, sens, temps natif et trame. Une transaction immédiate contrôle la révision attendue et ajoute une ligne datée en UTC. Restaurer une révision crée une nouvelle ligne. Une association manuelle conserve la clé d’origine. Un ancien résultat ne modifie jamais automatiquement un nouveau geste.

L’interface conserve toutes les mesures originales. Le calcul des diagnostics temporels reçoit un prédicat d’éligibilité. Les exclusions et les erreurs de classification retirent le geste du numérateur et du dénominateur. Une correction textuelle ne crée aucune mesure sous une autre étiquette. Les fenêtres de gaz rejetées restent hors du fond calme. Les spectres sur la session entière restent indépendants des décisions. Une modification d’éligibilité invalide le rapport ouvert, interrompt le calcul précédent et relance l’analyse. Les notes seules ne l’invalident pas.

Le protocole indépendant passe par `scripts/review_events.py` et `analysis.review`. Les sections, l’identité du fichier et la session sont vérifiées contre l’import. Les fiches vierges ne contiennent aucune sortie du détecteur. Lors du calcul des scores, le détecteur s’exécute sans filtrage par les décisions locales.

### Témoins

En 0.7-A, `analysis.witnesses.load` projette le temps et les quatre consignes. Le détecteur d’événements reçoit les axes sans gyro. Les gaz antérieurs et les dernières révisions d’annotations enrichissent les arrêts dans un second temps. Les descripteurs ne conservent aucune série de réponse. La fonction pure `compare` calcule les écarts et tous les motifs de refus. `search` déduplique les sessions par empreinte et offset. La [recette](../qualification.md#recherche-de-gestes-témoins) décrit les seuils.

Le dialogue Qt charge les descripteurs des sessions demandées dans un travailleur interruptible. Leur durée de vie se limite à l’ouverture du dialogue. Changer les seuils ne relit pas les fichiers. Le retour vers Courbes vérifie la session active avant de restaurer la sélection native. Le banc de qualification calcule séparément un maximum de paires disjointes pour comparer les effectifs historiques.

**Classement 0.7-B**

Le travailleur de recherche projette également les canaux de contexte qualifiés. `analysis.witness_inputs` conserve par arrêt quatre séries de 151 points à temps fixes et deux moyennes optionnelles antérieures à la grille. La tension par cellule nécessite une tension en volts et un nombre de cellules connu. L’import actuel ne fournit pas ce dernier. Les mesures brutes restent hors calcul. Les tableaux natifs sont libérés après extraction.

`analysis.witness_ranking.rank` applique les filtres symétriques, écarte les profils incomplets et détermine les critères communs à toute la liste avant le tri. Le résultat sépare les correspondances classées et les refus. La propriété `visible` limite la restitution à cinq candidats. Chaque composante conserve l’écart physique, son unité, sa normalisation et sa participation à la distance. Le dialogue Qt affiche les contributions et superpose les entrées de −150 à 0 ms, sans lire les réponses. Le mode strict recalcule la liste et les critères communs en mémoire. Voir la [méthode de calcul](../qualification.md#classement-des-témoins-en-07-b).

**Comparaison 0.7-C.** Après sélection, `desktop/paired_stops.py` charge les deux réponses dans un thread interruptible. `analysis/paired_stops.py` vérifie la session, l’ancre, la continuité Acro et les unités. Le profil `acro-stop-pair-v1` conserve les temps natifs relatifs à chaque t₀ et les causes de fin individuelles. Il rappelle `stop_response.measure` sur les deux traces jusqu’à la première limite commune, au plus 250 ms. La nouvelle commande est exclue du calcul. Le zoom et la superposition modifient uniquement la vue.

Les écarts B − A dépendent de la compatibilité des mesures. L’inversion échange les côtés sans relire le journal. La table SQLite `excluded_pairs` conserve les deux identités stables dans un ordre canonique. Le classement applique ces exclusions avant de choisir les critères facultatifs et les cinq témoins à afficher.

**Diagnostics 0.7-D.** Le traitement en arrière-plan de `desktop/diagnostics.py` prépare les entrées de la session si un constat cite un arrêt. La sélection d’une preuve retrouve cet arrêt par son identité complète et appelle `witness_ranking.rank` en mode normal avec les exclusions courantes. Le dialogue commun aux événements et diagnostics signale chaque exclusion ou réintégration. Le panneau recalcule alors la liste locale sans toucher aux mesures, à la confiance ou à la sélection. La confirmation intersessions reste propre au dialogue.

Le banc `scripts/review_witnesses.py` sépare la présentation des entrées du dépouillement. L’empreinte de la fiche lie les identités ordonnées et les quatre séries présentées. Le lecteur ne reçoit ni les rangs, ni les distances, ni les réponses. Les décisions de cette étude restent séparées des exclusions SQLite.

**Preuves 0.7-E.** `advisor/controls.py` associe les arrêts complets aux contrôles `pid.stop` et `motors.low`. Les mesures de la carte et du passage proviennent de la même fonction `stop_proofs`. Le moteur classe les entrées locales une fois par arrêt et réutilise le classement pour les deux règles. Il conserve les rangs après vérification des réponses. Les liens orientés référencent des passages du même axe et de la même règle dans la session. Cette représentation évite de sérialiser récursivement les témoins.

`advisor.inspect_session` produit le rapport et les arrêts natifs pour la vue Qt. La CLI exporte uniquement le rapport. La révision SHA-256 de la carte dépend de la session, des profils, des paramètres évalués, du résultat et des preuves avec leurs liens. Une exclusion de paire retire le rapport affiché avant de relancer le calcul dans un thread interruptible. Chaque ouverture relit les annotations. Le masquage dans QSettings est indexé par session, profil et révision. Une carte modifiée redevient visible. Le JSON exporté est un instantané.

En V1.0, un événement source produit une liste ordonnée de voisins. La V1.1 pourra appliquer une affectation bipartite de coût minimal, avec possibilité de rester sans paire, sur le même ensemble de candidats. Ne jamais réutiliser les sorties à expliquer pour sélectionner le groupe contrôle.

### Spectres et réponse

- Calculer les spectres par blocs, fenêtre de Hann d’environ 0,5 s arrondie à la puissance de deux supérieure et recouvrement de 50 % pour le profil initial. Publier N, cadence et résolution réelle. Normaliser la densité unilatérale par la cadence et l’énergie de fenêtre. Contrôler la puissance intégrée sur signaux synthétiques.
- Accumuler Sxx, Syy et Sxy = somme de conj(X)Y sur les mêmes fenêtres. Le suivi H = Sxy/Sxx et la cohérence |Sxy|²/(Sxx Syy) sont masqués si l’énergie d’entrée ou le nombre de fenêtres ne suffisent pas. Une seule fenêtre ne justifie jamais une cohérence qualifiée.
- Profil exploratoire vol libre repris du [banc](../vols_chirp.py) : cohérence globale ≥ 0,8 et, dans trois des quatre blocs temporels, cohérence ≥ 0,7 et écart complexe relatif ≤ 15 %. Conserver les motifs par fréquence. Ces seuils ne s’appliquent pas tels quels à un balayage unique. Un bloc avec un dénominateur trop petit n’est pas un vote favorable.
- Isoler la déconvolution de Wiener historique derrière une interface testable. Valider régularisation, réponse impulsionnelle, plateau et dispersion sur plusieurs manœuvres. Garder la reconstruction expérimentale hors des conclusions si la référence continue ou les hautes fréquences sont insuffisantes.
- La comparaison CHIRP sert de test de cohérence, sans transformer automatiquement le suivi mesuré en boucle ouverte. La compensation du feedforward étudiée reste dans les outils de recherche.

Le lot 0.3-D ajoute un extrait natif `PeakTrace` à chaque axe mesurable. Le travailleur copie les deux signaux sur la seule portion continue autour du pic afin de libérer les colonnes du vol après le calcul. Le panneau conserve au plus une référence A et une analyse courante. Une modification de filtre invalide la seconde, une nouvelle session invalide les deux. Les fenêtres modales vérifient que l’analyse courante est toujours la même avant de naviguer.

`desktop/series.py` partage le rendu des axes et enveloppes entre la vue individuelle et la superposition. Chaque série conserve sa propre abscisse et son masque. `analysis/response.common_transfer` extrait une matrice complexe de forme (sources, fréquences communes) sans interpolation ni conversion en module ou en phase. Les calculs de Bode pourront réutiliser ces coefficients. Pour détecter un franchissement il faudra aussi contrôler la continuité sur la grille d’origine avant toute interpolation.

Le lot 0.3-B implémente le profil expérimental `welch-wiener-v1` dans `analysis/response.py`. Le travailleur du suivi transmet les masques de paires du lot 0.3-A à `welch`. La fonction traite au maximum 64 fenêtres par lot FFT et conserve quatre accumulateurs chronologiques, les indices de départ natifs, les motifs de refus et les coefficients complexes qualifiés. Elle ne modifie ni les signaux ni les métriques temporelles. Un changement de session invalide les deux familles de résultats ensemble.

`wiener` calcule le cumul causal de la transformée inverse du rapport régularisé Sxy / (Sxx + λ). La régularisation constante, relative au maximum du spectre d’entrée, remplace le masque de coupure du prototype historique. `reconstruct` vérifie la bande continue, le plateau, la sensibilité à λ et l’accord entre blocs avant publication. Le calcul utilise les spectres complets, sans remplir de zéros les trous de la courbe qualifiée. Les profils et seuils figurent dans la [recette 0.3-B](../qualification.md#welch-et-wiener). Les blocs temporels peuvent partager une demi-fenêtre à leurs frontières et ne comptent pas comme des manœuvres indépendantes.

### Suivi PID et qualification des résultats

En 0.3-A, `analysis/tracking.py` reçoit la référence versionnée de l’explorateur et des filtres immuables. La méthode `free-tracking-v1` relit les colonnes natives qualifiées, contrôle les ancrages de la référence et intersecte les trames de la sélection avec les plages Acro libres. Chaque paire retenue attribue la moitié de sa durée à chacune de ses extrémités. Les poids sont conservés au double de leur valeur en microsecondes entières pour éviter d’arrondir les demi-intervalles. La moyenne signée et la moyenne des carrés utilisent ces poids. Les quantiles de la valeur absolue suivent la fonction de répartition empirique pondérée, sans interpolation.

Le travailleur Qt de `desktop/tracking.py` conserve le contexte initial pendant le calcul. Un changement de session demande l’interruption et invalide les résultats en attente. Un changement de zoom ne relance aucun calcul. Le tableau conserve l’intervalle analysé et sa référence pour permettre un aller-retour vers le pic. Les statistiques sont en mémoire et ne modifient pas le rapport d’import.

Calculer les statistiques temporelles sur durées valides uniquement. Pondérer les agrégats par durée si le pas varie. Conserver les effectifs par manœuvre pour ne pas assimiler des échantillons adjacents à des répétitions indépendantes. Les résultats d’un changement de signe, d’un arrêt réel et d’une réponse reconstruite portent des identifiants de méthode distincts.

Le lot 0.3-C calcule `Contributions` par axe dans le travailleur du suivi avec les mêmes paires filtrées. Le résultat conserve la référence de session et la sélection dans `Tracking`. Chaque `Span` porte ses bornes absolues de trames [début, fin exclue[, son instant initial et sa durée. Les événements sont locaux à cette analyse. Les sélections de la 0.6 pourront réutiliser ces intervalles. La [qualification](../qualification.md#contributions-et-couplage) détaille les seuils de la méthode `acro-contributions-v1`.

- **F et I** : suivre l’attaque de F avec la variation de consigne et l’évolution de I avec l’erreur persistante. Présenter valeurs et plages, sans inférer un changement de gain. Conserver les axes dont D ou F est explicitement nul.
- **D** : mesurer son opposition à l’accélération du gyro après normalisation des signes. Afficher l’énergie de D dans une bande connue et les arrêts associés. Le décalage temporel de filtrage et les limites de commande restent des facteurs de confusion.
- **Couplage** : sélectionner les périodes de commande dominante à partir des entrées uniquement. Rapporter par axe secondaire le rapport RMS de la réponse transverse à celle de l’axe principal, au-dessus du seuil minimal d’excitation validé, et l’activité de consigne secondaire. Si le dénominateur est trop faible, masquer le rapport. Ne pas confondre association et couplage mécanique prouvé.
- **Réponse indicielle et Bode** : documenter détection du plateau, durée d’observation et seuil de franchissement. Interpoler entre points adjacents qualifiés uniquement. Une bande trouée ne justifie pas une fréquence de coupure.

### Filtres et spectres en fonction du régime

Le lot 0.4-A implémente `hann-noise-v1` dans `analysis/noise.py`. Un travailleur Qt charge les seules colonnes nécessaires via `Traces` et résout la sélection native figée. Le noyau traite au plus 64 fenêtres par lot FFT. Les lignes de la matrice de densité sont indexées par le début natif, le temps central et le segment continu. Les axes fréquentiels et l’amplitude moyenne sont conservés sans retenir les échantillons de chaque fenêtre. Le changement de session annule le travail et invalide l’affichage.

Le raster du spectrogramme conserve le maximum par pixel à faible résolution. Le clic recherche la fenêtre et la raie de ce maximum dans la matrice linéaire. Les moyennes spectrales et intégrales de bande utilisent toutes les valeurs originales. Le canal calculé `bandPower(bas,haut):signal` encode ses bornes entières en Hz. L’explorateur le recalcule sur la grille de la session lors du chargement des courbes et le rend accessible au CSV. La grille est ancrée à chaque début de segment pour reproduire une fenêtre à l’identique après navigation.

Le lot 0.4-B ajoute `analysis/regimes.py`. Le travailleur de bruit projette les champs eRPM présents et les gaz qualifiés en même temps que le signal étudié. `Conditions` aligne les moyennes de chaque champ sur les débuts de `Noise`, par lots de 128 fenêtres. Une fenêtre invalide pour un moteur conserve ses mesures pour les autres sources. Les facteurs électriques par famille et le calcul des paires de pôles sont partagés avec les conversions de l’explorateur.

`regime_map` calcule les moyennes en puissance linéaire et conserve les indices des fenêtres de chaque classe. Une ligne contient toutes les fréquences de la même population. L’index inverse est donc partagé par toutes les cellules d’une classe. `persistent_peaks` retourne les couples classe/raie retenus. La vue Qt se sert des mêmes indices pour surligner les candidats et ouvrir les trames natives. Les changements de moteur ou de pôles ne relancent ni import ni FFT. Le nombre de pôles temporaire reste limité au panneau. En 0.8-A, une correction persistante est disponible depuis Drones pour la carte RPM de Filtres et bruit.

Produire une table de fenêtres avec identifiant, segment, bornes, gaz, régime par moteur, puissance et motifs de rejet. Les vues FFT, densité et spectrogramme partagent les mêmes axes fréquentiels quand les paramètres le permettent. Normaliser l’amplitude FFT par le gain cohérent de la fenêtre, indépendamment de la normalisation en puissance. Moyenner les puissances en unités linéaires avant conversion en dB. Stocker le nombre de fenêtres par cellule et un index inversé vers les fenêtres sources.

Convertir la télémétrie électrique selon le facteur d’enregistrement du firmware avant toute conversion mécanique. Pour une valeur en tours électriques par minute, fréquence mécanique en Hz = eRPM / (60 × nombre de paires de pôles). La raie de rang n vaut n fois cette fréquence. Vérifier la vraisemblance, la couverture et Nyquist par moteur. Une modification du nombre de pôles invalide cartes RPM, harmoniques et diagnostics liés, sans redécoder les trames ni recalculer la réponse temporelle.

Décrire la chaîne gyro et D par un graphe d’étages issu d’une table versionnée par famille de firmware et options. Chaque étage porte son statut, les paramètres d’en-tête et, si connu, un modèle de réponse. Pour les filtres dynamiques, montrer une enveloppe conditionnée au régime ou aux gaz. Ne pas attribuer une fonction de transfert fixe à un filtre adaptatif. En l’absence de description vérifiée, retourner la liste des réglages connue et un statut d’ordre inconnu.

En 0.4-D, `analysis.chain.chain` sélectionne la topologie par famille, version et identifiant de révision. `Layout` porte les deux chemins ordonnés. `Stage` sépare l’activation déclarée, les clés du dictionnaire et la possibilité de calculer une réponse. `Stage.transfer` évalue le transfert complexe nominal des seuls PT statiques compatibles. La cadence est déduite des en-têtes de boucle, indépendamment de la décimation Blackbox. La vue Qt lit ces données sans charger Arrow. Les plages adaptatives sont celles configurées, sans reconstruction de leur trajectoire instantanée. Voir la [qualification](../qualification.md#branches-gyro-et-d).

Pour la chaîne mesurable, estimer H entre gyro avant et après filtrage. Convention d’atténuation positive en réduction, −20 log₁₀ du module de H. Retard de groupe apparent = −dφ/dω, phase déroulée en radians sur bande contiguë cohérente, régression locale documentée et horodatages alignés. Indiquer les bornes de régression. Le rapport de puissances reste une comparaison énergétique distincte si H ne peut être estimé.

Le lot 0.4-C implémente `gyro-pair-h1-v1` dans `analysis/filtering.py`. Pendant l’analyse d’un canal gyro qualifié, `NoiseThread` projette également son homologue de même axe. La grille de `Noise` reste intacte pour les cartes de régime. `FilterResponse.rows` identifie les lignes où les deux signaux ont toutes leurs valeurs. Le calcul accumule trois spectres par lots de 64 fenêtres, sans conserver de seconde matrice temps-fréquence. La fonction `estimate_transfer` est commune au suivi PID et à la comparaison gyro. Les critères de qualification et l’usage des résultats sont spécifiques à chaque analyse.

Le dialogue de comparaison partage un curseur et une plage fréquentielle entre ses trois vues. Les fenêtres sont adressées par leur indice dans la grille d’origine. Les marqueurs proviennent des paramètres gyro résolus du journal. Leur présence ne décrit ni l’ordre réel des étages ni la fréquence instantanée d’un filtre dynamique. La [qualification](../qualification.md#gyro-avant-et-après-filtrage) détaille les seuils et le protocole de contrôle.

### CHIRP et comparaison fréquentielle

En 0.5-C, `analysis.chirp` relit uniquement les colonnes utiles de la session sur un fil de travail Qt annulable. Le dictionnaire v4 décode les bornes en dixièmes de hertz et la durée en secondes. Le profil `bf-chirp-h1-v1` limite le calcul aux révisions vérifiées. Chaque `Sweep` conserve sa plage native, son motif éventuel et les contributions spectrales par fenêtre. Le dialogue recalcule la référence en mémoire à chaque exclusion. La sélection Acro et les données du conseiller restent inchangées.

`analysis.bode` applique les mêmes règles de plateau, phase et coupure aux transferts déjà masqués de chaque voie. La pente partage le calcul de `filtering.group_delay`. Les critères et leurs limites sont détaillés dans la [recette](../qualification.md#référence-chirp-et-bode).

Détecter l’activité par des règles de firmware versionnées combinant états de vol et indices de balayage. Ne pas fixer un index de debug universel. Documenter l’axe explicite ou inféré et rejeter les ambiguïtés. Conserver chaque répétition séparément. Estimer H par répétition, puis comparer les valeurs complexes avant agrégation. Pour le corpus actuel, conserver à titre expérimental la règle du [banc CHIRP](../vols_chirp.py) sur deux répétitions, cohérence ≥ 0,8 et désaccord relatif ≤ 15 %. Une répétition unique ne mesure pas la répétabilité.

En 0.5-E, `analysis.confrontation.prepare` vérifie la référence de session et prépare les sélections libre et modérée dans le thread CHIRP. `window_spectrum` réutilise les fenêtres qualifiées et recalcule les votes. `compare` sépare le masque commun du droit de calculer un écart. `AxisResult.frequency_facts` expose les observations Welch du suivi au conseiller indépendamment de la comparaison. La [recette](../qualification.md#confrontation-chirp-et-acro-libre) détaille les contrôles sur F et les limites.

Comparer à la sélection libre via une grille commune limitée à la résolution la plus faible. Interpoler réel et imaginaire entre voisins valides uniquement. Sur les points communs, calculer la médiane de la valeur absolue de H_libre/H_CHIRP − 1 en excluant les références quasi nulles. Renvoyer les fréquences et exclusions, y compris si le résultat est vide. Afficher les différences de feedforward, de mode, de tension et de régime quand ces informations existent. Garder les références expérimentales distinctes du profil de production.

### Diagnostics, comparaisons et synthèse

Chaque règle de diagnostic reçoit des mesures typées, un contexte et un groupe de témoins éventuellement vide. Elle retourne un identifiant stable, une version, une famille, les plages sources, des observations, les hypothèses, les limites, la sévérité et la confiance. Relier les occurrences sur des fenêtres voisines par famille et axe. Conserver la liste d’origine. Les marqueurs de saturation et d’oscillation peuvent appartenir au même épisode. Une exclusion manuelle invalide les taux et les cartes correspondants. Ne jamais fabriquer une cause lorsque deux explications restent possibles.

Le comparateur de configurations utilise des clés canoniques qualifiées par version, type et unité. Différencier absent, nul, désactivé et incompatible. Une empreinte identique n’est probante que sur les champs comparés. Pour chaque session, calculer les résultats indépendamment et sur l’intersection des conditions retenues. Les comparaisons scalaires exigent une convention, une unité et un horizon compatibles. Renvoyer les écarts B − A par rapport à une référence modifiable et les refus motivés. Les grandeurs logarithmiques restent en dB. Les temps des vols ne sont pas mis bout à bout.

La synthèse assemble les résultats disponibles par sélection. Prioriser la lecture des métadonnées puis les traces et les indicateurs rapides. Les spectres et diagnostics sont asynchrones. Le changement de session annule les requêtes devenues inutiles sans interrompre une tâche partagée. Ignorer toute réponse de révision obsolète, même si elle arrive après la réponse courante.

### Tuning Advisor · F18 à F21

**Limite de responsabilité.** Le diagnostic décrit les phénomènes. Le module Python `advisor` décide quelles vérifications ou orientations afficher en utilisant des faits typés. Il ne communique ni avec la carte ni avec un service distant. Les textes sont construits à partir de libellés localisés, des unités et des raisons retournées par les règles. La CLI de test et l’interface partagent ce moteur.

#### Entrées du suivi PID en 0.3-E

Le travailleur de suivi appelle `analysis/evidence.py` sur les mêmes paires filtrées que les contributions. Les commandes RC et le RSSI sont projetés lorsqu’ils existent. La méthode `acro-evidence-v1` produit cinq objets `Evidence` par axe mesurable. Un axe sans suivi conserve ses blocages et une collection vide. La provenance complète associe la référence native et les filtres de `Tracking`, l’axe, la cible, la méthode et la clé de mesure. Le triplet affiché dans la vue est local à cette sélection.

Une fiche contient une mesure principale, sa contrepartie, le contexte, les paramètres résolus par composante et les codes de limites. Chaque `Measurement` porte une unité, le nombre de cas retenus et candidats, la nature des cas, les champs et les intervalles absolus de trames [début, fin exclue[. Les paires adjacentes sont regroupées en plages continues. Les fenêtres D conservent leurs bornes après contrôle de l’horloge. Les deux quantiles radio partagent le même tableau d’intervalles. Les valeurs sont calculées hors du fil Qt et le sélecteur accède à une plage à la fois.

La propriété `paired` signifie uniquement que les deux valeurs sont calculables. Les cas peuvent être différents et une mesure peut valoir zéro. Aucun statut de diagnostic, de confiance ou d’action n’en découle. Les fiches restent en mémoire avec l’analyse et ne modifient pas le rapport JSON d’import.

#### Validation du moteur en 0.6-E

L’entrée `advisor.analyze_session` construit l’instantané Acro libre par session. Elle lit la dernière révision des exclusions SQLite et partage la chronologie avec les diagnostics. Les tests spectraux sont communs aux deux parcours. `advisor.observations` relie les cas observés aux sélections natives, aux contributions et aux mesures radio. La preuve d’avance utilise le même front pour le pic F et l’erreur moyenne afin de ne pas associer deux médianes de populations différentes.

`advisor.rules` déclare les règles versionnées et évalue chaque axe sans accès au stockage. Les paramètres proviennent du dictionnaire de la session. Les unités, états, sources et composantes sont contrôlés. Le contrat fermé de la carte sépare confiance d’observation et confiance d’action. Les seuls résultats publiables sont une inspection ou une abstention avec direction nulle. Chaque référence est locale à un rapport de session. Le fichier, l’offset, les trames, les temps et les champs sont encodés par `Selection`. Les règles, preuves et cartes sont sérialisées séparément dans le rapport à la demande. Le cache de décodage ne contient aucun conseil.

La [recette T21 et T22](../qualification.md#moteur-de-conseil-en-ligne-de-commande) décrit le périmètre effectif. La 0.9-E ajoute le plan de contrôle décrit ci-dessous.

#### Plan intégré en 0.9-E

`advisor.inspect_session` accepte un intervalle facultatif de trames [début, fin[. L’intersection avec chaque plage Acro libre conserve les indices natifs. Les témoins et les preuves utilisent cette même sélection. Les révisions des cartes de sélection incorporent ses bornes. Les fiches avant/après restent limitées à la session entière.

`advisor.plan` construit `acro-inspections-v1` avant tout masquage. Les 22 observations et leurs identifiants restent accessibles sous `cards`. Le nouveau champ `plan` contient les décisions par règle et axe, l’ordre, les paramètres regroupés et le premier contrôle. `context` relie les pistes mécaniques à leurs fenêtres et la puissance D 100–400 Hz à sa première fenêtre disponible. Le profil de mesures et le profil d’ordonnancement sont distincts.

Les dépendances statiques sont vérifiées par tri topologique. Un contact moteur à gaz bas ne bloque un contrôle de rebond que si les critères sont présents sur une même trame d’arrêt. Un pic mécanique peut limiter l’interprétation du rebond sans prouver une causalité. Les conflits sur un réglage sont résolus par composantes connexes des couples axe et paramètre pour un même régime. Les contrôles équivalents partagent les preuves. Un conflit rend toute la composante indisponible. Les curseurs ne sont développés que si leur portée est explicitement résolue. Les journaux du corpus ne permettent pas de reconstituer la position des curseurs Betaflight.

Le bureau traduit `recommended`, `confirm`, `blocked`, `optional` et `insufficient`. `clear` désigne une observation sans écart et `pending` un calcul inachevé. Les cartes recommandées n’autorisent qu’une inspection. L’activation d’une orientation reste soumise au contrat cible et à une qualification indépendante.

#### Contrat et exécution des règles

Chaque règle déclare son identifiant et sa révision, famille, versions de firmware qualifiées, paramètres canoniques, unités et prérequis, minimum de couverture documenté, contre-indications, portée par axe et régime, métrique attendue, indicateurs secondaires et jeux de tests. Une règle de contrôle peut être livrée avant la qualification d’une direction. Les règles sont des fonctions pures revues avec le code et regroupées en un jeu versionné. Les réglages du log ne sont jamais interprétés comme des expressions exécutables.

1. Construire un instantané de la sélection, du profil associé et des observations F08 à F14. Inclure les intervalles sources, les exclusions, la provenance, l’objectif facultatif et la disponibilité de chaque analyse. Une tâche non terminée garde l’état « calcul en cours ».
2. Résoudre chaque paramètre avec le dictionnaire du firmware. Distinguer non pris en charge, absent du log, désactivé et valeur nulle. Développer les curseurs en ensembles de paramètres et axes affectés pour contrôler les recouvrements. Un alias ambigu interdit une direction.
3. Évaluer les règles compatibles. Chaque résultat contient une action, des identifiants de preuves, d’éventuels témoins, une justification, des limites, une hypothèse alternative, le bénéfice attendu, la contrepartie et le contrôle à effectuer. Une règle sans observations qualifiées retourne un manque explicite. Le statut d’un diagnostic et la confiance dans une action sont indépendants.
4. Regrouper les actions identiques sur périmètres compatibles et dédupliquer leurs preuves. Détecter les directions opposées ou les paramètres touchés deux fois par un curseur et un gain. Bloquer les orientations incompatibles. Un danger mécanique ou une autorité insuffisante ne bloque que les actions dépendantes. Une modification multiaxe est bloquée si un axe concerné ne satisfait pas ses prérequis.
5. Ordonner le graphe par dépendances, puis priorité de famille F19, sévérité observée, confiance et identifiant stable. Rejeter les cycles de règles en test. Si un cycle apparaît avec les données, bloquer son groupe et exposer le motif sans direction. Masquer une carte est une préférence d’affichage, distincte de l’exclusion d’une preuve et du traitement d’un blocage.
6. Valider le résultat avant publication. Une direction exige une règle qualifiée, le statut recommandé ou optionnel, une portée connue, des preuves vérifiables et zéro blocage. Sans couverture, ne jamais conclure « conserver ». Les cas non couverts sont listés même quand les autres familles sont satisfaisantes.

#### Lot 1.0-A · contrat intégré

`advisor.gains` rattache les mesures de suivi F18 et la marge minimale des arrêts complets à chaque axe. Les effectifs et une plage représentative sont disponibles dans `context[axis].gains.readings`. Le plan `acro-inspections-v2` conserve les contrôles de la RC1 et ajoute `gains.rows` au format `acro-gains-v1`. Chaque gain porte une valeur actuelle, la cible, les prérequis, les limites, la révision de calibration éventuelle et une proposition nullable. Le tableau Qt consomme directement ce résultat.

La clé de configuration inclut le profil de calcul, le dictionnaire, le firmware, la carte, le nom du drone et les paramètres décodés. Les essais revus fournissent des écarts B moins A par cran. Le moteur contrôle le domaine, la couverture, les identifiants distincts des sources, l’unicité du gain déclaré modifié et les tolérances. Les mesures à réduire sont l’erreur RMS pour P, l’écart résiduel de I, le rebond pour D et D Max, et l’erreur en attaque pour F. Une baisse de marge moteur constitue une dégradation. Un cran exige à la fois calibration et validation. Les trous dans la plage interdisent toute interpolation.

Le registre est interne et vide à ce stade. Le rapprochement des vols, la comparabilité des gestes, les limites firmware et l’activation de D Max restent à documenter lors de la revue de chaque calibration. Le script d’audit ne qualifie pas les paires automatiquement.

#### Lot 1.0-B · plages de simulation et pistes persistantes

Le plan `acro-inspections-v3` expose `filters` au format `acro-filters-v1`. Le module `advisor.filters` réutilise la chaîne F12, les coefficients de F20 et les pistes déjà détectées par les diagnostics. Le modèle garde le type et la cadence de chaque étage, même si le journal est décimé. Il sépare le champ `simulation` de `proposal`, qui reste nul. La CLI exporte la simulation initiale. Qt recalcule les contraintes modifiées localement sans nouvelle FFT ni mutation de la session.

Pour une cascade de n pôles PT de fréquence de coupure c, de correction K et de cadence Fs, poser k = 2πKc/Fs. Le retard de groupe à fréquence nulle vaut 1000n/(2πKc) ms. L’atténuation à la fréquence f est 10n log₁₀(1 + 4 sin²(πf/Fs)(1+k)/k²) dB. À type constant, le retard et l’atténuation décroissent avec c. La perte d’atténuation lors d’une hausse de coupure est maximale à Nyquist. Deux recherches dichotomiques bornent les entiers positifs strictement sous Nyquist. Une troisième recherche impose si demandé une atténuation supplémentaire au pic sélectionné ou une réduction du retard à fréquence nulle. L’intersection vide désactive l’essai. La plage décrit le modèle mathématique, sans certifier les limites du configurateur ni la stabilité de la boucle.

Pour chaque axe, confronter le bin représentatif des pistes H1 à H3 au nombre de rangs, au poids, au minimum, à la transition et au plafond RPM de 0,48 × cadence PID des deux révisions étudiées. Les pics fixes par classes de gaz sont comparés aux bornes du Dynamic Notch. Garder source, support, largeur, relief et référence de trames. La fréquence représentative n’est pas une estimation du centre instantané du notch.

F20 reprend la coupure sélectionnée, l’axe de la piste et une bande de ±20 Hz autour du pic lorsque possible. Le rejeu utilise le plus long intervalle Acro de la sélection, sous réserve de disponibilité de l’entrée réelle, de la cadence, de l’amorce et de fenêtres continues. Aucun signal intermédiaire n’est reconstruit par interpolation.

#### Lot 1.0-C · gaz, terme I et radio

Le dictionnaire Blackbox v5 ajoute dix-huit champs. Les estimations de cadence du récepteur et les coupures actives du lissage RC sont des observations de session. Elles restent visibles dans les différences et sont exclues des empreintes de réglages et des modifications imputables au pilote. Les coupures configurées et les facteurs automatiques restent des paramètres. Les deux valeurs de coupure active du champ `rc_smoothing_active_cutoffs_ff_sp_thr` correspondent à la consigne et aux gaz, conformément à [l’écriture de l’en-tête Blackbox](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/blackbox/blackbox.c).

Le plan `acro-inspections-v4` contient `advanced` au format `acro-advanced-v1`. Les mesures utilisent les plages Acro libres de la sélection, les événements après exclusions, les attaques et le suivi RC de F11. Chaque ligne restitue la famille, l’axe, les paramètres, le motif, les effectifs et les liens vers les trames. Le champ `proposal` reste nul. La simulation inverse du TPA est locale à Qt et utilise le même modèle que les facteurs exportés en JSON.

- **TPA classique.** Le [calcul de la branche active](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/flight/pid.c#L419-L433) emploie la position g et le seuil b en pourcentage. En haut, la fraction d’application vaut max(0, g − b)/(100 − b). En bas elle vaut max(0, b − g)/b. Le facteur vaut 1 − taux × fraction / 100. Le modèle respecte le plafond haut de 99 % et refuse les combinaisons de seuils basses ambiguës. La recherche inverse teste les taux entiers d’atténuation de 0 à 100 % et refuse une branche plate. La branche basse peut se désactiver après le premier franchissement. Les gaz du mélangeur sont [enregistrés après application éventuelle du boost](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/flight/mixer.c#L661-L676). Les valeurs RMS de D par régime sont donc descriptives. Chaque plage continue dure au moins 100 ms et exclut le seuil exact. Le résultat agrège les carrés sur toutes les trames retenues.
- **Anti-Gravity et I-Term Relax.** Médiane des variations absolues du terme I entre extrémités d’un geste. Les variations de gaz complètes sont séparées par sens, sur roulis et tangage. Les attaques de consigne sont filtrées par mode RP ou RPY. Aucune activation instantanée n’est déduite des seules valeurs d’en-tête.
- **Dynamic Idle.** Le [minimum configuré](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/flight/mixer_init.c#L313) est converti en tr/min par multiplication par 100. Les voies eRPM sont converties en régime mécanique avec le nombre de pôles effectif et sa provenance. Les intervalles à 5 % de gaz au maximum durent au moins 50 ms, sans franchir une coupure ni fusionner deux plages. Chaque moteur enregistré doit avoir une valeur positive exploitable. Le percentile 5 et la proportion de trames sous la cible portent sur le minimum instantané des moteurs.
- **Radio.** Le P95 des intervalles entre changements de commande et l’erreur RMS associée conservent leurs effectifs distincts. L’absence de variation observable ne fournit pas une fréquence de réception.

Les durées de 100 et 50 ms ainsi que le seuil de 5 % sont des conventions d’analyse versionnées. Leur qualification comme critères de décision reste ouverte.

#### Synthèse et suivi des gains · RC2

Après les mesures et avant tout filtrage de l’affichage, `advisor.synthesis` produit `plan.synthesis` au format `acro-synthesis-v1`. Une proposition doit couvrir tous les axes du paramètre et chaque cran doit être documenté en développement et en validation. Pour des propositions compatibles, le moteur intersecte les bornes, recalcule les écarts signés et choisit le cran retenu le plus proche de la valeur actuelle. Il écarte les actions qui se recouvrent et retire aussi leurs plages des vues détaillées. La portée d’un curseur doit être fournie explicitement. Les simulations LPF et TPA ne participent pas aux décisions.

Le suivi `acro-check-v2` ajoute cinq règles de gain à F21. La fiche de A conserve une copie de la proposition, des preuves et des tolérances. Seule la configuration enregistrée sur B sert à vérifier la variation réalisée. Les mesures de B sont comparées à méthode, unité et base identiques. Une baisse suffisante de la cible peut coexister avec une contrepartie défavorable. Les agrégats de session ne permettent pas une attribution causale. Le profil de synthèse et les révisions de calibration entrent dans la version des fiches.

#### Fourchettes de réglage · cible V1 après RC1

Conserver le contrat des observations de la RC1. Ajouter au plan de décision versionné un champ nullable `proposal`, produit par le noyau commun à Qt et au JSON. Une proposition contient `parameter`, `axes`, `unit`, `current`, `direction`, `lower`, `upper`, `delta_lower`, `delta_upper`, `first_trial`, les preuves des bornes et la révision de calibration. Figer ces éléments dans A avec les critères de vérification. Lire les anciennes fiches sans reconstruire de proposition a posteriori.

1. Identifier la valeur active, le pas et les limites dans l’unité Betaflight pour la version et le profil concernés. Distinguer une valeur désactivant la fonction. Rejeter une conversion ambiguë.
2. Chaque règle chiffre séparément l’effet utile minimal et la limite imposée par ses indicateurs secondaires, dans son domaine de calibration. Pour les gains, utiliser des essais comparables avec variation isolée du paramètre. Pour un filtre, confronter les réponses simulées aux mesures de bruit et de retard, puis vérifier sur des vols indépendants. Une simple corrélation ou un pourcentage fixe du réglage actuel ne suffit pas.
3. Intersecter les domaines admissibles des axes et des règles, puis arrondir les bornes vers l’intérieur sur la grille du firmware. Exiger une plage continue, finie, strictement du côté annoncé de l’actuel, avec tous ses crans justifiés. Refuser toute intersection vide ou ambiguë. Autoriser des bornes égales. Calculer les deux écarts par soustraction de la valeur actuelle après arrondi. Le premier essai correspond à la borne la plus proche.
4. Si la calibration manque ou que le plan bloque la modification, retourner `proposal: null` et un motif. Inclure les versions de calibration et de dictionnaire dans la clé de révision. Aucune construction de commande d’écriture.

Exemple de contrôle bloqué au format historique de la RC1. Les mesures restent accessibles par les références de preuve.

```json
{
  "rule_id": "pid.stop_damping",
  "rule_version": "1.0",
  "scope": {"axis": "pitch", "regime": "low_throttle"},
  "status": "blocked",
  "action": "inspect",
  "direction": null,
  "parameter_ids": ["damping"],
  "evidence_ids": ["event_42", "spectrum_8"],
  "blocked_by": ["mechanical.peak", "filters.d_noise"],
  "reason": "unresolved_noise",
  "observation_confidence": "high",
  "action_confidence": "insufficient",
  "target_metric": "reverse_peak",
  "guard_metrics": ["d_band_power", "tracking_rms"]
}
```

#### Identification en vol libre · 0.5

Le [diagnostic de référence](../diagnostic-welch-wiener.md) et son CSV figent les résultats du profil initial. Versionner le profil suivant séparément. Chaque résultat porte méthode, axe, trames, exclusions, domaine valide et motifs par métrique. Séparer spectres bruts, masque de qualification, mesures temporelles, prédictions FIR et courbes reconstruites. Le refus d’une branche laisse les autres consultables.

En 0.5-A, `analysis.response.Spectrum` conserve la cohérence brute séparément du transfert et de la cohérence masqués de `welch-wiener-v1`. Les intervalles `Region` partitionnent la grille selon les changements de motif. Le premier rejet détermine la borne continue utilisée par Wiener et affichée par Qt. Seuls les points qualifiés participent aux courbes et comparaisons. La [recette T27](../qualification.md#couverture-du-suivi) précise les cas limites.

En 0.5-B, `analysis.maneuvers.detect` produit les contextes natifs et les FFT locales dans le thread du suivi. `AxisResult.maneuvers` conserve les candidats avec leur groupe par axe. Le dialogue filtre ces objets et appelle `influence` sur les groupes inclus. Les identifiants restent fixes pendant les exclusions. Les données de la 0.3-C, le vote par quarts et les preuves du conseiller restent inchangés. Le [profil acro-gestures-v1](../qualification.md#gestes-candidats-en-acro-libre) est distinct de la future partition par gestes entre apprentissage et validation FIR. En 0.5-D, `analysis.identification.partition` fusionne les recouvrements entre axes pour attribuer les lots, puis déduplique les trames par axe. Le profil `acro-fir-v1` est isolé du suivi et du conseiller. `scripts/diagnose_fir.py` produit les prédictions, biais et motifs de refus. `scripts/summarize_fir.py` agrège les résultats. La [recette T28](../qualification.md#identification-causale-fir-et-wiener) fixe le protocole et documente la décision de maintien au banc.

- Détecter les gestes sur l’entrée seule par variation et énergie locale de consigne. Conserver les marges temporelles dans chaque segment. Fusionner les recouvrements avant tout découpage et annoter sens, amplitude, gaz, couplage et saturation. La qualification du rebond exige un retour de consigne stable. Les annotations restent candidates jusqu’à validation.
- Agréger Sxx, Syy et Sxy en unités linéaires. Par fréquence, publier la contribution de chaque geste à Sxx, l’effectif pondéré (Σw)²/Σw² et la dispersion du transfert complexe en retirant successivement chaque geste. Cet effectif ne garantit pas l’indépendance. Comparer au vote historique par quarts. Conserver la cohérence brute pour inspection. Dérouler la phase et estimer sa pente uniquement sur des bandes contiguës étayées. Traiter le gain continu séparément en cas de centrage.
- Comparer Wiener à un FIR causal par moindres carrés pénalisés sur les différences des coefficients. Borner la mémoire selon le rang utile de l’entrée. Former les retards par segment et exclure les amorces sans historique. Ajuster ordre et pénalité sur des groupes de gestes distincts du test final. Aucun échantillon de contexte partagé entre lots. Versionner partition, ordre, pénalité et prétraitement. Examiner résidus, corrélation avec l’entrée, erreur prédictive face à une référence simple et sensibilité des métriques au modèle. S’abstenir quand plusieurs réponses contradictoires expliquent les données.
- Réserver CHIRP à la confrontation indépendante sur points d’injection compatibles et fréquences communes. Consigner séparément les résultats sur vols tenus à l’écart. Transmettre au conseiller les bornes, exclusions et faits qualifiés. Exclure les extrapolations et toute déduction de marge à partir du seul suivi.

#### Essai statique indépendant

En 0.4-E, `analysis.trial` construit un couple immuable de `Stage` et valide la bande. La réponse analytique est calculée dans la vue. Un thread Qt charge uniquement le canal requis pour le rejeu à partir de la sélection figée. Les deux modèles reçoivent les mêmes blocs alignés, avec une amorce commune exclue des mesures. Les résultats restent dans la boîte de dialogue, sans cache persistant ni mutation du profil. La [recette T24](../qualification.md#essai-statique) précise les calculs et les refus.

Réutiliser les modèles validés de F12. Comparer référence et variante sur une même grille, à fréquence de traitement connue. Vérifier paramètres, stabilité numérique des coefficients et bande admissible avant calcul. Limiter la première implémentation aux étages statiques explicitement testés, par exemple PT1. Ne pas substituer la fréquence du journal à celle de la boucle firmware.

Pour le rejeu échantillonné, exiger un signal d’entrée réellement enregistré au bon endroit, sans décimation incompatible. Initialiser les états à chaque bloc, exclure le transitoire initial et utiliser les mêmes fenêtres dans les deux cas. En présence d’un étage adaptatif inconnu en amont et sans entrée intermédiaire, limiter le résultat au modèle théorique de l’étage connu. Retourner les modes « théorique », « rejeu de trace » ou « indisponible » et leurs limites. Les résultats simulés portent une provenance distincte, exclue des faits de vol et des levées de blocage. La clé de simulation comprend la variante, la cadence et la version du modèle.

#### Vérification et cycle de vie

**Lot 0.8-E.** `desktop.checks` lance le calcul dans un travailleur Qt annulable. `advisor.verification.freeze` analyse le périmètre des cartes Advisor, soit toute la session Acro libre. La référence fixe le contrôle, l’objectif éventuel de lacet, le paramètre, la direction attendue de la métrique, la contrepartie, la note, les paramètres d’en-tête et les preuves. Les sélections temporelles de la comparaison restent indépendantes. La sélection de B n’est accessible qu’après écriture de A.

`evaluate` réutilise la référence figée. Pour les règles d’arrêt, il cherche dans les cinq premiers candidats F07 de B le premier passage complet de même méthode, sur une machine confirmée commune et hors exclusions. Il conserve rang, distance et ancres. Les autres preuves sont descriptives. `analysis.multiflight` produit séparément le suivi et le gyro RMS sur les classes communes. `analysis.configuration` contrôle les changements de paramètres. Un delta est masqué pour des conventions incompatibles. Les tolérances sont vides en production. La [recette T25 et T26](../qualification.md#fiches-avantaprès) distingue observations et attribution.

`storage.checks` conserve les révisions JSON dans `checks.sqlite` (schéma 1), avec UUID, révision, horodatage UTC et état d’archive. Chaque écriture vérifie la dernière révision sous transaction immédiate. Les archives conservent les valeurs, le contexte et les références aux trames sans recopier les séries. Les changements de méthode, de règle, de dictionnaire, de révision matérielle, d’exclusions ou de paramètres rendent le résultat concerné obsolète. Le contrôle des sources se fait pour les sessions ouvertes, identifiées par empreinte et décalage. Une source absente est signalée. Une référence obsolète doit être réévaluée séparément avant la prochaine évaluation de B. Les critères initiaux restent fixes. Une modification de cible demande une nouvelle fiche.

Figer les preuves et critères de A avant de consulter B. Le comparateur F15 confirme l’identité, la configuration, les changements réellement observables et le domaine commun. Utiliser F07 pour les témoins. Comparer les indicateurs avec les mêmes méthodes et seuils versionnés, à horizon commun. L’inversion du sens favorable pour certaines métriques est déclarée par règle. Une tolérance non validée, des modifications multiples ou des conditions incompatibles interdisent une attribution au paramètre. Conserver les deltas descriptifs. Une amélioration de la cible ne masque aucune dégradation secondaire.

Clé de calcul Advisor = sélection canonique + versions des règles et du dictionnaire + révisions des preuves, témoins et paramètres matériels utiles + objectif. Invalider les résultats et le résumé F17 sur modification pertinente. L’instantané initial reste consultable avec le statut « obsolète » si nécessaire. Une réévaluation crée une nouvelle révision. Si une source est oubliée, proposer la suppression des fiches liées ou leur conservation sans les extraits supprimés et marquer le lien indisponible. Ne pas restaurer des données volontairement effacées.

## 6. Interface locale et contrats

Le fil graphique reste propriétaire des widgets. Un `QThread` crée sa propre instance de `Library` et ouvre la connexion SQLite dans ce fil. Il envoie la progression à la fenêtre et rend le rapport à la fin de la tâche. Une fermeture en cours d’import demande l’annulation et attend la fin du travail avant de détruire la fenêtre.

Les contrats ci-dessous décrivent les opérations Python prévues pour la V1. La première interface couvre l’import, la progression, l’annulation, la consultation des sessions, les courbes interactives et les exports JSON et CSV. Les autres opérations suivent le plan de développement.

| Opération | Comportement |
|---|---|
| Importer un lot | Lecture des fichiers locaux en arrière-plan et index par fichier et session |
| Consulter une tâche | Progression par signaux Qt et rapport final |
| Annuler une tâche | Demande d’interruption vérifiée entre les blocs |
| Consulter une session | En-têtes interprétés, capacités, segments, avertissements et versions |
| Lister les événements | Filtres, pagination stable et compteurs, y compris les motifs d’exclusion |
| Lire les signaux | Canaux autorisés, plage en µs, largeur en pixels et mode natif ou enveloppe |
| Consulter un geste et ses témoins | Trames sources, mesures détaillées, témoins et critères de rejet |
| Comparer les événements | Deux événements, mesures communes, limites et deltas orientés B − A |
| Évaluer les réglages | Sélection et objectif, retourne un résultat versionné ou une tâche |
| Simuler les filtres | Référence et variante locale saisie, retourne courbes, origine et limites sans toucher au profil |
| Préparer une vérification | Créer une fiche à partir d’un conseil A et de ses critères |
| Relire la vérification | Consulter la fiche et ses révisions, y compris les résultats devenus obsolètes |
| Évaluer la session B | Évaluer B via le comparateur et ajouter une révision, sans modifier A |
| Archiver une vérification | Archiver ou réouvrir la fiche avec contrôle de révision |
| Comparer des sessions | Deux à quatre sélections, référence, diff de configuration, grille commune, mesures et refus par session |
| Lister les canaux | Catalogue natif et calculé, capacités, unités et dépendances |
| Gérer les vues | Lister, créer, modifier ou retirer une vue par identifiant |
| Exporter une sélection | Sélection, champs et format CSV, produit un flux local annulable |
| Lancer une analyse | Sélection et famille PID, filtres, CHIRP ou diagnostics, renvoie une tâche réutilisable |
| Charger un résultat | Résultats, provenance, versions, liens de preuve et motifs d’absence |
| Charger le tableau de bord | Synthèse progressive qualifiée par sélection et révision |
| Gérer les profils | Bibliothèque, création, modification et archivage par identifiant |
| Associer le profil | Liaison, confirmation de métadonnées ou dissociation, invalidation ciblée |
| Lire les spectres | Paramètres validés, résultat en cache ou tâche asynchrone |
| Annoter un événement | Correction ou exclusion avec contrôle de révision pour éviter un écrasement |
| Oublier la session | Oubli local après confirmation, sans effacer les autres sessions du fichier |

Exemple de réponse partielle fictive. La valeur nulle interdit de confondre une observation interrompue avec une stabilisation instantanée.

```json
{
  "event_id": "evt_042",
  "axis": "roll",
  "anchor_us": 198158000,
  "ruleset": "acro-experimental-1",
  "metric": {
    "name": "settling_time",
    "value": null,
    "unit": "ms",
    "status": "partial",
    "reason": "new_setpoint",
    "observed_us": 70000
  }
}
```

Partager des objets Python entre le noyau et Qt. Utiliser JSON pour les exports de résumés. Pour les signaux, retourner des tableaux binaires typés et décrits par un en-tête versionné, avec unités et validité. Pour une vue longue, fournir une enveloppe min/max ordonnée par temps, sans relier les discontinuités. Au zoom, demander les données natives et annuler les anciennes requêtes. Le curseur interroge la valeur native quand le graphique est réduit. Le calcul scientifique ne reçoit jamais les enveloppes d’affichage.

## 7. Performance, validation et livraison

**Budgets et [premières mesures Linux du lot 0.9-B](../qualification.md#navigation-et-performances).** Poste Linux de référence à fixer, cible préliminaire de quatre cœurs, 16 Go de mémoire et SSD. Mesurer sur le plus gros vol du corpus et sur le lot complet. Consigner matériel, versions et état du cache.

| Opération | Objectif de recette à confirmer |
|---|---|
| Première fiche de session | En-tête visible en moins de 2 s, avant calcul spectral |
| Vol de 30 Mo, cache vide | Événements consultables en moins de 15 s |
| Comparaison de quatre sessions déjà décodées | Premier diff de configuration en moins de 1 s, progrès visible pour les calculs restants |
| Export CSV | Écriture par blocs, mémoire supplémentaire indépendante de la durée du vol |
| Sept imports | Un calcul lourd simultané par défaut, mémoire cumulée des processus de calcul < 2 Go |
| Zoom et changement de témoin sur cache chaud | 95e percentile < 200 ms sur 50 actions, données affichées comprises |
| Annulation | Retour visuel immédiat, fin du traitement concerné sous 2 s |

### Essais pilotes hors ligne

Le module Qt `desktop.guide` embarque les consignes et les points de contrôle de la 0.9-C. Les deux exemples externes empruntent la même voie d’import que les vols du pilote. Le chronomètre monotone est volontaire et indépendant des temps de vol. Le filtre Qt intercepte F8 pendant l’exercice, y compris dans les dialogues de preuve. Le signalement est manuel.

Chaque sauvegarde explicite écrit atomiquement un JSON de schéma 1 dans `pilot-tests/` sous la racine du cache. Les observations sont séparées des profils, annotations et contrôles Advisor. Le [script de synthèse](../../scripts/summarize_pilots.py) agrège les effectifs et les temps sans recopier les notes. Le [protocole T20](../parcours-pilotes.md) précise les limites de ces mesures.

### Gel et distribution des bêtas 0.9-D et 0.9-E

Le [manifeste de qualification](../beta-candidates.json) associe au code de la bêta les dépendances verrouillées, les profils d’analyse, le protocole, le relevé et les empreintes des journaux de développement. Le contrôle est volontairement strict sur l’ensemble de la version. Rejouer les mesures historiques depuis la révision du gel. Toute évolution des candidats appelle une nouvelle référence et une nouvelle campagne indépendante.

Le [protocole](../../scripts/qualify_beta.py) réutilise `analysis.review` pour lire les plages complètes et rapprocher les événements. Le plan préalable lie les trois feuilles, la session, la machine déclarée, la tolérance et l’objectif de rappel au gel. L’évaluation vérifie son empreinte avant de lancer le détecteur. Les rapports restent externes au moteur de décision. Aucun score n’active un conseil.

La construction produit un reçu par plateforme. Le test du binaire autonome vérifie son empreinte et enregistre le nombre de trames décodées. Le [conditionnement](../../scripts/package_beta.py) vérifie ce reçu et la concordance des sources avant d’assembler les fichiers dans un répertoire temporaire, puis de publier localement l’archive et sa somme de contrôle.

### Recette de distribution 1.0

Le [gel RC](../rc-candidates.json) conserve sa propre empreinte pour permettre la comparaison avec la bêta. Le [pilote de recette](../../scripts/check_release.py) vérifie et extrait les deux archives, puis monte chaque application et le journal en lecture seule dans une racine Bubblewrap hors ligne. Seul un dossier de travail temporaire est partagé en écriture. Le code de persistance de la révision bêta prépare sur l’hôte les données de test après import par le binaire bêta.

Le [scénario Qt](../../src/pid_tune/desktop/acceptance.py) enchaîne les signaux de fin d’import, de calcul et d’export CSV et ferme la fenêtre avant de produire le résultat. Le pilote contrôle les exports hors processus, puis compare les bases SQLite en lecture seule. La version, le schéma et les enregistrements utilisateur doivent être conservés. Le champ dérivé `flights.log` est recalculable. Les compteurs de l’en-tête SQLite peuvent changer à la réouverture de la base.

### Qualification du conseiller

Construire pour chaque famille une matrice de cas positifs, contradictoires, incomplets et sans changement justifié. Utiliser des signaux synthétiques contrôlés et des extraits de vols séparés de la calibration. Tester l’invariance à l’ordre des règles, la reproductibilité, les alias, les réglages partagés, les cycles, les masquages et l’impossibilité de publier une direction avec blocage. Les tests rejettent les fourchettes sans calibration, incohérentes, hors grille ou bloquées, ainsi que toute commande d’écriture. Une règle non qualifiée reste limitée au contrôle. Les sept journaux ne suffisent pas à valider toutes les directions. Suivre T21 à T26 du cahier fonctionnel.

### Références de validation

Les [calculs historiques](../../research/gui/trace.py) restent disponibles pour comparer les fenêtres temporelles, la FFT et la régularisation. Le [prototype des arrêts](../arrets_v1.py) et le [banc CHIRP](../vols_chirp.py) restent des témoins indépendants. Les imports de production ne dépendent ni de ces scripts ni de l’ancienne interface.

### Livraison incrémentale

Le [plan de développement](plan-developpement.md) remplace le découpage initial en cinq lots. Les versions 0.1 à 0.9 sont des jalons de refonte. Le paquet historique s’identifie déjà comme 0.6.0. Maintenir des identifiants de construction distincts, un format de stockage versionné et des migrations testées depuis le premier profil persistant.

Chaque livraison exécute les tests des versions précédentes. Les données synthétiques rapides couvrent les contrats et la plupart des calculs à chaque modification. Le corpus entier est rejoué avant chaque jalon, avec versions des outils et écarts conservés. Une évolution de seuils exige un rapport de différences. Les fichiers sources restent en lecture seule.

Le [script de construction](../../scripts/build_desktop.py) produit un fichier autonome pour le système hôte. Le [test du binaire](../../scripts/check_desktop.py) vérifie le démarrage et l’import d’un extrait hors du dépôt. Qualifier les deux plateformes sur des machines vierges avant diffusion, notamment les bibliothèques graphiques, les chemins Unicode et le fonctionnement du cache. Le premier paquet reste un exécutable portable non signé.
