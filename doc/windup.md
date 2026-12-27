# V20 expérimentale — pertes d’autorité et suivi des consignes

[Contrôleur](../scripts/windup.py) · [Banc](../scripts/study_windup.py) · [Contrôle moteur](../scripts/check_windup.py) · [Tests](../tests/test_windup.py) · [V19](reserve.md) · [Simulation trois axes V21](quad.md)

## Ce que les journaux permettent de mesurer

Sur les sept journaux, **46 572 échantillons** de vol libre montrent au moins une commande moteur à 0 ou 100 %. Seuls 123 ont une étendue entre moteurs d’au moins 99,9 points. Une borne atteinte peut résulter d’un déplacement du collectif sans perte de couple. Même une étendue de 100 points ne donne pas la demande avant limitation. Le banc la reconstruit à partir des trois sommes PIDF plafonnées et des signes de mixage identifiés sur les fenêtres d’apprentissage. Les deux autres axes restent imposés par l’enregistrement.

[Inventaire par journal](idle.csv) · [Fenêtres par axe et par partition](contacts.csv)

Les modèles linéaires, les spectres et les réponses à l’échelon conservent les fenêtres sans contact de la V19. Pour le rejeu non linéaire, le banc redécoupe le vol libre en autorisant la marge nulle. Il conserve les contrôles de continuité, les quatre eRPM strictement positives et un écart type de consigne d’au moins 5 °/s. Les 100 premières ms de chaque fenêtre de 1 024 points servent à initialiser la simulation. Les fenêtres changent, les groupes temporels de deux secondes gardent leur rôle.

| Partition | Fenêtres par axe, cumulées | Contacts | Étendue ≥ 99,9 | Demande reconstruite > 100 |
|---|---:|---:|---:|---:|
| Sélection locale | 233 | 7 337 | 0 | 38 |
| Test local | 211 | 7 963 | 4 | 127 |
| Tous groupes | 1 125 | 35 679 | 19 | 462 |

Le tableau compte des échantillons par axe et peut compter plusieurs fois le même instant. La dernière ligne inclut les deux premières. L’inventaire couvre aussi les axes sans modèle physique exploitable. Les dépassements reconstruits sont des estimations. Leur écart avec les sorties observées invite à la prudence.

## Terme I et ralenti dynamique

