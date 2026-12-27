# pid_tune · Plan de développement de la refonte

[Spécifications F01 à F21 et recette T01 à T28](specifications-fonctionnelles.md) · [Architecture et migration](architecture-technique.md) · [Démonstrateur existant](../arrets_v1.html)

## 1. Trajectoire proposée

La première livraison permet de lire et de qualifier les données dans une fenêtre Qt ou en ligne de commande. La deuxième ajoute l’explorateur de courbes interactif. Les suivantes enrichissent les mesures avant de relier celles-ci aux gestes du pilote et aux configurations. La version publique 1.0 réunit les neuf espaces, dont le Tuning Advisor. Le pilote peut examiner une fourchette personnalisée et sa variation dès la V1, retrouver ses preuves et vérifier une modification réalisée en dehors de l’application. Le développement commence par le risque le plus coûteux à découvrir tardivement, une mauvaise interprétation des données de vol.

**Numérotation.** Les libellés 0.1 à 0.9 ci-dessous désignent les jalons de la refonte. Le [paquet historique](../../research/gui/__init__.py) annonce déjà 0.6.0. Pour éviter une régression de version, utiliser les étiquettes Git refonte-0.1 à refonte-0.9 et les préversions Python 1.0.0a1 à 1.0.0a8 puis 1.0.0b1. Réserver 1.0.0rc1 et les RC suivantes aux essais de diffusion, puis publier 1.0.0. Aucune étiquette créée à ce stade.

| Jalon | Résultat que le pilote peut essayer | Dépendance fonctionnelle | Charge indicative |
|---|---|---|---:|
| 0.1 | Lire un lot et vérifier les sessions et les unités sous Qt ou en ligne de commande | Corpus et décodeurs | 3–5 sem. |
| 0.2 | Naviguer, personnaliser les courbes et exporter en CSV | 0.1 | 3–4 sem. |
| 0.3 | Mesurer le suivi PID et constituer les preuves du conseiller | 0.2 | 3–5 sem. |
| 0.4 | Explorer le bruit et essayer un filtre statique hors ligne | 0.2 et briques FFT de 0.3 | 5–8 sem. |
| 0.5 | Suivi partiel, gestes, FIR expérimental et confrontation CHIRP | 0.3 et 0.4 | 6–10 sem. |
| 0.6 | Examiner les diagnostics et les premiers conseils par règle | 0.2 à 0.5 | 5–8 sem. |
| 0.7 | Relier les conseils aux témoins et aux contre-exemples | 0.6 | 3–4 sem. |
| 0.8 | Gérer les profils et vérifier une modification entre vols | 0.3 à 0.7 | 4–7 sem. |
| 0.9 | Arbitrer les conseils dans le Tuning Advisor et finaliser les neuf espaces | 0.8 | 3–6 sem. |
| 1.0 | Qualifier les conseils et distribuer la suite hors ligne | 0.9 et validation indépendante | 3–5 sem. |

**Estimation de cadrage** : 38 à 62 semaines-personnes jusqu’à la 1.0, pour une personne expérimentée à temps plein, incluant tests et documentation à chaque jalon, première distribution Linux et sans calendrier imposé. Ce n’est pas un engagement de date. Les délais de collecte de vols, de disponibilité des pilotes, une éventuelle réécriture du décodeur et un portage natif supplémentaire ne sont pas inclus. Réestimer après 0.1 puis 0.5. Le passage dépend des preuves de qualité ci-dessous.

La 0.5 inclut une provision supplémentaire estimée à 3 à 5 semaines-personnes pour la sélection des gestes, le FIR et les essais hors apprentissage. L’intégration du conseiller ajoute une provision de **5 à 9 semaines-personnes** aux 30 à 48 initiales. Elle se répartit entre les essais de filtres en 0.4, le moteur de règles en 0.6, le suivi avant/après en 0.8, l’interface et les conflits en 0.9, puis la qualification en 1.0. Les preuves et témoins réutilisent les travaux déjà prévus en 0.3, 0.5 et 0.7. Cette estimation initiale exclut la calibration des fourchettes ajoutée au périmètre de la V1.

## 2. Règles communes

- Chaque jalon laisse une commande ou une application utilisable, un exemple reproductible, des tests automatiques et une note de version précisant formats, limites et changements de résultats. Préserver les journaux originaux et garder les références scientifiques hors du paquet distribué.
- À chaque modification, exécuter tests unitaires, contrats et contrôles de types concernés. À chaque jalon, rejouer les sept fichiers du [manifeste](../vols_chirp.sha256) et les deux anciens journaux sur les fonctions déjà disponibles. Conserver un rapport des écarts avec versions, paramètres et matériel. Les cas synthétiques connaissent la réponse attendue. Les vols réels vérifient la cohérence et les régressions.
- Un calcul incomplet doit avoir un motif visible, une unité et un périmètre explicites. Une valeur absente ne devient jamais zéro. Interdire toute modification du contrôleur et toute transmission réseau de journaux.
- **Dès 0.1**, constituer les jeux manquants : autres firmwares, fichier multisession partiellement corrompu, machine supplémentaire avec feedforward actif, vols à réglage inchangé et à réglage modifié. Obtenir l’autorisation d’utiliser chaque enregistrement et éviter les coordonnées dans les données partagées. Réserver au moins une machine indépendante pour la validation finale, sans l’utiliser pour calibrer les seuils.
- Les travaux scientifiques peuvent avancer en parallèle sur les fixtures après 0.1. La livraison reste cumulative. Les outils de [comparaison CHIRP](../vols_chirp.py) et [détection d’arrêts](../arrets_v1.py) restent des références indépendantes. Les utiliser en démonstration dès 0.2 avant leur intégration complète.

