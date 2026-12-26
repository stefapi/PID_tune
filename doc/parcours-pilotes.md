# Essais pilotes hors ligne · 0.9-C

**État de la campagne** — Aucun essai humain consigné. Les résultats des tests Qt et les mesures de performance du logiciel sont distincts des observations de pilotes. La recette T20 reste ouverte.

## Préparer le poste

Prévoir un observateur et un pilote. Recueillir leur accord pour conserver les observations. Utiliser une bibliothèque de test vierge par pilote. L’exemple ci-dessous lance le binaire Linux depuis la racine du dépôt. Sous Windows, utiliser `dist\PIDTune.exe` et un chemin local libre après `--cache`.

```bash
dist/PIDTune --cache build/essai-01
```

Couper le réseau. Ouvrir **Guide et exemples** avec **F2**. Le bouton d’exemple remplace le lot courant par les deux journaux suivants. Si le binaire ne trouve pas les exemples, sélectionner le répertoire [data/blackbox/chirp](../data/blackbox/chirp). Les journaux sont distribués séparément de l’exécutable.

- A · [20250907_aosmini_00.bbl](../data/blackbox/chirp/20250907_aosmini_00.bbl)
- B · [20250918_aosmini_00.bbl](../data/blackbox/chirp/20250918_aosmini_00.bbl)

L’association au même profil est une hypothèse d’exercice. Elle ne certifie pas l’identité physique de la machine. Ne modifier aucun réglage de vol. Consigner séparément les difficultés rencontrées à l’import. Pour les essais chronométrés, attendre le tableau de bord de A et partir du même écran pour chaque parcours. Utiliser les mêmes données sans exclusions. En cas de redémarrage, rouvrir le même cache.

## Observer un parcours

1. Choisir le parcours avec **F2**. Lire la consigne au pilote. Éviter de montrer les solutions ou de nommer la commande attendue. Alterner l’ordre des tâches entre pilotes pour repérer les effets d’apprentissage.
2. Cliquer sur **Chronométrer** dès que le pilote a compris la tâche. Le guide se masque. L’observateur appuie sur **F8** quand le pilote désigne pour la première fois la preuve indiquée dans la grille. Le temps inclut la navigation et les calculs. La touche fonctionne aussi dans les dialogues Qt de l’application.
3. En cas de blocage, fermer le dialogue, revenir avec **F2**, puis choisir **Sans preuve**. Consigner l’endroit du blocage. Si le pilote demande une aide, ouvrir le pas-à-pas et préciser l’aide fournie. Le logiciel marque la consultation du guide pour ce parcours jusqu’à la fermeture de l’application. Signaler toute aide orale dans la note.
4. Laisser terminer les actions restantes, puis demander « Que montre cette mesure et quelle conclusion reste impossible ? ». Fermer les dialogues et rouvrir **F2** si nécessaire. Classer l’interprétation et décrire la preuve montrée, les erreurs, hésitations, éventuels détours et actions inachevées. Une mauvaise preuve signalée doit être décrite comme telle. Le chronomètre ne vérifie pas le contenu affiché.
5. Choisir **Enregistrer localement**. Le bouton **Effacer le relevé** abandonne le brouillon. Fermer l’application abandonne également un relevé non enregistré. Recommencer pour chaque parcours.

## Grille réservée à l’observateur

| Parcours | Déclenchement de F8 | Vérification à terminer | Confusion à relever |
|---|---|---|---|
| 1 · Rebond | Arrêt source retrouvé dans Courbes après examen du témoin | Montrer la consigne et le gyro au retour au neutre, lire l’instant et la trame | Attribuer une nouvelle commande à un rebond ou déduire un PID à modifier |
| 2 · Bruit | Piste H1 montrée sur la carte du moteur 1 | Retrouver la fenêtre source et le LPF 2 gyro, distinguer Hz mécaniques et télémétrie électrique | Conclure à une panne sur la seule piste ou lire du gris comme zéro |
| 3 · Comparaison | Spectres de A et B affichés sur un axe et des classes de gaz communes | Vérifier les réglages, les limites des réponses et le CSV d’une plage sélectionnée | Prendre le CSV du vol actif pour une moyenne multivol |
| 4 · Conseil | Cible et contrepartie de B montrées face à A figé | Vérifier la preuve Advisor, les blocages, les trames et la valeur de P | Attribuer l’écart à une modification de P alors que P vaut 33 sur les deux vols |

Les repères numériques du guide correspondent aux [arrêts en roulis](qualification.md#tableau-de-bord), aux [cartes de régime](qualification.md#cartes-de-régime-et-pics-persistants), aux [écarts de réglages](qualification.md#comparaison-des-réglages) et aux [fiches avant/après](qualification.md#fiches-avantaprès). Le temps relevé mesure l’accès à une preuve, pas l’achèvement de la tâche.

## Terminer T20

Créer une note sur un événement et enregistrer un modèle de courbes. Fermer, relancer hors ligne et réimporter les mêmes journaux. Retrouver le profil, le modèle, la note, les curseurs et la fiche A. Vérifier l’intégrité des deux originaux en comparant leurs empreintes avant et après. Consigner les écarts de restauration et la plateforme dans le compte rendu. Ne déclarer aucun parcours validé sur la seule base du temps d’accès.

## Exploiter les relevés

Chaque enregistrement produit un fichier JSON distinct sous `pilot-tests/` dans le cache choisi. Aucun nom de pilote ni chemin de journal n’est collecté automatiquement. Les notes sont en clair. Ne pas y saisir de données personnelles. Supprimer le dossier d’essai après exploitation selon l’accord donné. Les fichiers restent locaux.

```bash
.venv/bin/python scripts/summarize_pilots.py build/essai-01/pilot-tests
```

Pour une synthèse de groupe, réunir uniquement les JSON d’essais autorisés dans un dossier distinct, une copie par essai. La synthèse sépare version, système, parcours et consultation du guide. Elle compte les tentatives, les absences de preuve, les interprétations correctes, erronées et incertaines. La médiane en millisecondes porte sur les preuves signalées, y compris en cas d’erreur d’interprétation. Sans preuve, la médiane est nulle au sens JSON (`null`). Vérifier le nombre de fichiers écartés (`skipped`). Relire les notes localement pour comprendre les erreurs. Les effectifs comptent des essais, pas des personnes distinctes.
