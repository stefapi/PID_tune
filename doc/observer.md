# V25 expérimentale — identification fréquentielle, Kalman et résidus

[Modèles](../scripts/observer.py) · [Banc](../scripts/study_observer.py) · [Tests](../tests/test_observer.py) · [V24](forecast.md) · [Identification MIMO V26](instrumental.md)

**Décision.** Kalman améliore les prévisions physiques à court terme. Le modèle hybride progresse en transfert et régresse légèrement en local selon le nombre de contrôles réussis. Aucun des dix candidats PID ne satisfait le double contrôle V24. Le banc reste expérimental et le Tuning Advisor est inchangé.

## Protocole

Les sept Blackbox sont découpées comme en V24, sans CHIRP. Les restes 0 à 2 des numéros de groupes de deux secondes modulo cinq servent à apprendre les modèles, le reste 3 à qualifier les candidats et le reste 4 à tester en local. Pour chaque transfert AOS Mini, les deux autres vols fournissent les modèles et les décisions de sélection. Les gestes de la cible entière servent ensuite à tester les deux modèles avec le profil de commande de la cible. Les prédictions sont espacées d’environ 5 ms, après au moins 100 ms d’initialisation. Le banc vérifie que les nombres d’origines et les erreurs de maintien du dernier gyro correspondent à la V24.

### 1. Réponse moteur–gyro

La V25 identifie directement la relation entre le différentiel des quatre commandes moteur, en points de pourcentage, et l’accélération angulaire en °/s². Le différentiel est la projection signée des commandes selon les directions du mixer apprises, divisée par quatre. Cette relation agrège les moteurs, le châssis et les filtres du gyro. Elle remplace la décomposition par eRPM de la V24 dans cette expérience.

Sur chaque fenêtre, la commande à l’instant k est alignée avec la différence de gyro de k à k+1 multipliée par la cadence. Le banc retire la moyenne et applique une fenêtre de Hann. Il estime la réponse H1 par le rapport du spectre croisé au spectre de puissance de la commande. L’ajustement complexe de 5 à 80 Hz pondère chaque fréquence par le carré de la cohérence quadratique et la racine de la puissance relative de commande. Pour chaque axe, il cherche un premier ordre de constante de temps entre 2 et 160 ms par pas de 2 ms et un retard de 0 à 8 ms par pas d’un échantillon. Le gain est positif. En lacet, un terme de réaction proportionnel à la variation de l’état moteur est également testé.

[Gain, phase, cohérence et paramètres par fréquence](motor_response.csv). L’erreur absolue médiane du modèle ajusté face à l’estimation H1 de test atteint 4,33 dB et 22,4° sur les 798 points. Les sept ajustements du lacet atteignent la borne basse de 2 ms et le roulis AOS Mini du 7 septembre atteint la borne haute de 160 ms. Ces paramètres sont mal contraints. En boucle fermée, le contrôleur réagit lui-même aux perturbations mesurées. Même une forte cohérence ne garantit pas que H1 identifie la dynamique physique isolée.

### 2. Observateur de Kalman

L’état par axe comprend la vitesse angulaire, l’accélération due aux moteurs et une perturbation d’accélération dont la constante de décroissance est fixée à 20 ms. Le filtre utilise le gyro comme mesure et la commande moteur retardée comme entrée. La covariance de mesure est estimée à partir des différences secondes du gyro avec un plancher d’écart type de 0,5 °/s. Pour les bruits de processus, la variance de vitesse vaut 2 % de celle de mesure. Les écarts types moteur et perturbation valent 3 % et 6 % de la RMS de l’accélération mesurée. Ces coefficients sont des hypothèses expérimentales. Le gain stationnaire est obtenu par itération de la covariance avec mise à jour de Joseph.

Chaque fenêtre démarre au gyro initial avec les deux accélérations à zéro. L’observateur corrige les états jusqu’à l’origine de prévision, puis la simulation avance sans nouvelle mesure. La variante spectrale seule démarre au dernier gyro et utilise uniquement la commande passée pour l’état moteur. Les deux variantes reprennent la rétroaction PID, le mixer et les hypothèses de consigne et de gaz constants de la V24.

### 3. Correction qui conserve la sensibilité aux PID

