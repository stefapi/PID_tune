# PID Tune · Bêta de test 0.9-E

Version 1.0.0b1.dev5 · Application de bureau hors ligne · Linux ou Windows x64

## Premier lancement

1. Vérifier la somme SHA-256 de l’archive avec le fichier voisin, puis extraire tout le dossier. Les sommes contrôlent l’intégrité du transfert. Elles ne constituent pas une signature de l’éditeur.
2. Lancer `PIDTune` sous Linux ou `PIDTune.exe` sous Windows. Python et Qt sont embarqués. Pour isoler les essais des profils existants, démarrer avec `--cache` suivi du chemin d’un dossier de test.
3. Déposer un fichier Blackbox BBL ou BFL. Attendre la fin de l’import puis choisir une session. **F1** ouvre les accès, **F2** le guide, **Alt+1** le tableau de bord. Pour les exemples, sélectionner le dossier `data/blackbox/chirp` du dépôt contenant les deux AOS Mini, vols 00 du 7 et du 18 septembre 2025. Les vols sont externes au paquet.
4. Cliquer sur une mesure pour retrouver ses preuves. **Alt+←** revient au précédent onglet. Dans Courbes, le début est relatif à la première trame, en secondes. La durée est en millisecondes. Le CSV conserve aussi le temps natif en microsecondes.

## Tuning Advisor

**Alt+7** ouvre le plan des vérifications. Depuis Courbes, l’axe et le cadrage actif servent de point de départ. Le calcul conserve uniquement l’Acro libre. Depuis le tableau de bord, ouvrir une cellule Advisor pour examiner une session entière.

**Prérequis et liens** retrouve un contrôle bloquant, une piste mécanique ou la première fenêtre du D si elle existe. Masquer un contrôle conserve son effet sur les autres cartes. **Essai statique** ouvre le LPF 2 gyro modélisable sur la preuve choisie. Revenir à la session entière pour **Avant/après…**.

## Limites de cette bêta

Les arrêts, rebonds et pistes mécaniques sont des candidats. L’Advisor propose des contrôles à examiner. Aucune direction ni valeur de réglage n’est qualifiée. Les changements observés entre deux vols ne suffisent pas à établir une cause. L’application n’écrit aucun réglage sur la carte.

La campagne pilote et la qualification sur machine indépendante restent ouvertes. Le test sous Wine ne couvre pas les pilotes graphiques Windows natifs. Le cache local conserve les imports, profils et annotations. Les relevés facultatifs du guide contiennent les notes saisies en clair. Aucun envoi automatique.

## Reproduire un problème

Noter la version, le système, la session, l’axe, le temps relatif, les étapes, l’effet observé et le résultat attendu. Vérifier la présence de données personnelles avant de partager un extrait ou une capture. Conserver les originaux.

Le manifeste donne les empreintes des fichiers. Le gel des candidats identifie les sources et le corpus de développement. Dans `beta-coverage.csv`, les effectifs comptent des événements, des cartes de diagnostic ou des évaluations Advisor selon la source. `NA` signifie qu’il manque une référence indépendante pour estimer la précision, le rappel et leurs intervalles.
