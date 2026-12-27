# V21 expérimentale — quatre moteurs et optimisation conjointe des trois axes

[Modèle](../scripts/quad.py) · [Banc](../scripts/study_quad.py) · [Tests](../tests/test_quad.py) · [V20](windup.md) · [Modèle physique V22](physical.md)

**Décision.** Retenir les mesures sur les régimes, l’Anti-Gravity et le TPA pour la recherche. L’optimisation conjointe ne surpasse pas le profil équilibré V20 sur les sept journaux. La relation entre les régimes et l’accélération reste trop incertaine pour transmettre ces choix au Tuning Advisor.

## Mesures sur les vols réels

Le banc utilise les plages de vol libre des sept fichiers de data/blackbox/chirp. Chaque fenêtre commune aux trois axes contient 1 024 points, avec horloge continue et quatre eRPM positives. Les contacts moteur sont acceptés. Les groupes de deux secondes modulo cinq 0 à 2 servent à identifier, le groupe 3 à sélectionner et le groupe 4 à tester. Les contrôles de reconstruction incluent les gestes calmes. Les comparaisons PID demandent un écart type de consigne d’au moins 5 °/s sur au moins un axe et ignorent les 100 premières ms du score. Les balayages CHIRP ne sont pas utilisés.

### Dynamique des moteurs

Chaque moteur suit un premier ordre à consigne d’équilibre affine en commande moteur. La recherche teste des constantes de temps de 2 à 160 ms par pas de 2 ms. Pour chaque constante, une régression ajuste pente et ordonnée sur des intervalles de 20 ms sans franchir les fenêtres. La pente doit être positive. L’estimation est conditionnée par les commandes enregistrées et le régime mesuré au début de chaque intervalle. Les constantes obtenues vont de 28 à 126 ms. La plage a été élargie après un premier passage où six estimations atteignaient la limite de 80 ms. Ce sont des constantes effectives incluant notamment la télémétrie.

[Erreurs RMS par moteur et par horizon](rotors.csv). Les médianes sur les 28 moteurs sont en unités Blackbox de 100 tours électriques par minute. La référence conserve la première mesure. Le modèle commun ajuste un seul jeu de paramètres aux quatre moteurs du journal.

| Horizon | Référence | Commun | Individuel | Individuel meilleur que commun |
|---|---:|---:|---:|---:|
| 10 ms | 33,51 | 21,69 | 20,47 | 20/28 |
| 20 ms | 57,64 | 32,21 | 30,64 | 18/28 |
| 50 ms | 122,69 | 53,77 | 52,79 | 19/28 |

Pour prédire l’accélération angulaire, le banc projette les carrés des régimes selon les signes du mixer identifiés sur chaque journal. La régression relie leur moyenne aux variations de vitesse angulaire sur 10 ms, avec un retard fixé à 2 ms et un terme dérivé supplémentaire en lacet si les coefficients sont positifs. Les signaux sont centrés par fenêtre. Avec les régimes **mesurés**, le R² médian de test vaut 0,352 en roulis, 0,147 en tangage et 0,104 en lacet. Ce diagnostic isole une faiblesse majeure, même avant d’introduire les erreurs de prédiction des moteurs.

### Contrôleur

