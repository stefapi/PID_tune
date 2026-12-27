# V26 expérimentale — prédire l’effet d’un changement de PID sans CHIRP

[Modèle](../scripts/instrumental.py) · [Banc](../scripts/study_instrumental.py) · [Tests](../tests/test_instrumental.py) · [V25](observer.md) · [Fusion adaptative V27](adaptive.md)

**Décision.** Les quatre variantes retrouvent le sens du changement de suivi dans les huit comparaisons AOS Mini avec modification des PID. La précision sur l’amplitude et la phase reste insuffisante pour proposer des valeurs numériques. Le Tuning Advisor reste inchangé.

## Trois évolutions

1. **Variables instrumentales (IV).** En boucle fermée, le PID corrige des perturbations également visibles dans le gyro. La commande moteur peut donc être corrélée avec l’erreur du modèle. On essaie la consigne pilote comme instrument. Le pilote réagit lui aussi au mouvement du drone, son indépendance vis-à-vis des perturbations reste une hypothèse. Sur 798 points vol × axe × fréquence, seuls 291 atteignent une cohérence quadratique consigne–commande de 0,2. Ce seuil est descriptif.
2. **Identification multivariable (MIMO).** Sur les fenêtres de 1 024 échantillons, le banc centre et pondère par Hann les commandes différentielles moteur u, les accélérations gyro y et les consignes. De 5 à 80 Hz, il résout S_yz = G S_uz par fréquence avec z = u ou la consigne. Les matrices complexes 3 × 3 autorisent six couplages. Après normalisation des entrées et instruments, une régularisation de Tikhonov de 0,15 ramène les directions peu excitées vers la réponse diagonale H1 de la V25. La simulation temporelle conserve une dynamique retardée par sortie et approxime les couplages par des coefficients réels bornés à ±0,25. Cette réduction limite la représentation des déphasages propres aux chemins croisés.
3. **Validation entre profils.** Sur chacun des trois vols AOS Mini, on identifie le modèle sur les gestes ordinaires du vol source. On estime P et I sur l’erreur et D sur le gyro, puis on multiplie chaque contribution par le rapport des gains cible/source. Seuls les PID du profil cible interviennent dans la prédiction. Avec G intégré en vitesse, C = P + I et K = C + D, la réponse à une injection sans feedforward est H = (I₃ + GK)⁻¹ GC. Le banc fige les courbes avant de charger les CHIRP. Il compare ensuite les fréquences communes valides de 5 à 60 Hz.

## Effet des PID sur les vols réels

Les vols du 7 septembre et du 18 septembre 2025 suffixés 00 partagent les mêmes PID. Le vol du 18 suffixé 01 passe de 33/52/26 à 26/42/8 en roulis et de 58/98/44 à 46/78/13 en tangage. Le lacet reste inchangé. Les six paires orientées donnent huit comparaisons avec changement sur l’axe et dix sans changement sur l’axe. **Les huit comparaisons partagent un seul vol au profil réduit.** Les trajets inverses et les deux axes ne constituent pas des répétitions indépendantes. Les conditions de vol peuvent aussi expliquer une partie des écarts.

[Comparaisons détaillées](counterfactual.csv). L’erreur complexe vaut 100 × ‖ΔH prédit − ΔH mesuré‖ / ‖ΔH mesuré‖. Prédire zéro changement donne 100 %. Le gain de suivi mesure la réduction relative de ‖1 − H‖ sur la bande.

| Variante | Erreur médiane sur ΔH | Meilleur que zéro | Sens correct | Erreur absolue moyenne du gain |
|---|---:|---:|---:|---:|
| Directe V25 | 95,30 % | 6/8 | 8/8 | 4,21 points |
| IV diagonale | 106,25 % | 3/8 | 8/8 | 4,15 points |
| MIMO directe | 94,88 % | 6/8 | 8/8 | 4,19 points |
| MIMO IV | 106,99 % | 2/8 | 8/8 | 4,01 points |

Entre les deux vols du 18, MIMO IV prévoit une dégradation de 4,94 % en roulis et de 5,68 % en tangage. Les CHIRP donnent respectivement 9,04 % et 9,29 %. La faible avance de MIMO directe sur la référence ne permet pas de conclure à un gain généralisable.

### Les interactions sont-elles reproductibles ?

Pour chaque vol, on estime séparément la réponse consigne–gyro des deux séries de trois balayages, puis on compare les six termes hors diagonale à leur moyenne entre répétitions. L’écart entre répétitions rapporté à la norme de leur moyenne atteint 83,37 % en médiane. Face à cette moyenne, MIMO directe bat le couplage nul dans 5 cas sur 18 et MIMO IV dans 6 cas sur 18. Leurs erreurs médianes atteignent 111,35 % et 112,05 %. Ce [contrôle sur le vol source](cross_axis.csv) mesure la reproductibilité, indépendamment du changement de profil.

## Prévision temporelle sur sept vols

Le découpage et le double contrôle suivent la [V25](observer.md). Les groupes de deux secondes de reste 0 à 2 modulo cinq servent à apprendre, le reste 3 à sélectionner et le reste 4 au test local. En transfert, chacun des deux autres vols AOS fournit un modèle testé sur la cible entière. Chaque cellule temporelle donne la RMSE médiane en °/s et les contrôles réussis sur 84 en local ou 72 en transfert. L’erreur d’accélération est la médiane des erreurs spectrales relatives sur les 21 couples vol–axe avec commandes moteur enregistrées.

| Variante | Accélération | Kalman local | Hybride local | Kalman transfert | Hybride transfert |
|---|---:|---:|---:|---:|---:|
| Directe V25 | 64,29 % | 5,131 (8) | 2,891 (79) | 6,750 (7) | 3,711 (63) |
| IV diagonale | 66,87 % | 5,019 (13) | 2,923 (78) | 5,317 (13) | 3,700 (59) |
| MIMO directe | 64,83 % | 5,094 (4) | 2,891 (79) | 7,043 (6) | 3,723 (62) |
| MIMO IV | 63,66 % | 5,104 (8) | 2,930 (78) | 5,529 (7) | 3,724 (62) |

L’IV diagonale améliore la médiane Kalman en transfert. L’hybride associé réussit quatre contrôles de moins. Aucune variante ne qualifie un des dix candidats sur tous les horizons et axes requis avec les deux modèles.

[Paramètres et excitation](coupling.csv) · [Prévisions](instrumental.csv) · [Décisions](instrumental_gate.csv)

## Reproduction depuis la racine

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python -W error::RuntimeWarning scripts/study_instrumental.py
OPENBLAS_NUM_THREADS=1 PIDCORE_CORPUS=1 .venv/bin/pytest -q -W error::RuntimeWarning tests/test_observer.py tests/test_instrumental.py
```

Le banc écrit les cinq CSV dans build/. Les tests recalculent les résultats et les comparent aux références de doc/. Les essais synthétiques couvrent le biais de rétroaction avec instrument indépendant, le repli sans excitation de l’instrument, les changements d’unités et la propagation des changements de gain entre axes.
