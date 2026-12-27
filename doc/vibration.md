# V34 expérimentale — perturbations naturelles, filtres adaptatifs et front de Pareto

[Modèles](../scripts/vibration.py) · [Banc](../scripts/study_vibration.py) · [Tests](../tests/test_vibration.py) · [V33](wideband.md) · [Innovations et risque V35](innovations.md)

**Décision.** Les eRPM apportent de l’information sur les mouvements résiduels du gyro jusqu’à environ 100 Hz sur ce corpus. La reconstruction des encoches réduit l’erreur spectrale, mais reste imprécise au-dessus de 300 Hz. Aucun des 22 changements de réglage examinés sur les gestes réservés ne satisfait tous les contrôles V33. Le Tuning Advisor reste inchangé.

Les sept Blackbox fournissent les quatre eRPM, les consignes, gyroUnfilt et gyroADC. Le chargement de gyroUnfilt est optionnel pour conserver la disposition des canaux des bancs précédents. Les fenêtres Acro disjointes de 1 024 points excluent les CHIRP. Les groupes de deux secondes de reste 0 à 2 modulo cinq alimentent l’apprentissage, les restes 3 et 4 le contrôle.

## 1. Que prédisent les régimes moteur au-delà des consignes ?

À chaque fréquence, le banc ajuste sur les données d’apprentissage une régression complexe des trois axes sur les trois consignes. Il retire la part prédite du gyro avant filtrage et des différentiels de vitesses mécaniques au carré projetés selon le mixer. Une seconde régression prédit le gyro résiduel à partir des trois différentiels résiduels. Les entrées sont normalisées sur l’apprentissage, avec une pénalisation quadratique de 0,02. Un témoin décale circulairement les fenêtres moteur d’une demi-série dans chaque ensemble séparément.

Le score est la réduction en pourcentage de l’énergie résiduelle par rapport au modèle utilisant seulement les consignes. Un score négatif indique une prédiction dégradée. Les valeurs sont des médianes de 21 couples vol–axe.

| Bande | eRPM synchronisés | Témoin décalé | Amélioration sur les consignes seules |
|---|---:|---:|---:|
| 5–60 Hz | +61,03 % | −1,30 % | 21/21 |
| 60–100 Hz | +13,58 % | −2,43 % | 16/21 |
| 100–200 Hz | −2,95 % | −3,30 % | 1/21 |
| 200–300 Hz | −3,14 % | −2,85 % | 0/21 |
| 300–600 Hz | −5,32 % | −2,87 % | 0/21 |

Le prédicteur utilise la télémétrie de la fenêtre étudiée. La boucle PID réagit aux perturbations et peut créer une dépendance entre gyro et régimes. Ce résultat ne démontre ni causalité ni indépendance des eRPM comme instrument. Le banc ne prolonge donc pas les marges de stabilité au-delà de 60 Hz. [Scores par axe et bande](vibration_rotors.csv).

## 2. Reconstruction des encoches

Le modèle travaille par blocs de 128 échantillons, environ 64 ms à 2 kHz. Il convertit les eRPM en fréquence mécanique selon le nombre de paires de pôles et applique le lissage PT1 configuré. Chaque moteur fournit jusqu’à trois harmoniques. Les encoches biquadratiques utilisent les poids, le facteur de qualité, la fréquence minimale et la rampe d’activation de l’en-tête. Les centres sont moyennés par bloc et bornés à 48 % de la cadence PID.

Pour Dynamic Notch, les pics du spectre après filtrage RPM du bloc précédent alimentent les encoches du bloc suivant. La sélection respecte le nombre d’encoches, le facteur de qualité et la bande du journal. Un pic doit dépasser deux fois la médiane de bande et rester à plus de deux bins des autres centres retenus. Le premier bloc de chaque fenêtre est exclu des scores. Il s’agit d’une approximation par réponses figées en amplitude. Les états internes du firmware, les transitions échantillon par échantillon et les autres étages de filtrage ne sont pas reconstruits.

L’erreur compare les amplitudes spectrales estimées à celles de gyroADC, normalisées par la norme de gyroADC. Elle peut dépasser 100 % lorsque la sortie enregistrée est faible. Les colonnes de contrôle décalent les réponses de filtre entre fenêtres, en conservant le même signal d’entrée.