- Pour chaque règle du Tuning Advisor, tenir une fiche de qualification indiquant firmware, données nécessaires, mesures, contre-indications, effet attendu, indicateurs secondaires et tests. Distinguer « contrôle disponible » et « direction qualifiée » et « plage qualifiée ». Aucun résultat simulé ne sert de preuve qu’un réglage a fonctionné sur le drone.

## 3. Contenu détaillé des jalons

### 0.1 · Import, décodage et modèle de données

**Objectif.** Prouver que les grandeurs qui alimenteront les diagnostics sont fidèles aux trames.

1. Isoler un noyau Python sans dépendance graphique, verrouiller l’environnement, établir les commandes de test et l’inventaire des licences. Figurer dans le rapport le hash des fichiers sources et la version de chaque décodeur.
2. Implémenter le contrat de lecture par blocs, l’adaptateur de référence et le candidat Orangebox. Indexer les sessions et les champs par nom. Conserver les états lents, offsets, facteurs ×10, unités et capacités.
3. Détecter trames manquantes, retours de compteur, périodes d’armement et CHIRP. Mesurer la cadence et contrôler le décodage des champs signés, des gaz et de la télémétrie.
4. Mettre en place SQLite, stockage colonnaire, import annulable et reprise après interruption. Définir les fichiers de test courts de référence et les règles de migration du cache.
5. Établir le dictionnaire initial des paramètres et des unités par famille de firmware. Distinguer explicitement valeur nulle, désactivation, absence et incompatibilité pour préparer T22.