Le calcul reprend les équations des révisions [9d3558c3f](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/flight/pid.c) et [db7df6e48](https://github.com/betaflight/betaflight/blob/db7df6e48/src/main/flight/pid.c), avec les coefficients de [la bêta](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/flight/pid_init.c) et de [l’alpha](https://github.com/betaflight/betaflight/blob/db7df6e48/src/main/flight/pid_init.c). Les canaux sont rejoués à la cadence du journal. Les paramètres proviennent des en-têtes.

- L’Anti-Gravity filtre en PT2 la dérivée absolue des gaz pondérée selon leur niveau et le sens de variation. Il renforce P près du centre et augmente Ki en roulis et tangage. La relaxation et le plafond du terme I sont conservés.
- Le TPA classique réduit D au-dessus du seuil configuré et P en mode PD. La phase de TPA bas avant le premier franchissement est supposée terminée.
- D-Max combine l’accélération filtrée à 85 Hz et le feedforward reconstruit avec le poids F. Le maximum est lissé à 35 Hz puis plafonné. La branche gyro réagit à chaque variante. Le filtre D dynamique est approximé par le milieu de sa plage. Le D nul en lacet sur 8.bbl reste nul.

[Erreurs de reconstruction et R² par axe](schedules.csv). Les erreurs comparent les termes calculés aux traces enregistrées, en unités de chaque terme. Pour I, on compare les variations sur 20 ms avec relaxation dans les deux cas. Les médianes ne portent que sur les axes affectés.

| Comparaison | RMS médiane avant | Après | Cas améliorés |
|---|---:|---:|---:|
| P avec TPA et Anti-Gravity | 0,998 | 0,403 | 20/20 |
| I avec Anti-Gravity | 1,468 | 0,419 | 14/14 |
| D avec TPA | 0,888 | 0,701 | 20/20 |
| D avec D-Max après TPA | 0,7644 | 0,7649 | 0/2 |

Seul 8.bbl active D-Max. La très légère dégradation ne permet pas de conclure sur d’autres profils ou sur l’intérêt en vol de cette fonction.

## Comparaison des réglages

Le rejeu calcule les écarts autour de la trajectoire enregistrée. Les variations des trois demandes PIDF passent simultanément dans les plafonds par axe, la réduction commune du différentiel, le déplacement du collectif et la courbe de poussée. Les quatre écarts de commande alimentent les quatre états moteur. Les écarts de régimes au carré produisent les accélérations qui reviennent dans les trois boucles PID. Le collectif, le plancher de ralenti borné V20, les perturbations implicites et le feedforward restent conditionnés par les traces. À PID identiques, retrouver la trajectoire initiale est un invariant de calcul. Cela ne valide pas les trajectoires modifiées.

Le banc reprend les indices sélectionnés par les cinq préférences de [V20](windup.csv) et ajoute le réglage initial sur chaque axe. Il ignore les colonnes de test. Il explore toutes les combinaisons de ces listes courtes, soit 3 à 27 selon le cas. La référence équilibrée assemble les trois choix V20 correspondants. La variante indépendante optimise chaque axe isolément avant assemblage. La variante conjointe compare directement les combinaisons. L’indice zéro conserve le réglage enregistré.

Le score est la moyenne des gains relatifs de suivi RMS des trois axes, diminuée de la hausse éventuelle de réduction moyenne du différentiel moteur en points. Il faut au moins 0,1 point de score, une baisse de suivi limitée à 2 % par axe et une hausse d’effort RMS D limitée à 2 % par axe. Ces critères expérimentaux ne vérifient ni les marges de stabilité ni les températures. Ils diffèrent du score V20 à six critères. Les 145 décisions V20 ne sont donc pas directement comparables à ces dix cas.

En transfert, chaque vol AOS Mini est réservé à tour de rôle. Les PID du profil cible et leurs variantes sont simulés sur les gestes du groupe 3 des deux autres vols. La sélection exige que les deux modèles acceptent le choix et maximise leur pire score. Après gel des choix, le test rejoue tous les gestes actifs de la cible avec chacun des modèles sources. Les différences importantes de PID entre profils peuvent dépasser le domaine de validité d’un modèle différentiel.

[Résultats complets](quad.csv). Les indices suivent l’ordre roulis, tangage, lacet. Une case passed vide indique une abstention.

| Méthode | Tests locaux réussis | Transferts réussis |
|---|---:|---:|
| Profil équilibré V20 rejoué sur le banc V21 | 5 sur 7 | 2 sur 3 |
| Assemblage indépendant V21 | 4 sur 7 | 1 sur 2 et une abstention |
| Recherche conjointe V21 | 4 sur 7 | 1 sur 2 et une abstention |

La recherche conjointe change deux décisions locales face à l’assemblage indépendant. Sur FlipMini du 8 septembre, le score de test progresse de 1,186 à 1,235. Sur 8.bbl il passe de −0,105 à −0,090 et reste insuffisant. Les trois transferts sont identiques entre ces deux méthodes. Aucun nouveau PID n’a été essayé en vol.

La priorité suivante est de mesurer comment varient le retard et le couple par régime de gaz, de quantifier l’incertitude de la réponse angulaire sur des vols indépendants et de conditionner la sélection à cette incertitude.

## Reproduction

```bash
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_quad.py
for file in quad rotors schedules; do cmp build/$file.csv doc/$file.csv; done
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_quad.py
```