| Bande | Avant filtrage | RPM décalé | RPM | RPM + dynamique décalé | RPM + dynamique |
|---|---:|---:|---:|---:|---:|
| 60–300 Hz | 332,92 % | 192,26 % | 60,17 % | 53,30 % | 46,47 % |
| 300–600 Hz | 998,30 % | 557,09 % | 128,80 % | 115,17 % | 93,93 % |

Le synchronisme améliore le résultat dans 42 cas sur 42 pour le RPM et 41 sur 42 pour le dynamique. L’atténuation médiane estimée entre 60 et 300 Hz atteint −10,67 dB contre −11,08 dB observés. De 300 à 600 Hz, elle atteint −17,18 dB contre −20,32 dB. Une atténuation globale proche peut masquer de fortes erreurs sur les pics individuels. [Mesures détaillées](vibration_notches.csv).

## 3. Compromis PID et filtres

Le banc reprend les 2 028 configurations d’apprentissage de la V33. Les variables de décision sont les triplets PID et les deux coupures LPF2. Les paramètres RPM et Dynamic Notch restent ceux des journaux. Leur reconstruction intervient dans l’estimation du bruit.

Le front par vol maximise le pire gain de suivi simulé et minimise à la fois la variation du bruit et celle du pic de sensibilité. Le bruit retenu est la plus défavorable de trois moyennes sur les axes. La première utilise la relecture moteur V33 de 60 à 300 Hz. Les deux autres estiment l’effort P+D de 60 à 600 Hz sur les vibrations du gyro reconstruit ou enregistré. Cette estimation conserve le spectre de vibration et applique les rapports des filtres. Elle ne mesure ni bruit acoustique ni température moteur.

Pour explorer les compromis, le front limite la hausse d’effort moteur à 5 %, la hausse de sensibilité à 2 % et la perte globale en lacet à 0,1 %. Les seuils complets V33 restent requis pour la confiance. Trois profils privilégient chacun un objectif. Le profil équilibré minimise la distance euclidienne au meilleur point théorique après normalisation des trois objectifs par leur étendue sur le front. Les choix sont figés avant le contrôle sur les gestes réservés.

Le front contient 111 configurations au total. Les quatre préférences sur sept vols donnent 23 profils distincts car plusieurs préférences peuvent choisir le même profil. Les variations ci-dessous sont les médianes des sept résultats de chaque préférence sur les modèles de contrôle. Une baisse du bruit ou du pic est favorable.

| Préférence | Pire gain de suivi | Variation du bruit | Variation du pic |
|---|---:|---:|---:|
| Suivi | +0,64 % | +7,19 % | −1,20 % |
| Bruit | −0,34 % | −2,94 % | +2,64 % |
| Robustesse | +0,63 % | +3,98 % | −1,20 % |
| Équilibre | +0,61 % | −0,08 % | −0,57 % |

Le profil équilibré améliore le suivi sur cinq vols et réduit le bruit sur quatre. Les médianes portent sur des mesures différentes et ne garantissent pas un bénéfice simultané pour un vol donné.

La confiance est qualitative. La mention « provisional » exige les contrôles V33 à l’apprentissage et au test ainsi que l’absence de hausse du coût vibratoire sur chaque axe dans les deux ensembles. La mention « low » indique un échec à au moins un contrôle. On obtient 22 profils de confiance faible et une référence inchangée. Aucun nouveau candidat n’a été essayé physiquement. La réutilisation du corpus limite la portée des conclusions.

[Front par vol](vibration_front.csv) · [Préférences et contrôles](vibration_validation.csv). Les triplets se lisent dans l’ordre roulis, tangage, lacet. Les colonnes test_ proviennent des gestes réservés. La colonne observed est une simulation utilisant le gyro enregistré.

## Reproduction depuis la racine

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python -W error::RuntimeWarning scripts/study_vibration.py
OPENBLAS_NUM_THREADS=1 PIDCORE_CORPUS=1 .venv/bin/pytest -q -W error::RuntimeWarning tests/test_vibration.py tests/test_wideband.py
```

Le banc lit doc/wideband_search.csv et écrit quatre CSV dans build/. Les tests comparent les calculs aux références de doc/ et vérifient la séparation des données, les harmoniques, le retard du suivi dynamique et la dominance de Pareto.
