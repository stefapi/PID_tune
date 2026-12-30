# Vérification de l’interface dans les onze langues

L’audit couvre l’anglais, le français, l’allemand, l’espagnol, le portugais du Brésil, le russe, le polonais, l’italien, le chinois simplifié, le japonais et le coréen.

## Couverture

Les contrôles ont été réalisés sous Linux avec PySide6, le style Fusion et le rendu hors écran. Chaque langue a été chargée dans un processus distinct pour que les textes traduits à l’import des modules soient réinitialisés.

| Surface | Contrôle |
| --- | --- |
| Accueil, 4 vues guidées et 10 vues expertes | 495 rendus au total, à 1 024 × 720, 1 280 × 800 et 1 440 × 940 |
| 34 types de dialogues de l’application | Ouverture et capture de l’état initial dans les 11 langues, avec des scénarios réels et synthétiques |
| Aide contextuelle | Nouvelle mesure après correction pour l’accueil et les 4 vues guidées, soit 55 cas |
| Rapport pilote | Génération de 11 fichiers HTML et vérification de la langue déclarée |

Les vues principales ont été parcourues avec les journaux
`data/blackbox/chirp/20250907_aosmini_00.bbl` et
`data/blackbox/chirp/20250918_aosmini_00.bbl`, après calcul des résultats du conseiller.

## Corrections et vérifications

- Les groupes de commandes peuvent passer sur deux lignes. Les en-têtes de tableaux tiennent compte de la police et du texte traduit. Si la place manque, le tableau peut défiler horizontalement.
- L’aide guidée mesure le texte après application du style Qt pour conserver la dernière ligne.
- Les corrections linguistiques portent notamment sur les axes et les gaz en russe, l’export du rapport en espagnol et la distinction entre une erreur d’importation et une erreur de suivi.
- Les filtres de fichiers russe, polonais et chinois conservent les motifs Blackbox. Les tests comparent également les unités, les raccourcis et les options de commande avec la source anglaise.

Le dernier passage sur les 495 rendus et les 55 aides n’a détecté aucun débordement dans les contrôles mesurés. Ces mesures portent sur les libellés, boutons, onglets, listes et en-têtes. Elles ne couvrent pas tous les tracés, les états intermédiaires, les fenêtres natives Windows ou les variations de police et de mise à l’échelle. La revue des traductions cible les erreurs repérées et ne constitue pas une relecture intégrale par des locuteurs natifs.

## Tests de non-régression

Les tests conservés dans le dépôt rejouent un sous-ensemble de l’audit. Ils vérifient les catalogues, le français de référence, l’ouverture des vues dans chaque langue et les dimensions de contrôles sensibles dans l’aide et les événements.

```sh
.venv/bin/pytest -q tests/test_i18n.py tests/test_french_desktop.py tests/test_desktop_locales.py
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_desktop.py
```