**Découpage des travaux.** Le [lot 0.1-A](../qualification.md#segmentation-des-vols) couvre la segmentation et les exclusions de F03. Le [lot 0.1-B](../qualification.md#réglages-et-capacités-par-axe) couvre le dictionnaire initial, les unités, les prérequis de mesure par axe et les contrôles de normalisation T02. Il prépare les règles d’abstention de T22. Le [lot 0.1-C](../qualification.md#import-par-lot-et-reprise) couvre T01, la progression, l’annulation du lot, la reprise par session, la migration du cache et deux extraits de référence indépendants. La qualification des diagnostics reste prévue dans les versions suivantes.

**Démonstration.** En une commande, obtenir une fiche par session pour les neuf journaux, un lot avec doublon et une session corrompue. Le rapport liste les divergences au lieu de choisir silencieusement une valeur.

**Sortie · F01–F03, T01–T03.** Identité des champs critiques contrôlée sur des extraits de référence indépendants. Les sept journaux modernes sont lisibles et les deux anciens ont des limitations explicites. Le corpus contient 42 balayages attendus. Décision documentée sur l’adaptateur de production. Une anomalie d’échelle ou d’horloge bloque les analyses touchées.

### 0.2 · Flight Explorer et export

**Objectif.** Donner au pilote un explorateur autonome qui permette aussi de vérifier le moteur.

1. Étendre la fenêtre Qt du jalon 0.1. Réutiliser le dépôt multiple, la progression, l’annulation et le changement de session pour l’explorateur. Tester la navigation pendant les imports sous Linux et Windows.
2. Implémenter le catalogue logique de canaux et les signaux calculés simples. Préparer les sept vues de F10, les modèles persistants et le choix des couleurs et échelles. L’énergie par bande sera branchée en 0.4.
3. Construire une chronologie des segments, un rendu réduit conservant les extrêmes, le zoom, le déplacement, les curseurs synchronisés et la sélection de plage. Lire les valeurs natives sous le curseur.
4. Ajouter l’export CSV natif par colonnes et intervalle, les unités, la protection des champs sensibles et les erreurs d’écriture. Préparer les commandes de navigation directe à un horodatage.
5. Donner une référence stable à chaque plage, indicateur et signal pour que le conseiller puisse rouvrir ses preuves au bon instant. Vérifier la restauration après changement de vue.

**Avancement.** Le [lot 0.2-A](../qualification.md#explorateur-de-courbes) livre les premières vues, le catalogue, les curseurs et le CSV natif. Le [lot 0.2-B](../qualification.md#modèles-et-canaux-calculés) ajoute les calculs moteurs, les poids PID, l’accélération, la puissance conditionnelle, les modèles nommés, les couleurs et les échelles. Le scénario AOS Mini est automatisé. Le [lot 0.2-C](../qualification.md#navigation-et-références-de-session) relie les segments aux courbes, restaure les sélections et curseurs par référence stable et détaille les lacunes et la cadence par canal. Le test des exécutables exerce la navigation pendant un second import sous Linux et sous Wine. La vérification sur un poste Windows natif reste ouverte. L’énergie par bande reste prévue en 0.4.

Le [lot 0.2-D](../qualification.md#intégrité-des-exports-et-des-sélections) protège les exports CSV et JSON lors des changements de session, invalide les dialogues devenus obsolètes et traite les échecs de sauvegarde des modèles et positions. Le [lot 0.2-E](../qualification.md#recette-de-la-préversion-100a2) mesure et optimise le rendu et la mémoire, rejoue les sept vues sur les neuf vols sous Linux et Wine et prépare la [préversion 1.0.0a2](../../HISTORY.md). La recette Windows native et le contrôle interactif sur les bureaux cibles restent ouverts avant de poser l’étiquette de livraison.

**Démonstration.** Sur AOS Mini, retrouver 198,158 s, épingler deux curseurs, afficher les moteurs, sauvegarder la vue puis exporter 300 ms de données. Rouvrir la vue sur un log incomplet.

**Sortie · F01–F03, F05, F10, T01–T03, T11.** Les pics courts survivent au changement de résolution. La sélection CSV contient les trames natives attendues. Navigation, redémarrage et deuxième import n’altèrent ni les notes existantes ni les originaux. Mesurer une première fois latence et mémoire.

### 0.3 · PID Analysis

**Objectif.** Caractériser la réponse sur un vol et une plage explicitement sélectionnés.

1. Implémenter l’erreur, la RMS temporelle, les quantiles et le découpage par amplitude, axe et gaz. Vérifier les signes sur des rotations positives et négatives.
2. Extraire Wiener et Welch en fonctions indépendantes. Valider montée, dépassement et stabilisation sur un système connu. Afficher dispersion et motifs de refus sur entrées insuffisantes.
3. Ajouter l’analyse descriptive P/I/D/F, l’attaque du feedforward, l’amortissement, la dérive de I et le couplage transverse. Introduire les sélections et références de trames utilisées en 0.6.
4. Construire les vues par axe et la superposition au sein d’une session. Distinguer réponse reconstruite et signal mesuré. Préparer le calcul complexe employé par Bode en 0.5.
5. Préparer les preuves F18 pour P/I/D, feedforward et radio, avec effectifs, provenance et limites. Associer à chaque cible une mesure de contrepartie, par exemple rebond, bruit D et erreur RMS.

**Avancement.** Le [lot 0.3-A](../qualification.md#suivi-pid-en-acro-libre) couvre le point 1 et une première comparaison des trois axes du point 4. La sélection est explicite et le pic signé est consultable dans les courbes. T02 est rejoué sur le corpus et T12 est amorcé sur les métriques temporelles. Le [lot 0.3-B](../qualification.md#welch-et-wiener) couvre le point 2, le transfert complexe par axe, la navigation vers les fenêtres, T09 et la partie réponse indicielle de T12. La dispersion utilise quatre blocs temporels en attendant la détection des manœuvres. Les seuils de reconstruction restent exploratoires. Le [lot 0.3-C](../qualification.md#contributions-et-couplage) couvre le point 3 et les cas F nul, F absent et commandes simultanées de T12. Les gestes sont référencés par leurs trames dans la sélection de suivi. Le [lot 0.3-D](../qualification.md#superposition-des-analyses-pid) couvre le point 4 avec les vues des pics, du transfert et des échelons, la référence A en mémoire et l’intersection des fréquences qualifiées. Le [lot 0.3-E](../qualification.md#mesures-pour-le-tuning-advisor) couvre le point 5 avec les mesures, contreparties, effectifs, limites et plages sources pour P, I, D, feedforward et radio. Les cinq lots de développement sont implémentés. La qualification des seuils sur davantage de gestes, les règles de conseil et la validation Windows native restent distinctes de ce jalon. La coupure de Bode reste prévue en 0.5.

**Démonstration.** Comparer les trois axes, changer la plage de gaz, retrouver la période de forte erreur. Montrer un cas sans F et un cas où F est enregistré à zéro.

**Sortie · F08–F09, F11, T02, T09, T12.** Vérifier les métriques sur cas synthétiques avec plateau connu puis absent. Une fenêtre unique ou un ton isolé ne produit pas une réponse large bande qualifiée. Les comparaisons entre vols attendent 0.8.

### 0.4 · Filters & Noise et essai statique

**Objectif.** Relier une zone de bruit à un moment et aux conditions moteur observées.

1. Étalonner FFT, PSD et spectrogramme temporel. Raccorder l’énergie locale aux signaux calculés. Vérifier la puissance sur des sinusoïdes connues à plusieurs fréquences d’échantillonnage.
2. Ajouter les cartes par gaz et RPM, l’index des fenêtres par cellule, les harmoniques et les pics persistants. Autoriser la saisie locale du nombre de pôles si absent. Cette donnée deviendra une métadonnée de profil en 0.8.
3. Aligner gyro avant/après, calculer atténuation, cohérence et retard apparent sur les bandes valides. Superposer les coupures configurées et les étendues dynamiques.
4. Représenter les branches gyro et D par famille de firmware vérifiée. Prévoir une liste de repli quand l’ordre ou le modèle est inconnu.
5. Livrer F20 depuis la vue Filtres. Comparer un étage statique de référence et une variante manuelle sur un signal synthétique puis sur une entrée compatible. Montrer le mode théorique seul sur un log décimé. Refuser toute modification du profil réel.

**Avancement.** Le [lot 0.4-A](../qualification.md#spectres-et-puissance-locale) couvre le point 1, les bases de T13 et le lien avec les signaux calculés de F10. Le [lot 0.4-B](../qualification.md#cartes-de-régime-et-pics-persistants) couvre le point 2 et complète T13 avec les cartes, l’index des fenêtres, les pôles locaux, les trois premiers rangs et les pics candidats. Le [lot 0.4-C](../qualification.md#gyro-avant-et-après-filtrage) couvre le point 3 et la mesure de T14 sur un filtre connu. Le [lot 0.4-D](../qualification.md#branches-gyro-et-d) couvre le point 4 sur trois révisions vérifiées et complète T14 par la réponse des PT statiques et le repli sans ordre. Le [lot 0.4-E](../qualification.md#essai-statique) couvre le point 5 (F20, T24) pour les PT statiques. Le rejeu est validé sur entrée synthétique à pleine cadence. Les neuf fichiers ne fournissent aucune entrée compatible pour confirmer le rejeu en vol réel. L’accès depuis le conseiller reste prévu en 0.9.

**Démonstration.** Sur une rampe simulée puis une Blackbox, distinguer une harmonique moteur d’un pic fixe, ouvrir les trames de la cellule et afficher la couverture. Retirer le nombre de pôles et constater la disparition des mesures mécaniques.

**Sortie · F09–F10, F12, F20, T09, T13–T14, T24.** Conversion électrique/mécanique validée, cellules sans données distinctes des zéros, bande de Nyquist respectée. Les modèles théoriques et les mesures de chaîne sont identifiables séparément.

### 0.5 · Suivi en vol libre, identification et CHIRP

**Objectif.** Évaluer ce qu’un vol ordinaire permet réellement de retrouver.

1. Confirmer les règles d’identification des axes, intervalles et répétitions par famille de firmware. Ajouter l’exclusion manuelle et les raisons de rejet.
2. Livrer Bode, phase déroulée par bande, cohérence, couverture de l’entrée et coupure à −3 dB sous conditions. Rendre les fenêtres contributrices navigables.
3. Confronter répétitions puis vol libre sur fréquences communes. Afficher l’effet potentiel de F et des changements de régime. Ne pas combler les bandes manquantes.
4. Rejouer les [42 lignes du banc](../vols_chirp.csv), qui correspondent à sept vols, trois axes et deux sélections. Ces 42 résultats sont distincts des 42 balayages physiques.
5. Publier les bandes, motifs de rejet et conditions d’excitation comme faits consommables par le conseiller. Tester qu’une cohérence faible en vol libre ne déclenche pas à elle seule une recommandation de coupure.

**Découpage et recette.** Partir du [diagnostic Welch et Wiener](../diagnostic-welch-wiener.md). Les cinq points précédents sont répartis entre les lots suivants.

- **0.5-A · Disponibilité et couverture.** [Recette réalisée](../qualification.md#couverture-du-suivi) sur le profil initial. Les états, cohérences, bandes, trous et motifs par axe sont consultables indépendamment. Les mesures directes restent visibles lors d’un refus. T09 et volet couverture de T27. Les essais par geste restent en 0.5-B.
- **0.5-B · Gestes en vol libre.** [Recette T12 et T27](../qualification.md#gestes-candidats-en-acro-libre) réalisée sur signaux synthétiques et portions Acro du corpus. Inspection, regroupement, exclusions, dispersion par gaz et influence d’un groupe dominant disponibles. Les inversions et les gaz élevés restent à confronter à des vols annotés. Les seuils restent exploratoires.
- **0.5-C · Référence CHIRP.** [Recette T03 et volet référence de T15](../qualification.md#référence-chirp-et-bode) réalisée sur 42 passages et deux révisions. Exclusions locales, répétabilité complexe, Bode et retard apparent par bande disponibles. La confrontation avec le vol libre reste en 0.5-E.
- **0.5-D · FIR expérimental.** [Recette T28 au banc](../qualification.md#identification-causale-fir-et-wiener) réalisée sur 546 essais. Le FIR améliore la prédiction face au retard seul sur 12 des 15 couples évaluables. Faux dépassements sur retard pur et refus systématiques des métriques sur le corpus. Maintien au banc, sans conseil ni publication dans le suivi.
- **0.5-E · Confrontation.** [Recette T15, T27 et T28](../qualification.md#confrontation-chirp-et-acro-libre) réalisée sur les 42 comparaisons. 16 écarts descriptifs, 20 intersections vides et 6 refus pour F actif. Les faits Welch restent descriptifs. La comparaison entre sessions et la validation indépendante nécessitent des données complémentaires.

**Démonstration.** Ouvrir KayouMini, isoler les deux répétitions de roulis et superposer le vol libre. Montrer un autre cas sans intersection valide. Justifier chaque fréquence retenue ou écartée.

**Sortie · F03, F08–F09, F11, F13, T03, T09, T12, T15, T27–T28.** Aucun point hors domaine commun ne contribue à la synthèse. Réconcilier les différences avec le banc historique. Réévaluer les seuils et la charge restante. L’autotuning n’est pas un critère de passage.

### 0.6 · Flight Events, Diagnostics et moteur de conseil

**Objectif.** Donner accès aux événements qui expliquent les mesures agrégées.

- **0.6-A · Détection et chronologie.** [Recette T03 et T04](../qualification.md#événements-de-vol-en-acro-libre) réalisée sur la chronologie des gestes, les transitions, les gaz bas et la navigation vers les trames. Les 102 arrêts du prototype sont retrouvés. Les inversions sont couvertes par des tests synthétiques et restent à valider en vol.
- **0.6-B · Réponse après arrêt.** [Recette T05 et cas temporel T16](../qualification.md#réponse-après-arrêt-et-variation-de-gaz) réalisés sur signaux synthétiques et corpus. Rotation résiduelle, retour, pic inverse, stabilisation, erreur RMS et bornes moteur sur 83 arrêts complets et 19 interrompus. Contexte avant/après et puissance 20–90 Hz sur les variations de gaz.
- **0.6-C · Diagnostics.** [Recette des cinq familles F14](../qualification.md#diagnostics-en-acro-libre) sur neuf journaux. Preuves navigables, hypothèses, limites, fréquences, notes et masquage locaux. Les épisodes compatibles avec du propwash restent à examiner. Calibration sur extraits annotés à poursuivre en 0.6-D.
- **0.6-D · Annotations.** [Recette T08](../qualification.md#annotations-et-exclusions) sur les notes révisables, corrections, exclusions et restaurations. [Sept fiches et comparateur](../annotations/README.md) disponibles. Les lectures humaines indépendantes, l’arbitrage et la mesure des faux positifs sur une machine réservée restent à réaliser.
- **0.6-E · Moteur de conseil.** [Recette T21 et T22](../qualification.md#moteur-de-conseil-en-ligne-de-commande) en CLI avec `--advisor`. Huit règles de vérification couvrent les sept familles F18 avec preuves, compatibilité et abstentions. Les directions restent désactivées. La qualification humaine et le traitement complet des conflits restent ouverts.

**Démonstration.** Relier un arrêt à son intégrale et aux commandes moteur. Comparer deux signaux synthétiques avec le même pic inverse situé avant et après une nouvelle consigne. Vérifier que les conclusions diffèrent.

**Sortie · F03–F06, F08, F14, F18–F19, T03–T05, T07–T08, T16, T21–T22 en CLI.** Démontrer l’invariance à la taille des blocs et à la cadence. Documenter les écarts aux 102 candidats du prototype. Les alertes insuffisamment validées restent « à examiner ». Les témoins automatiques arrivent en 0.7.

### 0.7 · Recherche de gestes témoins

**Objectif.** Faire de la comparaison d’un événement réel la fonction distinctive du produit.

- **0.7-A · Recherche et admissibilité.** [Recette T06 et T07](../qualification.md#recette-t06-et-t07) sur les recherches locales et intersessions, les refus par critère, le mode strict et la navigation. Le banc retrouve les effectifs de 31 et 26 paires disjointes.
- **0.7-B · Classement.** [Recette du classement](../qualification.md#recette-du-classement) sur 102 arrêts. Cinq témoins visibles au maximum, détail des contributions, superposition des consignes, contexte moteur antérieur et mode strict. Les tensions par cellule restent inconnues sur le corpus. Les poids sont exploratoires.
- **0.7-C · Comparaison alignée.** Réalisé en `1.0.0a7.dev3`. Juxtaposition et superposition alignées à t₀, écarts sur horizon commun, inversion A/B, exclusion réversible et sélection manuelle. [Recette A/B sur 299 comparaisons](../qualification.md#comparaison-des-réponses-après-arrêt).
- **0.7-D · Diagnostics et qualification.** Réalisé en `1.0.0a7.dev4` pour les diagnostics associés aux arrêts. [Relecture exploratoire de 20 paires](../qualification.md#témoins-dans-les-diagnostics) sans gyro ni rang visible. La validation indépendante par des pilotes reste ouverte.
- **0.7-E · Preuves du conseil.** Réalisé en `1.0.0a7.dev5`. [Recette des preuves](../qualification.md#preuves-et-contre-exemples-du-conseil) en Qt et CLI. Cartes reliées aux passages sources, témoins et contre-exemples locaux pour les deux règles sur arrêt, absence motivée, recalcul après exclusion et masquage indépendant.

**Démonstration.** Reprendre les AOS à 198,158 s et 39,240 s. Montrer soit une paire admissible et ses critères, soit son rejet motivé. Ouvrir KayouMini sans arrêt rapide et vérifier le retour vers l’explorateur.

**Sortie · F05–F08, F14, F18, T05–T08, T16, T21.** Modifier le gyro seul ne change pas le classement. Interdire l’auto-comparaison, conserver les décalages et contrôler la symétrie des écarts. Comparer aux 31 paires exploratoires et aux 26 paires strictes, sans imposer ces nombres comme cible de qualité.

### 0.8 · Compare, Drone Profiles et suivi des conseils

**Objectif.** Organiser les vols et comparer directement plusieurs réglages observés.

- **0.8-A · Profils locaux.** Réalisé en `1.0.0a8.dev1`. [Recette T18](../qualification.md#bibliothèque-de-drones) sur la migration SQLite, les métadonnées, les associations confirmées, l’archivage et la correction des pôles de la carte RPM.
- **0.8-B · Réglages.** Réalisé en `1.0.0a8.dev2`. [Comparaison des réglages sur 36 paires](../qualification.md#comparaison-des-réglages) depuis Drones et les témoins, avec unités, alias, provenance, inversion et motifs de non-comparabilité.
- **0.8-C · Comparaison multivol.** Réalisé en `1.0.0a8.dev3`. [Recette T17](../qualification.md#comparaison-multivol) sur deux à quatre sessions avec plages indépendantes, référence modifiable, superposition des spectres et réponses, écarts et couverture des conditions communes.
- **0.8-D · Comparaison des gestes et invalidation.** Réalisé en `1.0.0a8.dev4`. [Recette T06, T17 et T18](../qualification.md#gestes-et-corrections-de-session) sur les gestes des plages multivol, le contrôle des profils, le recalcul ciblé des régimes et la conservation des données matérielles des vols passés.
- **0.8-E · Fiches avant/après.** Réalisé en `1.0.0a8.dev5`. [Recette T25 et T26](../qualification.md#fiches-avantaprès) sur la référence figée avant B, les paramètres observés, les témoins, les contreparties, les cas indéterminés et la réévaluation avec historique. Les tolérances restent à qualifier.

**Démonstration.** Comparer les trois AOS puis ajouter une autre machine. Distinguer les paramètres identiques, les valeurs modifiées et les incompatibilités. Changer de référence, puis retirer le quatrième vol sans perdre les sélections.

**Sortie · F07, F15–F16, F21, T06, T17–T18, T25–T26 sur les fiches.** Pas de confusion entre drones homonymes, ni d’effacement de notes après archivage. Les courbes ont des conventions compatibles ou un refus visible. Aucun verdict statistique entre configurations à ce jalon.

### 0.9 · Tuning Advisor, Dashboard et bêta intégrée

**Objectif.** Rendre le parcours complet utilisable sans connaissance des algorithmes.

- **0.9-A · Tableau de bord.** Réalisé en `1.0.0b1.dev1`. [Recette F17 et T19](../qualification.md#tableau-de-bord) sur la synthèse progressive, les compteurs par axe, les états indisponibles, les liens vers les preuves et le retour au tableau.
- **0.9-B · Navigation et performances.** Réalisé en `1.0.0b1.dev2`. [Navigation T19, redémarrage de T20 et budgets Linux](../qualification.md#navigation-et-performances). Accès clavier, états vides, historique par session, temps relatif, contraste, changements rapides, annulation et redémarrage. Premier en-tête disponible pendant le décodage.
- **0.9-C · Parcours pilotes.** Guide local, exemples et relevés disponibles en `1.0.0b1.dev3`. [Protocole et grille de relecture](../parcours-pilotes.md). Campagne ouverte. Faire réaliser les quatre parcours du cahier fonctionnel par des pilotes, relever les erreurs d’interprétation et les temps d’accès aux preuves puis vérifier le redémarrage hors ligne (T20).
- **0.9-D · Qualification et paquet bêta.** Gel, relevé de développement et paquets réalisés en `1.0.0b1.dev4`. [Protocole et résultats](../qualification.md#bêta-de-test). Qualification indépendante ouverte. Obtenir les annotations sur une machine hors calibration et publier précision, rappel, effectifs et incertitudes par famille, axe et régime avant de qualifier une règle.
- **0.9-E · Tuning Advisor intégré.** Intégré en `1.0.0b1.dev5`. [Recette T21–T26](../qualification.md#tuning-advisor-intégré). Plan commun au bureau et à la CLI, cinq statuts, dédoublonnage sur les paramètres résolus, prérequis par axe, essai statique et fiches. Le tableau de bord ouvre le premier contrôle. Aucune direction qualifiée. Les empreintes de curseurs absentes du journal ne sont pas inférées.

**Démonstration.** Un pilote part du tableau de bord, retrouve un rebond, inspecte un témoin puis compare ses deux vols, sans changer de logiciel ni accéder à Internet. Il explique pourquoi un pic mécanique bloque un conseil d’amortissement, ouvre les preuves et vérifie une autre modification sur un second vol.

**Sortie · F01–F21, T01–T28.** Aucun résultat périmé après changement de contexte. Les mesures non qualifiées restent identifiées. Chaque écart de performance ou de compatibilité est corrigé ou inscrit comme limite avec responsable et décision de livraison.

### 1.0 · Première version publique

**Objectif.** Livrer une application reproductible dont les limites sont vérifiables.

**Avancement 1.0.0rc2 · étape 1 en cours.** La [recette automatisée](../qualification.md#recette-linux-de-la-100rc2) passe sur Linux x64 isolé, à froid et après redémarrage, avec et sans migration depuis la 0.9-E. Il reste à répéter le parcours sur un poste graphique vierge. Le démarrage sous Wine ne qualifie pas Windows. La décision de publication reste ouverte.

#### Lots à réaliser avant la prochaine candidate

La RC1 reste la référence des contrôles exploratoires. Son moteur ne produit aucune plage. Les lots suivants conditionnent la livraison de la V1.

| Lot | Développement et critère de sortie |
|---|---|
| 1.0-A · PID et feedforward | Contrat de fourchette, tableau Qt et rapport JSON. Examiner P, I, D, D Max et feedforward par axe. Qualifier les bornes sur des changements isolés, en contrôlant suivi, rebonds, bruit D et marge moteur. |
| 1.0-B · Filtrage | Calculer les plages en Hz des LPF gyro et D compatibles, ouvrir une variante dans F20. Examiner RPM et Dynamic Notch avec pics persistants et télémétrie. Tester les refus quand la cadence ou le modèle manque. |
| 1.0-C · Autres réglages | Examiner TPA, Anti-Gravity, I-Term Relax, Dynamic Idle et radio. Vérifier les régimes requis, les unités du firmware et les limites de qualification par paramètre. |
| 1.0-D · Synthèse et validation | Résoudre les conflits entre axes, gains et curseurs. Figer plages et écarts dans F21, comparer le réglage réel de B et les effets secondaires. Rejouer T21–T26 avec cas positifs et refus, puis reconstruire la candidate. |

**1.0-A en cours · `1.0.0rc2.dev1`.** Le contrat des fourchettes et les vues Qt et JSON sont intégrés. La [recette des neuf journaux](../qualification.md#pid-et-feedforward-10-a) ne trouve aucun changement de gain isolé. Le critère de qualification indépendante reste ouvert. Aucune recommandation numérique réelle n’est activée.

**1.0-B en cours · `1.0.0rc2.dev2`.** Le calcul de plages théoriques, l’ouverture d’une variante F20 et la confrontation des pistes aux réglages RPM et Dynamic Notch sont intégrés. [Recette sur les neuf journaux](../qualification.md#filtres-et-rpm-10-b). Les journaux récents sont décimés. La validation sur entrées à pleine cadence et la qualification indépendante restent ouvertes.

**1.0-C en cours · `1.0.0rc2.dev3`.** [Recette sur neuf journaux](../qualification.md#gaz-i-et-radio-10-c). Les contrôles des gaz, de I, des régimes moteurs et de la radio sont intégrés dans Qt et dans le rapport JSON. La simulation TPA chiffre un objectif saisi. Aucune modification n’est qualifiée sur des vols indépendants.

**1.0-D · `1.0.0rc2` reconstruite pour les essais.** La synthèse, la résolution des conflits et la comparaison des plages de gain figées sont intégrées. [Recette T21–T26](../qualification.md#synthèse-et-validation-10-d). Restent à qualifier les plages sur des changements isolés indépendants et les installations natives. Les curseurs sans portée connue restent indisponibles.

#### Recette de publication

1. Installer la RC sur poste Linux vierge sans environnement Python ou Node préinstallé. Tester hors ligne l’import, le calcul, l’export, la fermeture et la migration depuis la bêta.
2. Rejouer toute la recette, l’évaluation indépendante et la comparaison de décodeurs. Vérifier la matrice des firmwares et des champs pris en charge, les formats dégradés et les limites scientifiques.
3. Vérifier licences et provenance des composants redistribués, absence de journaux personnels dans le paquet, intégrité des originaux et purge du cache. Documenter sauvegarde et restauration avant migration.
4. Produire paquet, empreintes, notes de version, guide de démarrage et procédure de signalement reproductible sans partage automatique des logs.
5. Rejouer les cas de référence par règle sur le paquet installé. Publier la matrice des contrôles, directions et plages qualifiés par firmware. Exiger au minimum un cas de modification chiffrée validé indépendamment dans chacun des lots A, B et C. Vérifier que les règles non qualifiées s’abstiennent et qu’aucune action ne peut écrire sur la carte.

**Décision de publication.** Les neuf espaces et les quatre parcours sont disponibles, T01 à T28 ont un résultat consigné, les tests bloquants passent et les limites restantes sont visibles. Bloquer la publication pour corruption de données, mauvaise unité silencieuse, mélange CHIRP/vol libre, diagnostic sans preuve présenté comme certain, conseil contradictoire ou hors contexte, fourchette non justifiée ou incohérente avec le firmware, perte de l’état de référence A, ou échec d’un parcours principal sur cible annoncée. Qualifier Windows séparément avant d’en annoncer le support.

## 4. Traçabilité et éléments à préparer

| Fonction du cahier | Première livraison | Complétée ou intégrée | Recette principale |
|---|---|---|---|
| F01 Import | 0.1 | 0.2 | T01 |
| F02 Capacités | 0.1 | 0.9 | T02 |
| F03 Chronologie | 0.1 | 0.6 | T03 |
| F04 Mouvements | 0.6 | 0.6 | T04 |
| F05 Inspection | 0.2 | 0.6 | T05 |
| F06 Mesures d’arrêt | 0.6 | 0.7 | T05 |
| F07 Témoins | 0.7 | 0.8 | T06, T07 |
| F08 Couverture et annotations | 0.3 | 0.9 | T07, T08 |
| F09 Analyse scientifique | 0.3 | 0.5 | T09 |
| F10 Explorateur et CSV | 0.2 | 0.4 | T11 |
| F11 Suivi PID | 0.3 | 0.5 | T12, T27–T28 |
| F12 Filtres et bruit | 0.4 | 0.4 | T13, T14 |
| F13 CHIRP et vol libre | 0.5 | 0.5 | T15, T27–T28 |
| F14 Diagnostics | 0.6 | 0.7 | T16 |
| F15 Multivol | 0.8 | 0.8 | T17 |
| F16 Profils | 0.8 | 0.8 | T18 |
| F17 Tableau de bord | 0.9 | 0.9 | T19 |
| F18 Conseils et fourchettes | 0.6 | 1.0 | T21, T22, T26 |
| F19 Priorités et conflits | 0.6 | 0.9 | T22, T23 |
| F20 Essai statique | 0.4 | 0.9 | T24 |
| F21 Vérification avant/après | 0.8 | 0.9 | T25, T26 |
| Parcours transversaux | 0.2 | 1.0 | T10, T20 |

### Risques qui peuvent modifier l’ordre ou la portée

| Déclencheur | Décision proposée |
|---|---|
| Écarts entre décodeurs sur une famille de firmware | Isoler la famille concernée et conserver la lecture dégradée. Réestimer avant d’écrire un nouveau décodeur |
| Peu de vols avec feedforward actif ou données eRPM absentes | Continuer sur signaux synthétiques et appareils qualifiés. Suspendre les conclusions générales jusqu’à obtention de vols indépendants |
| Trop peu de témoins | Maintenir l’inspection manuelle et afficher les critères bloquants. Ne pas desserrer silencieusement les seuils |
| Modèle de filtre inconnu | Afficher les paramètres observés et la mesure de chaîne disponible. Désactiver la théorie par étage |
| Performance insuffisante sur quatre sessions | Traiter les sessions successivement et réutiliser les résumés. Préserver la résolution des calculs et du CSV |
| Recommandations incompatibles ou règle non validée | Bloquer les directions concernées, afficher la vérification à effectuer et les conditions de réévaluation |
| Modification non vérifiable ou changements multiples | Conserver la comparaison descriptive et suspendre toute attribution au réglage |
| Validation humaine insuffisante | Maintenir les événements comme candidats et retirer toute formulation de certitude non étayée |

## 5. Après la 1.0

**1.1 · Comparaisons répétées et extension des fourchettes.** Étendre la qualification à de nouveaux réglages et contextes de vol. Commencer par les gestes appariés sans réutilisation et les répétitions à configuration inchangée. Évaluer les intervalles par vol indépendant et les seuils d’effet utile avant tout classement par objectif. Ajouter historique des réglages, tendances, asymétries, propwash approfondi et rapport HTML. Prévoir DVR et vue 3D comme chantiers séparés. Une estimation de stabilité restera expérimentale jusqu’à validation de la voie feedforward et du point d’ouverture.

**2.x · Prédiction et optimisation.** Modèles dynamiques, rejeu, transfert de comportement, diagnostic de dérive, figures complexes et cartographie. Condition préalable à l’optimisation prédictive des gains : mesurer les erreurs de prédiction sur des vols tenus à l’écart. Aucune écriture de paramètres dans la V1.