Le modèle suit les révisions Betaflight [9d3558c3f](https://github.com/betaflight/betaflight/tree/9d3558c3f/src/main/flight) et [db7df6e48](https://github.com/betaflight/betaflight/tree/db7df6e48/src/main/flight) des journaux. Les hypothèses concernent le mode Acro, le mixer LEGACY avec Airmode, le mode de relaxation RP sur consigne, sans contrôle absolu ni lacet intégré.

- Le [calcul de I](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/flight/pid.c) utilise le [gain configuré](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/flight/pid_init.c) du profil cible, I × 0,244381, multiplié par 2,5 en lacet. Sur roulis et tangage, la fraction intégrée décroît linéairement jusqu’à zéro lorsque la composante rapide de la consigne atteint 40 °/s. Le plafond vaut 80 % de la limite PID de l’axe sur ces vols. Une perte de couple affecte l’erreur future et donc I. Aucun gel artificiel de I au contact. L’anti-gravité et la rotation de I restent hors modèle.
- Pour chaque fenêtre, le [ralenti dynamique](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/flight/mixer.c) part du moteur le plus lent, après conversion des eRPM avec le nombre de paires de pôles. Le banc reprend les [coefficients du firmware](https://github.com/betaflight/betaflight/blob/9d3558c3f/src/main/flight/mixer_init.c), la décroissance lente de l’intégrale et le lissage du terme D. La boucle à 4 kHz utilise deux fois chaque mesure à 2 kHz. L’intégrale du ralenti reprend à zéro à chaque fenêtre. Les régimes sont imposés, y compris pour les variantes PID.
- L’estimation brute du plancher dégrade la reconstruction des sorties sur six vols. Sur FlipMini du 8 septembre, l’erreur RMS passe de 0,347 à 2,131 points moteur. Le plancher est donc borné par la commande minimale observée avant inversion de la courbe de poussée. La plage restante module le couple simulé. Après correction, l’erreur vaut 0,392 point sur ce vol. Le modèle borné améliore légèrement quatre vols face au plancher fixe, en dégrade deux et laisse le dernier inchangé. Ce contrôle utilise le collectif observé et les fenêtres de test, y compris les gestes calmes. La correction a été décidée après ce diagnostic. Une validation indépendante reste nécessaire.

Sur les 14 couples journal–axe de roulis et tangage du test local, la médiane des erreurs RMS des variations de I à 20 ms passe de **8,15 à 2,46 unités**. La relaxation améliore 10 cas sur 14. Ce contrôle part du I mesuré et utilise le gyro mesuré sur chaque intervalle. Le maximum de I enregistré atteint 71 % du plafond sur les fenêtres retenues. Seuls les tests synthétiques sollicitent directement ce plafond.

## Sélection et contrôle

Le banc fige les choix avant de charger les CHIRP. Les groupes modulo cinq de 0 à 2 servent à identifier, le groupe 3 à sélectionner et le groupe 4 à tester. En transfert, deux vols compatibles servent à sélectionner pour le troisième. Le profil cible est connu. Les gestes de la cible et sa référence CHIRP interviennent dans l’évaluation. Les trois cibles sont des vols AOS Mini.

Pour chaque candidat et chaque perturbation, deux simulations partagent le même état initial, le même ralenti, le même calcul de I et le même bruit. L’une applique les limites de somme PID et du mixer, l’autre délivre tout le couple demandé. Le dommage par fenêtre est la partie positive de la différence d’erreur RMS de suivi entre ces simulations. On soustrait le dommage moyen du réglage initial, puis on exprime l’excès positif en pourcentage de son erreur RMS limitée. Le pire coût parmi modèles, sources et perturbations est soustrait à l’utilité minimale, à raison d’un point par pour cent. Cette pondération est expérimentale.

Le seuil de réserve V19 et le veto sur toute hausse de fréquence d’écrêtage disparaissent. Les contraintes sur les pôles, l’effort D, les six critères, la baisse maximale de suivi de 2 % et le score net minimal de 0,1 restent actifs. Les choix V19 sont lus dans [le fichier figé](reserve.csv). Tous les sélecteurs passent le même test V20, y compris le coût. Les résultats V19 ci-dessous ont donc un critère différent du rapport V19.

[Décisions détaillées](windup.csv) · 0 indique une abstention. Les indices correspondent à la grille de variations PID entières de la V7. Les suffixes cost, impact et tracking donnent le coût en points, le pire écart RMS entre trajectoires en °/s et le pire gain de suivi en %. Le suffixe pass désigne la réussite du test complet.

| Évaluation | Sélecteur | Choix | Réussites | Triplets vol, axe, candidat distincts réussis |
|---|---|---:|---:|---:|
| Local, 100 décisions | V19 | 37 | 34 | 11 sur 12 |
| Local | V20 sans coût en sélection | 89 | 82 | 26 sur 28 |
| Local | V20 | 88 | 81 | 26 sur 28 |
| Transfert, 45 décisions | V19 | 6 | 6 | 2 sur 2 |
| Transfert | V20 sans coût en sélection | 29 | 29 | 8 sur 8 |
| Transfert | V20 | 29 | 29 | 8 sur 8 |

**Interprétation.** La V20 élargit la couverture. Elle conserve une proportion de succès locale proche de la V19. Les sept échecs locaux correspondent à deux cas AOS Mini, le roulis du 7 septembre et le tangage du 18 septembre 01. Le premier perd jusqu’à 4,72 % de suivi simulé. Le coût continu change une seule décision, une abstention en tangage sur FlipMini du 7 septembre pour la préférence amortissement. Le candidat écarté aurait réussi. En transfert, la pénalité ne change aucun choix. Les données ne démontrent donc aucun bénéfice propre de cette pondération. La comparaison à la V19 cumule les effets du changement de modèle, des fenêtres et du retrait des deux vetos.

Les préférences se recouvrent, les trois transferts partagent des vols et les fortes saturations restent rares. Les CHIRP contrôlent la réponse du réglage initial. Aucun candidat n’a été essayé en vol. Le Tuning Advisor reste inchangé.

## Reproduction

```bash
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_windup.py
.venv/bin/python scripts/check_windup.py
for file in windup contacts idle; do cmp build/$file.csv doc/$file.csv; done
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_windup.py tests/test_motor_reserve.py
```