Une régression ridge par axe et par horizon apprend l’erreur du modèle Kalman avec les neuf signaux causaux de la V24, les deux accélérations estimées et les quatre projections nominales. Les colonnes sont normalisées sur l’apprentissage, avec une pénalité de 0,05. Le modèle physique et les résidus sont appris sur les mêmes groupes. L’évaluation utilise les groupes réservés. La correction est calculée une seule fois au réglage enregistré, puis ajoutée à chaque variante simulée à état initial identique.

[Contrôle de sensibilité](pid_sensitivity.csv). Le banc modifie isolément chaque gain actif de plus et moins une unité sur les gestes locaux de test. Le D nul du lacet de 8.bbl reste inactif. Les différences centrées des trajectoires physiques et corrigées concordent à 10⁻¹⁰ près sur 248 combinaisons gain–horizon. La sensibilité est non nulle pour 42 gains sur 62 à 5 ms et pour les 62 aux trois horizons suivants. Le délai limite l’effet immédiat d’un changement. Ce contrôle vérifie la conservation mathématique de la sensibilité du simulateur. Il ne valide ni le signe ni l’amplitude des effets sur le drone réel.

## Résultats

[Mesures par vol, axe et horizon](observer.csv). Médianes des erreurs RMS locales en °/s sur les 21 couples vol–axe. Les valeurs sont calculées séparément pour chaque colonne.

| Horizon | Dernier gyro | Physique V24 | Spectral seul | Spectral + Kalman | Hybride V24 | Hybride V25 |
|---|---:|---:|---:|---:|---:|---:|
| 5 ms | 3,38 | 3,80 | 6,78 | 2,41 | 1,68 | 1,70 |
| 10 ms | 6,29 | 6,73 | 9,97 | 4,50 | 2,65 | 2,76 |
| 20 ms | 10,97 | 9,31 | 10,50 | 7,39 | 3,75 | 3,77 |
| 50 ms | 22,62 | 18,02 | 20,03 | 17,23 | 10,19 | 10,20 |

Kalman améliore le modèle spectral dans les 63 cas locaux à 5, 10 et 20 ms, puis dans seulement 2 cas sur 21 à 50 ms. À 50 ms, le classement des médianes diffère du décompte apparié. Face à la physique V24, il réduit l’erreur dans 58 cas sur 84. La correction hybride améliore Kalman dans 82 cas sur 84, mais bat l’hybride V24 dans seulement 25 cas sur 84.

En transfert, les médianes hybrides V24 puis V25 passent respectivement de 2,78 à 1,96 °/s à 5 ms, de 4,81 à 3,29 à 10 ms, de 7,12 à 5,34 à 20 ms et de 19,31 à 18,65 à 50 ms. La V25 améliore 44 cas sur 72. Ces six paires orientées partagent les mêmes trois journaux d’un seul drone.

## Qualification

[Décisions et motifs de refus](observer_gate.csv). Sur chaque axe modifié, les quatre horizons doivent réduire la RMS d’au moins 5 % face au dernier gyro et gagner dans une majorité stricte des groupes, avec au moins trois groupes. La sélection exige simultanément la réussite du modèle Kalman et du modèle hybride sur chaque source. Les candidats sont ceux de la V23, figés avant l’évaluation. Aucun seuil n’a été assoupli.

| Test réservé | Physique V24 | Spectral seul | Kalman | Hybride V24 | Hybride V25 |
|---|---:|---:|---:|---:|---:|
| Local | 7/84 | 8/84 | 8/84 | 81/84 | 79/84 |
| Transfert | 2/72 | 5/72 | 7/72 | 60/72 | 63/72 |

Les unités comptées ici sont les couples axe–horizon par vol ou par paire de vols. Aucune des sept décisions locales ni des trois décisions en transfert ne franchit toutes les conditions. La V25 ne propose donc aucun nouveau PID de vol. La priorité suivante est de mesurer le biais d’identification en boucle fermée, notamment en lacet, et de valider la sensibilité estimée sur des vols indépendants avec changements de gains connus.

## Reproduction

```bash
export OPENBLAS_NUM_THREADS=1
.venv/bin/python -W error::RuntimeWarning scripts/study_observer.py
for file in observer observer_gate motor_response pid_sensitivity; do cmp build/$file.csv doc/$file.csv; done
PIDCORE_CORPUS=1 .venv/bin/pytest -q -W error::RuntimeWarning tests/test_observer.py
```
