# PID Tune 1.0.0rc2.dev1 · Essai du lot 1.0-A

Cette version de développement ajoute le tableau **PID et feedforward**. Ouvrir un journal et choisir **Alt+7**. Sélectionner un axe puis un gain. La colonne de droite donne la mesure observée. La liste sous le tableau donne les mesures associées et les effectifs. **Voir les trames** ouvre une fenêtre représentative. **Voir le contrôle** ouvre le premier prérequis disponible.

Une case vide dans la colonne Plage indique une abstention. Le corpus de développement ne contient aucune variation isolée permettant de valider une fourchette. Le fichier `gains-10a.csv` récapitule les décisions sur les journaux du dépôt. Les valeurs d’essai synthétiques des tests ne sont pas distribuées comme conseils.

## Installation isolée

Vérifier la somme SHA-256 de l’archive, l’extraire intégralement, puis lancer `PIDTune` sous Linux x64 ou `PIDTune.exe` sous Windows x64. Python, Qt et le décodeur sont embarqués. Le poste doit fournir les bibliothèques système et un répertoire temporaire accessible en écriture et exécution. La somme vérifie l’intégrité du transfert, sans authentifier l’éditeur.

Pour un premier essai sans toucher à la bibliothèque courante, choisir un dossier neuf avec `--cache`.

```bash
./PIDTune --cache "$HOME/pid-tune-essai-rc1"
```

Sous Windows, depuis PowerShell dans le dossier extrait, utiliser `./PIDTune.exe --cache "$HOME\pid-tune-essai-rc1"`.

## Passer de la bêta à la version de développement

1. Fermer toutes les instances de PID Tune. Identifier le cache de la bêta. Sans option, il se trouve dans `.cache/pid-tune-core` sous le dossier personnel, y compris sous Windows.
2. Copier tout le dossier fermé vers une sauvegarde privée. Conserver les journaux BBL et BFL originaux séparément. Prévoir de la place pour les fichiers Arrow de la nouvelle version. Ne pas mélanger les fichiers de deux sauvegardes.
3. Travailler sur une deuxième copie passée à `--cache`. Ouvrir les journaux originaux. La première ouverture redécode les sessions pour la version de développement. Les réglages locaux restent liés au contenu du fichier et à la session.
4. Retrouver les drones, modèles, notes, curseurs et fiches avant/après. Redémarrer avec le même chemin. Si une référence est signalée obsolète, consulter sa révision avant de la réévaluer.
5. Pour revenir à la bêta, fermer la version de développement, restaurer la sauvegarde complète dans un autre dossier vide et relancer la bêta avec ce chemin. Ne pas supprimer la bibliothèque d’origine pendant la recette.

## Utilisation

Déposer les fichiers dans la fenêtre. **F1** ouvre les accès, **F2** les quatre parcours et **Alt+7** le Tuning Advisor. Les exemples AOS Mini sont dans le dépôt, séparément des paquets. Dans Courbes, le début est relatif à la session en secondes et la durée en millisecondes. Le CSV conserve les temps natifs et relatifs en microsecondes.

Les contrôles sont exploratoires. Aucune direction ni valeur de réglage n’est qualifiée. Une piste moteur ou un rebond ne démontre pas une cause. L’application n’écrit pas de réglage sur la carte. La validation indépendante et les essais pilotes restent à réaliser. Le test sous Wine ne qualifie pas Windows natif.

Pour signaler un problème, relever la version, le système, le firmware, l’axe, le numéro de session, l’instant, les étapes et l’écart observé. Vérifier les données personnelles avant tout partage. Aucun envoi automatique de journaux.
