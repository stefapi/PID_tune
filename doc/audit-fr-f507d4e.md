# Vérification du français de PID Tune

La référence est le commit `f507d4e` (1.1.0.dev26), extrait avec `git archive`. La comparaison porte sur les écrans Qt de la version multilingue en français. Elle ne prend pas comme référence une traduction intermédiaire.

## Résultat

Les 2 332 couples composant et texte relevés dans la version native ont tous été retrouvés après correction. Le relevé regroupe les textes identiques au sein de chaque type de composant. Un même texte peut donc compter dans plusieurs composants. Les cinq noms de langues appartiennent au nouveau menu. Le bouton de sélection de la langue n’existait pas dans la référence.

| Emplacement | Texte rétabli |
| --- | --- |
| Tableau de bord expert | Diagnostics |
| Onglet expert | Diagnostics |
| Tableau des gains PID | 1er essai |
| Aide Low TPA | Si le mode permanent est coupé, le Low TPA peut déjà être inactif après le premier franchissement. Simulation conditionnelle sur la branche basse active. |
| Infobulle des fenêtres eRPM | Fenêtres entières requises. Gaz entre 0 et 100 %, eRPM strictement positifs et au plus 1 200 000. Les fenêtres successives se recouvrent de moitié. |

Le parcours guidé conserve « Diagnostic » au singulier. Les libellés de navigation vérifiés sont les suivants.

- Mode guidé — Vue générale, Diagnostic, Réglages, Avant / Après.
- Mode expert — Tableau de bord, Courbes, Suivi PID, Filtres et bruit, Événements, Diagnostics, Segments, Réglages, Signaux, Avant / Après.

## Méthode et limites

- Comparaison des chaînes par fonction dans les 65 modules Python de l’interface de référence, en remplaçant les appels de traduction par les entrées de `fr.json`. Les textes assemblés, notamment les pluriels et les en-têtes de session, ont fait l’objet d’un contrôle complémentaire.
- Exécution hors écran des mêmes 116 tests de bureau de la référence sur chaque version, avec le corpus activé. Les 116 réussissent des deux côtés. Les tests utilisent des liens temporaires vers les deux journaux déplacés dans `data/blackbox`.
- Relevé automatisé sous Qt des textes de 77 types de composants communs, notamment les boutons, titres, actions, onglets, listes, infobulles et en-têtes de tableaux. Les identifiants aléatoires de huit caractères en fin de libellé ont été neutralisés. Les fenêtres ont été instanciées dans des bibliothèques temporaires.
- Parcours des deux modes avec les journaux `20250907_aosmini_00.bbl` et `20250918_aosmini_00.bbl`. Le rapport HTML exporté pour la session active est identique octet pour octet.
- Le contrôle porte sur les textes. Il ne garantit pas la disposition à chaque résolution, les dialogues natifs du système ni toutes les combinaisons de mesures et d’erreurs possibles. Trois assertions historiques hors interface attendent encore des erreurs françaises dans les scripts de qualification et de publication, qui les émettent désormais en anglais.

## Fenêtres de dialogue

Les 34 fenêtres concrètes ci-dessous ont été instanciées dans les deux versions. Les textes relevés concordent pour chacune. La classe de base commune `AnalysisDialog` ne constitue pas un écran distinct.

| Composant | Textes distincts relevés |
| --- | ---: |
| `advisor.AdvisorDialog` | 150 |
| `annotations.ReviewDialog` | 15 |
| `asymmetry.Asymmetry` | 45 |
| `chain.ChainDialog` | 12 |
| `checks.ChecksDialog` | 60 |
| `chirp.ChirpDialog` | 37 |
| `comparison.ComparisonDialog` | 26 |
| `configuration.ConfigurationDialog` | 46 |
| `contributions.ContributionsDialog` | 24 |
| `details.Coverage` | 15 |
| `evidence.EvidenceDialog` | 24 |
| `filtering.FilterDialog` | 23 |
| `flight_plan.FlightPlan` | 33 |
| `gesture_check.GestureCheck` | 24 |
| `gesture_overlay.GestureOverlay` | 35 |
| `guide.Guide` | 19 |
| `guided_header.GuidedHelp` | 16 |
| `maneuvers.ManeuverDialog` | 54 |
| `multiflight.MultiDialog` | 52 |
| `paired_stops.PairDialog` | 11 |
| `personal.Personal` | 37 |
| `profiles.Editor` | 18 |
| `profiles.ProfilesDialog` | 29 |
| `propwash.Propwash` | 84 |
| `regimes.RegimeDialog` | 46 |
| `repeatability.Balance` | 63 |
| `response.ResponseDialog` | 156 |
| `setting_history.SettingHistory` | 25 |
| `stop_response.ResponseDialog` | 46 |
| `trends.Trends` | 20 |
| `trial.TrialDialog` | 27 |
| `views.ChannelDialog` | 96 |
| `witnesses.DistanceDialog` | 7 |
| `witnesses.WitnessDialog` | 28 |

## Tests de non-régression

Pour vérifier les cinq corrections et les catalogues, exécuter `pytest -q tests/test_french_desktop.py tests/test_i18n.py` dans l’environnement de bureau. Ce contrôle ciblé est indépendant de l’historique Git.
