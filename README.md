# pid_tune

Le jalon 0.1 de la refonte importe des journaux Blackbox Betaflight en ligne de commande. Orangebox décode les vols localement. Le rapport JSON détaille les sessions, les champs disponibles, la cadence, les lacunes temporelles et les balayages CHIRP détectés. Les conseils de réglage restent désactivés à ce stade.

## Lancer l’analyse

Installer [uv](https://docs.astral.sh/uv/), puis exécuter depuis la racine du dépôt sous Bash.

```bash
./run.sh
./run.sh data/blackbox/chirp/8.bbl > rapport.json
./run.sh data/blackbox/chirp/*.bbl good_tune.BBL stock_tune.BFL > corpus.json
```

Sans argument, le script affiche l’aide. Au premier lancement, uv prépare Python 3.12 et les dépendances fixées dans [core/uv.lock](core/uv.lock). Les chemins relatifs sont résolus depuis le répertoire d’appel. La sortie standard contient le rapport, les journaux originaux restent intacts.

Le cache des sessions se trouve dans `~/.cache/pid-tune-core`. L’option `--cache DOSSIER` permet de le déplacer. Pour comparer le décodage à un exécutable de confiance `blackbox_decode`, ajouter `--audit` ou `--quick`. L’import ordinaire fonctionne sans cet exécutable.

## Repères

- [Noyau, tests et qualification d’Orangebox](core/README.md)
- [Spécifications fonctionnelles](doc/v1/specifications-fonctionnelles.md), [architecture](doc/v1/architecture-technique.md) et [plan de développement](doc/v1/plan-developpement.md)
- [Provenance des vols CHIRP](doc/vols_chirp.md) et [étude des vols classiques](doc/autotune-sans-chirp.md)
- [Contribution](CONTRIBUTING.md) et [licence](LICENSE)

L’ancienne interface graphique reste accessible séparément par `python start.py` dans son environnement historique. Ses calculs servent de références pendant la migration.

Stéphane Apiou
