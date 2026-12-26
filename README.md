# pid_tune

Le jalon 0.1 de la refonte importe des journaux Blackbox Betaflight en ligne de commande. Orangebox décode les vols localement. Le rapport JSON détaille les sessions, les champs disponibles, la cadence, les lacunes temporelles et les balayages CHIRP détectés. Les conseils de réglage restent désactivés à ce stade.

## Lancer l’analyse

Installer [uv](https://docs.astral.sh/uv/), puis exécuter depuis la racine du dépôt sous Bash.

```bash
./run.sh
./run.sh data/blackbox/chirp/8.bbl > rapport.json
./run.sh data/blackbox/chirp/*.bbl good_tune.BBL stock_tune.BFL > corpus.json
```

Sans argument, le script affiche l’aide. Au premier lancement, uv prépare CPython 3.14 et les dépendances fixées dans [uv.lock](uv.lock). Les chemins relatifs sont résolus depuis le répertoire d’appel. La sortie standard contient le rapport, les journaux originaux restent intacts.

Pour analyser les vols classiques, lire `flight_segments` et `free_flight_ranges` dans chaque session décodée. Chaque plage commence à l’indice indiqué et s’arrête avant la borne de fin. Garder les plages séparées, même lorsqu’elles se touchent. La [qualification du lot 0.1-A](doc/qualification.md#segmentation-des-vols) détaille les exclusions et les contrôles sur les neuf journaux.

Pour consulter les réglages, ouvrir `parameters`. Les contributions réellement enregistrées par axe figurent dans `capabilities.axes`. Le [lot 0.1-B](doc/qualification.md#réglages-et-capacités-par-axe) explique les unités, les conversions moteur et les motifs de blocage.

Pour suivre un lot, utiliser `./run.sh --progress data/blackbox/chirp/*.bbl > rapport.json`. La progression apparaît sur la sortie d’erreur. Pendant l’import, Ctrl+C conserve le rapport partiel. Relancer la même commande réutilise les sessions déjà publiées. Voir [import par lot et reprise](doc/qualification.md#import-par-lot-et-reprise).

Le cache des sessions se trouve dans `~/.cache/pid-tune-core`. L’option `--cache DOSSIER` permet de le déplacer. Pour comparer le décodage à un exécutable de confiance `blackbox_decode`, ajouter `--audit` ou `--quick`. L’import ordinaire fonctionne sans cet exécutable.

La commande installée est `pid-tune`. Depuis la racine, `uv run --locked pid-tune --help` et `uv run --locked python -m pid_tune --help` exposent la même interface.

## Organisation

Le paquet [src/pid_tune](src/pid_tune/) contient le point d’entrée `cli.py` et l’orchestration des imports dans `importer.py`.

| Répertoire | Responsabilité |
|---|---|
| [blackbox](src/pid_tune/blackbox/) | En-têtes, paramètres, décodeur Orangebox, unités et audit facultatif |
| [analysis](src/pid_tune/analysis/) | Mesures et segmentation temporelle par blocs |
| [storage](src/pid_tune/storage/) | Index SQLite, cache de sessions et lecture/écriture Arrow |
| [tests](tests/) | Tests, corpus et empreintes de contrôle |
| [scripts](scripts/) | Mesure reproductible des performances |

## Repères

- [Noyau, tests et qualification d’Orangebox](doc/qualification.md)
- [Spécifications fonctionnelles](doc/v1/specifications-fonctionnelles.md), [architecture](doc/v1/architecture-technique.md) et [plan de développement](doc/v1/plan-developpement.md)
- [Provenance des vols CHIRP](doc/vols_chirp.md) et [étude des vols classiques](doc/autotune-sans-chirp.md)
- [Contribution](CONTRIBUTING.md) et [licence](LICENSE)

Les sources graphiques historiques et le notebook sont isolés dans [research/](research/). Ils restent disponibles comme références et ne sont pas inclus dans le paquet installé.

Stéphane Apiou
