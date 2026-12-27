# PID Tune 1.0.0rc2 · Candidate de test

## Synthèse et essai avant/après

Ouvrir **Alt+7 → Synthèse**. Double-cliquer sur un contrôle pour retrouver ses preuves. La synthèse conserve tous les axes et les prérequis, même masqués. Les plages théoriques des simulateurs sont consultables dans leurs onglets.

**Figer la plage A/B…** dans **PID et feedforward** exige une session entière et une plage validée. Ce bouton reste désactivé sur le corpus actuel. Le suivi compare le gain enregistré sur B avec les bornes, la variation et les tolérances enregistrées sur A. Un effet secondaire défavorable reste visible même si la cible est atteinte. Une fiche antérieure peut être relue. Réévaluer A pour utiliser la nouvelle méthode.

## Examiner les gaz, le terme I et la radio

Ouvrir **Alt+7 → Gaz, I et radio**. Choisir la session entière ou la sélection de Courbes. Le calcul conserve uniquement les segments Acro libres. L’axe filtre les contrôles à l’écran. Le Dynamic Idle concerne tous les moteurs.

- **TPA et Low TPA** affichent le niveau RMS de D sous et au-dessus du seuil enregistré. Choisir les gaz théoriques, l’atténuation souhaitée et la tolérance en points pour obtenir les taux entiers compatibles avec la branche classique. La simulation suppose la branche active. Elle ne modifie aucun réglage.
- **Anti-Gravity** montre les variations du terme I sur les montées et baisses de gaz. **I-Term Relax** les mesure sur les attaques de consigne. Les deux contrôles indiquent les axes concernés.
- **Dynamic Idle** compare la consigne au régime du moteur le plus lent à très bas gaz. Vérifier les pôles utilisés et la télémétrie avant toute interprétation.
- **Radio et lissage** distingue les coupures actives, les réglages enregistrés et les intervalles entre changements de commande.

Sous le tableau, choisir une mesure puis **Voir les trames**. Le nombre indiqué correspond aux intervalles retenus pour le D, aux gestes pour I, aux passages à bas gaz pour le percentile moteur, aux trames pour la part sous la cible, aux intervalles RC pour le P95 et aux paires de trames pour l’erreur RMS. Le fichier `advanced-10c.csv` reprend ces observations. Aucune proposition en vol n’est encore qualifiée.

## Simuler un filtre sur un pic observé

1. Ouvrir le journal, puis **Alt+7 → Filtres et RPM**. Sélectionner un axe et une piste persistante dans le tableau du bas. **Voir les trames** ouvre une fenêtre représentative du pic.
2. Choisir un LPF statique dans le tableau du haut. Les coupures sont communes aux axes. Le modèle garde le type du filtre. La plage initiale montre les variantes entières qui respectent les deux limites d’essai, modifiables en haut de la fenêtre.
3. Choisir **Atténuer le pic sélectionné de** et une valeur en dB pour chercher une baisse de coupure. Choisir **Réduire le retard à 0 Hz de** et une durée en ms pour chercher une hausse. « Aucun cran » signifie qu’aucune variante entière ne satisfait les deux contraintes.
4. Ajuster la coupure dans la plage puis ouvrir **Simuler la variante…**. Les courbes comparent uniquement cet étage. Si le signal d’entrée et sa cadence sont compatibles, le rejeu porte sur le plus long segment Acro de la sélection.

Les limites initiales de 0,10 ms de retard supplémentaire à basse fréquence et de 0,50 dB de perte maximale d’atténuation servent à explorer le modèle. Elles ne constituent pas une recommandation pour le drone. Un pic dans la plage d’un notch ne prouve ni son suivi effectif ni sa suppression. Le fichier `filters-10b.csv` consigne les résultats avec les limites initiales.

## Examiner les gains

Cette candidate de test ajoute le tableau **PID et feedforward**. Ouvrir un journal et choisir **Alt+7**. Sélectionner un axe puis un gain. La colonne de droite donne la mesure observée. La liste sous le tableau donne les mesures associées et les effectifs. **Voir les trames** ouvre une fenêtre représentative. **Voir le contrôle** ouvre le premier prérequis disponible.

Une case vide dans la colonne Plage indique une abstention. Le corpus de développement ne contient aucune variation isolée permettant de valider une fourchette. Le fichier `gains-10a.csv` récapitule les décisions sur les journaux du dépôt. Les valeurs d’essai synthétiques des tests ne sont pas distribuées comme conseils.

## Installation isolée

Vérifier la somme SHA-256 de l’archive, l’extraire intégralement, puis lancer `PIDTune` sous Linux x64 ou `PIDTune.exe` sous Windows x64. Python, Qt et le décodeur sont embarqués. Le poste doit fournir les bibliothèques système et un répertoire temporaire accessible en écriture et exécution. La somme vérifie l’intégrité du transfert, sans authentifier l’éditeur.

Pour un premier essai sans toucher à la bibliothèque courante, choisir un dossier neuf avec `--cache`.

```bash
./PIDTune --cache "$HOME/pid-tune-essai-rc1"
```

Sous Windows, depuis PowerShell dans le dossier extrait, utiliser `./PIDTune.exe --cache "$HOME\pid-tune-essai-rc1"`.

## Passer de la bêta à la candidate de test

1. Fermer toutes les instances de PID Tune. Identifier le cache de la bêta. Sans option, il se trouve dans `.cache/pid-tune-core` sous le dossier personnel, y compris sous Windows.
2. Copier tout le dossier fermé vers une sauvegarde privée. Conserver les journaux BBL et BFL originaux séparément. Prévoir de la place pour les fichiers Arrow de la nouvelle version. Ne pas mélanger les fichiers de deux sauvegardes.
3. Travailler sur une deuxième copie passée à `--cache`. Ouvrir les journaux originaux. La première ouverture redécode les sessions pour la candidate de test. Les réglages locaux restent liés au contenu du fichier et à la session.
4. Retrouver les drones, modèles, notes, curseurs et fiches avant/après. Redémarrer avec le même chemin. Si une référence est signalée obsolète, consulter sa révision avant de la réévaluer.
5. Pour revenir à la bêta, fermer la candidate de test, restaurer la sauvegarde complète dans un autre dossier vide et relancer la bêta avec ce chemin. Ne pas supprimer la bibliothèque d’origine pendant la recette.

## Utilisation

Déposer les fichiers dans la fenêtre. **F1** ouvre les accès, **F2** les quatre parcours et **Alt+7** le Tuning Advisor. Les exemples AOS Mini sont dans le dépôt, séparément des paquets. Dans Courbes, le début est relatif à la session en secondes et la durée en millisecondes. Le CSV conserve les temps natifs et relatifs en microsecondes.

Les contrôles sont exploratoires. Aucune direction ni valeur de réglage n’est qualifiée. Une piste moteur ou un rebond ne démontre pas une cause. L’application n’écrit pas de réglage sur la carte. La validation indépendante et les essais pilotes restent à réaliser. Le test sous Wine ne qualifie pas Windows natif.

Pour signaler un problème, relever la version, le système, le firmware, l’axe, le numéro de session, l’instant, les étapes et l’écart observé. Vérifier les données personnelles avant tout partage. Aucun envoi automatique de journaux.
