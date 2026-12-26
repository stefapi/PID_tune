# Analyser un vol Betaflight sans CHIRP

Étude de Betaflight et Betaflight App 2026.12.2 pour pid_tune. Le banc porte sur le roulis. Il ne propose aucun réglage pour un drone réel.

**Décision proposée.** Utiliser les spectres croisés de Welch pour mesurer le suivi par axe sur les bandes réellement sollicitées. Réserver la reconstruction de boucle et les propositions de gains à une phase de validation distincte. Un excellent suivi de la consigne peut provenir du feedforward et ne donne pas à lui seul la marge de stabilité.

## 1. Du firmware à Autotune

Le [générateur](https://github.com/betaflight/betaflight/blob/2026.12.2/src/main/common/chirp.c#L33-L85) balaie les fréquences suivant f(t) = f₀ (f₁/f₀)^(t/T). La phase est l'intégrale de 2πf. Le [contrôleur](https://github.com/betaflight/betaflight/blob/2026.12.2/src/main/flight/pid.c#L1271-L1391) applique un sinus aux axes stabilisés en angle et un cosinus aux axes en vitesse, atténué sous 1 Hz dans ce dernier cas. Une compensation de phase et un facteur par axe précèdent l'addition à la consigne. Les répétitions sont séparées de 750 ms. En mode Angle la boucle externe intervient ensuite.

Le canal DEBUG_CHIRP transporte la phase, l'axe, la fréquence et l'excitation. Le [parseur dédié](https://github.com/betaflight/betaflight-configurator/blob/2026.12.2/src/js/blackbox/chirp_bbl_parser.ts#L979-L1060) exige les champs nécessaires et [délimite les axes avec debug[1]](https://github.com/betaflight/betaflight-configurator/blob/2026.12.2/src/js/blackbox/chirp_bbl_parser.ts#L1263-L1390). L'entrée de Welch est la consigne PID enregistrée, et la sortie est gyroADC. Le signal debug d'excitation ne sert donc pas directement de dénominateur. Le [firmware Blackbox](https://github.com/betaflight/betaflight/blob/2026.12.2/src/main/blackbox/blackbox.c#L1289-L1329) enregistre ces deux grandeurs avec un facteur 10 en haute résolution. Ce facteur ne s'applique pas à axisF ou aux gaz du mixer.

Dans [useAutotune.ts](https://github.com/betaflight/betaflight-configurator/blob/2026.12.2/src/composables/useAutotune.ts#L190-L318), la cadence nominale vaut 10⁶ / (looptime en µs × diviseur PID × intervalle Blackbox). L'intervalle I remplace le diviseur P en mode I seul. La FFT utilise la première puissance de deux couvrant 0,5 s, bornée entre 256 et 4096 points. À 1 kHz, N = 512 et Δf = 1,953 Hz. Les segments plus courts sont ignorés. Si plusieurs segments distincts existent pour le même axe, le dernier résultat valide remplace le précédent.

## 2. Calcul spectral et décisions de l'application

Pour chaque fenêtre de Hann symétrique, recouvrement 50 %, on note X la FFT de la consigne et Y celle du gyro. Les sommes portent sur les fenêtres. L'application ne retire pas explicitement leur moyenne.

- Sxx = Σ|X|², Syy = Σ|Y|², Sxy = Σ conj(X) Y.
- H = Sxy/Sxx. Gain = 20 log₁₀ |H|. Phase = arg H. Cohérence γ² = |Sxy|²/(Sxx Syy).
- Si une seule fenêtre contribue, γ² vaut 1 dès que les deux coefficients sont non nuls. Une fréquence presque dépourvue d'énergie peut aussi donner un rapport instable. En vol libre, contrôler le nombre de manœuvres contributrices et leur énergie.

[Estimateur de Welch](https://github.com/betaflight/betaflight-configurator/blob/2026.12.2/src/js/blackbox/spectral_analysis.ts#L81-L232) · [Calcul des indicateurs](https://github.com/betaflight/betaflight-configurator/blob/2026.12.2/src/js/blackbox/spectral_analysis.ts#L607-L730)

| Indicateur | Calcul observé | Conséquence en vol libre |
|---|---|---|
| Bande passante | Premier passage descendant à −3 dB absolus, γ² ≥ 0,3 aux deux points | Exiger un plateau proche de 0 dB et un franchissement couvert. Sinon publier la bande observée |
| Pic | Maximum entre 0 et 500 Hz, γ² ≥ 0,3 | Un maximum isolé peut provenir d'une consigne quasi nulle |
| Suivi lent | Moyenne du gain en dB de 2 à 10 Hz, γ² > 0,3 | Ce chiffre ignore le retard. Ajouter le spectre de l'erreur |
| Cohérence | Moyenne 5–100 Hz | Distinguer une bande non excitée d'un mauvais suivi |
| Perte de cohérence | Premier point sous 0,5 au-delà de 20 Hz après une zone cohérente | La limite peut venir du pilote. Ne pas en déduire une coupure de filtre |
| Retard apparent | Pente de phase déroulée de la boucle reconstruite entre 20 et 140 Hz, au moins 5 points, conversion −1000/360 | La phase des filtres et du contrôleur contribue également |

[Réponse indicielle](https://github.com/betaflight/betaflight-configurator/blob/2026.12.2/src/js/blackbox/spectral_analysis.ts#L958-L1080). L'application complète le spectre par symétrie hermitienne, calcule l'IFFT, cumule la première moitié et normalise par |H(0)| quand il est exploitable. Elle ne masque pas les fréquences incohérentes avant l'IFFT. Sur les 100 premières ms au maximum, le dernier dixième détermine le plateau, la montée va de 10 à 90 % et la stabilisation utilise ±2 %. Une valeur finale de 100 ms peut signifier que l'observation est trop courte. Un temps de montée nul peut traduire un seuil jamais atteint.

[Reconstruction de boucle](https://github.com/betaflight/betaflight-configurator/blob/2026.12.2/src/js/blackbox/spectral_analysis.ts#L402-L580). L'application pose L = H/(1−H), écarte les fréquences sous 2 Hz, γ² < 0,5 et les dénominateurs quasi nuls. Elle déroule la phase, interpole le premier passage descendant de |L| à 1 et ajoute 180° à la phase. La transformation amplifie les erreurs selon 1/|1−H|². Elle exige aussi une architecture compatible, détaillée ci-dessous.

[Recommandations](https://github.com/betaflight/betaflight-configurator/blob/2026.12.2/src/js/blackbox/spectral_analysis.ts#L721-L912). Les cibles sont 50°, 60° et 72,5°. À la phase cible moins 180°, le multiplicateur théorique est 1/|L|. Au-dessus de 3 ou 6 dB de pic, le facteur PI est réduit respectivement à 90 ou 75 % de sa valeur calculée. L'application borne le facteur entre 0,5 et 2 et recherche si nécessaire par pas de 0,01 un gain k tel que max |1/(1+kL)| ≤ 2 sur les points disponibles. Si aucun ne convient, elle signale l'échec et retient le moins défavorable. Les zones non mesurées échappent à ce contrôle.

Le D reste inchangé. Le facteur I varie avec le gain moyen lent e en dB, selon 1+0,1|e| sous −1 dB et 1−0,05e au-dessus de 2 dB. Le feedforward suit la demande de gain avec une correction de robustesse et une réduction spécifique au-dessus de 6 dB. Le facteur du filtre D est borné entre 0,5 et 1 à partir de la fréquence de perte de cohérence divisée par 150 Hz. Le multiplicateur maître est conservé. Ce sont des heuristiques du logiciel étudié.

## 3. Ce que le pilote permet réellement d'identifier

En Acro, [le firmware](https://github.com/betaflight/betaflight/blob/2026.12.2/src/main/flight/pid.c#L1499-L1580) prend le feedforward sur la voie RC tandis que D dérive le gyro filtré. L'injection CHIRP ne suit donc pas la même voie qu'une commande au manche. Le pilote peut en outre corriger une perturbation qu'il observe.

Modèle local linéaire par axe, sans saturation. R est la consigne enregistrée, Y le gyro, G la dynamique de la commande d'axe au gyro, C le PI, D la dérivée filtrée sur la mesure et Uff la contribution enregistrée axisF. Les produits et quotients ci-dessous sont fréquentiels.

    U = C(R−Y) − DY + Uff
    Y = GU + V
    A = G/(1+GD)

Si Uff = FR et si V est décorrélé de R, le suivi H vaut A(C+F)/(1+AC). L'inversion naïve donne A(C+F)/(1−AF). La voie F modifie donc la « marge » calculée même quand les pôles de la boucle restent fixes. En CHIRP avec manches fixes et F négligeable, l'inversion donne AC, la boucle PI autour de la dynamique incluant déjà D. C'est une quantité pertinente pour faire varier PI à D fixe. La boucle rompue à l'entrée de G a pour gain G(C+D), différent de AC. Il faut nommer le point d'ouverture.

**Piste d'adaptation.** Construire R_eq = R + Uff/C dans les bandes où C est connu, stable sur l'extrait et inversible. Alors Y/R_eq retrouve AC/(1+AC) sous les hypothèses précédentes. En pratique utiliser la contribution F synchronisée, les gains effectifs et les unités du firmware. Comparer à une référence CHIRP de même configuration. Un gain statique ne suffit pas en présence de TPA variable, Anti-Gravity, I-Term Relax, limitations ou filtrage du P en lacet. Si Uff et R sont presque colinéaires, une régression libre sur ces deux signaux ne sépare pas leurs effets.

Si le pilote réagit au vent ou aux oscillations, le terme croisé entre R et V n'est plus nul. Même la correction précédente peut rester biaisée. Une forte cohérence ou des blocs reproductibles ne prouvent pas la causalité. Le suivi mesuré reste utile pour comparer des vols similaires. La sensibilité aux perturbations et les marges nécessitent un modèle ou une excitation indépendante validés.

## 4. Expérience reproductible

Le [banc Python](etude_autotune.py) utilise q = z⁻¹, G = 0,1q³/(1−0,9q), C = 2+0,03/(1−q), D = 2B et F = aB avec B = (1−q)/(1−0,55q). C'est un contre-exemple linéaire pédagogique. À 1 kHz, le retour G(C+D) croise à 39,45 Hz avec 96,03° de marge dans tous les cas. Pour a = 2, F = D et l'inversion brute retrouve exceptionnellement ce retour.

Les entrées sont centrées et réduites, le bruit ajouté en sortie a un écart-type de 0,03, identique entre variantes de chaque entrée. Le balayage logarithmique 1–200 Hz, le bruit blanc et la commande douce filtrée à 5 Hz durent 60 s. Les deux autres stimuli proviennent du manche de roulis rcCommand[0] des plus volumineuses sessions du dépôt, interpolé à 1 kHz. **Toutes les sorties sont simulées.** Ce protocole ne mesure ni les marges des deux drones ni la couverture réelle de leurs consignes PID.

| Stimulus | a | γ² moyen 5–100 Hz | Croisement brut (Hz) | Marge brute | Facteur PI de l'App | Marge PI après correction idéale |
|---|---:|---:|---:|---:|---:|---:|
| Balayage | 0 | 0,998 | 19,17 | 103,92° | 1,280 | 103,92° |
| Large bande | 0 | 0,996 | 19,03 | 104,10° | 1,280 | 104,10° |
| Large bande | 2 | 0,998 | 40,02 | 95,16° | 0,920 | 104,08° |
| Large bande | 4 | 0,998 | 72,51 | 48,92° | 0,767 | 104,05° |
| Doux | 2 | 0,160 | — | — | 1,000 | — |
| Manche good_tune | 2 | 0,314 | — | — | 1,000 | — |
| Manche stock_tune | 2 | 0,410 | 42,58 | 98,46° | 1,000 | 105,55° |

Les valeurs brutes ont été contrôlées avec les fonctions TypeScript officielles sur 13 séries. Seuls les imports FFT et clamp ont été adaptés pour Node. La dernière colonne est expérimentale et suppose C et F connus exactement. Le cas doux avec a = 2 produit un dépassement apparent de 210,87 % contre 0,90 % en large bande pour la même dynamique. C'est la conséquence pratique d'une IFFT insuffisamment contrainte.

**Test de sélection pour vols ordinaires.** Retenir γ² ≥ 0,8 et exiger dans au moins trois quarts temporels sur quatre γ² ≥ 0,7 et une différence complexe au résultat global ≤ 15 % de son module. Avec a = 2, sur 49 fréquences de 5,86 à 99,61 Hz, ce test garde 49 points en large bande, 6 en pilotage doux, 7 pour good_tune et 14 pour stock_tune. Les bandes continues initiales finissent à 99,6, 15,6, 17,6 et 31,2 Hz. Aucun de ces points retenus ne dépasse 10 % d'erreur complexe relative dans cette simulation. Le croisement brut de stock_tune à 42,58 Hz serait donc rejeté. Le balayage unique est lui aussi rejeté car chaque fréquence n'est excitée qu'une fois. Ne pas utiliser ce test pour un CHIRP.

Limites du banc : une seule graine, un seul modèle, bruit indépendant, aucun couplage ni pilote en rétroaction. Les seuils restent exploratoires. Les deux enregistrements 3.1.5 n'ont pas de setpoint direct. Sur 154 317 et 520 342 trames décodées, respectivement 10 333 et 8 768 valeurs de rcCommand[3] excèdent 2 200. Vérifier la prédiction et le signe des champs dans Orangebox avant toute segmentation par gaz. Ces valeurs n'entrent pas dans le test.

### Rejouer depuis la racine du dépôt

Avec Python, NumPy et SciPy, puis facultativement Node 24 et une copie de confiance de [Betaflight App 2026.12.2](https://github.com/betaflight/betaflight-configurator/tree/2026.12.2/src/js/blackbox) contenant fft.ts et spectral_analysis.ts, sur machine little-endian.

```bash
series=$(mktemp -d)
python3 -B doc/etude_autotune.py --logs --export "$series"
node doc/verifier_autotune.mjs /chemin/vers/betaflight-configurator/src/js/blackbox "$series"
```

Sans les journaux, lancer simplement `python3 -B doc/etude_autotune.py`. Un tiret ou NaN indique une absence de franchissement exploitable.

## 5. Implémentation proposée dans pid_tune

1. **Décodage.** Retirer la coupe à 42 champs de [blackbox_log.py](../research/gui/blackbox_log.py#L231-L238). Résoudre les noms par session, comparer les unités et horodatages au visualiseur et découper aux pertes de trames. Préférer setpoint et gyroADC. L'ancienne reconstruction par P de [trace.py](../research/gui/trace.py#L114-L116) réutilise le gyro dans l'entrée, ce qui peut gonfler artificiellement la cohérence. L'étiqueter comme estimation historique.
2. **Sélection.** Isoler Acro, axe, régime, configuration, manœuvres et événements de saturation. Garder les épisodes de propwash pour un diagnostic séparé. Contrôler les corrélations entre axes et éviter de mélanger des régimes distincts. Enregistrer les motifs de rejet.
3. **Mesure.** Publier erreur RMS et quantiles en °/s, gain, phase et cohérence sur la bande validée. Ne jamais réunir des bouts disjoints avant FFT. Pondérer les manœuvres pour qu'une seule figure ne domine pas. Estimer l'incertitude par rééchantillonnage de manœuvres entières. Comparer deux vols sur l'intersection des bandes et des régimes.
4. **Réponse temporelle.** Conserver Wiener comme comparaison. Pour les vols libres ajuster un modèle causal régularisé sur les bandes observées, valider sa prédiction sur des manœuvres distinctes et comparer plusieurs ordres et délais. Si les modèles plausibles divergent sur le pic ou la montée, masquer ces chiffres. Ne pas remplir arbitrairement les fréquences absentes par zéro.
5. **Validation.** Sur des logs modernes appariés par matériel, firmware et configuration, comparer le suivi libre, la voie PI corrigée et la référence CHIRP. Tester plusieurs niveaux de feedforward, régimes et axes. Vérifier l'erreur complexe et les intervalles sur des vols tenus à l'écart. Tant que cette validation manque, afficher les mesures de suivi et les limites de couverture, sans conversion automatique en gains.
