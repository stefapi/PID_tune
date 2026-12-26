# Suivi consigne → gyro en vol libre

## Diagnostic sur le corpus

Le [calcul actuel](../src/pid_tune/analysis/response.py) donne un transfert partiel sur les 21 couples vol/axe modernes et refuse les 21 échelons. Ce constat vaut pour les portions Acro hors CHIRP des sept vols du dépôt. Les deux journaux Betaflight 3.1.5 n’ont pas la consigne directe. La commande radio brute ne la remplace pas sans connaître la transformation des manches, les rates et le lissage.

Rejouer depuis la racine avec le [script de diagnostic](../scripts/diagnose_response.py). Il utilise le cache local dans `build/response-audit`. Des fichiers peuvent être passés en arguments. Le [CSV détaillé](diagnostic-welch-wiener.csv) contient les résultats par axe, y compris les motifs des six axes historiques.

```sh
.venv/bin/python scripts/diagnose_response.py > build/diagnostic.csv
```

La sélection couvre le vol entier, sans filtre utilisateur. Les fenêtres proviennent de [tracking](../src/pid_tune/analysis/tracking.py), avec les coupures, les frontières de mode et la vérification d’horloge de l’application. En sélection manuelle, les filtres de gaz, de sens ou d’amplitude éliminent chaque paire de trames hors critère. Ils peuvent fragmenter un long vol en intervalles trop courts. À 2 kHz il faut 1 024 trames par fenêtre et au moins 3,328 s continues pour 12 fenêtres à 50 % de recouvrement, ou davantage de temps cumulé si plusieurs segments contribuent.

### Jusqu’où le transfert est-il continu depuis zéro ?

| Vol | Fenêtres par axe | Roulis (Hz) | Tangage (Hz) | Lacet (Hz) |
|---|---:|---:|---:|---:|
| 20250907_aosmini_00 | 417 | 1,96 | 7,82 | 1,96 |
| 20250907_apex5_00 | 613 | 11,73 | 15,65 | 3,91 |
| 20250907_flipmini_00 | 435 | 3,90 | 9,76 | 3,90 |
| 20250908_flipmini_00 | 591 | 1,95 | 1,95 | 3,90 |
| 20250918_aosmini_00 | 611 | 5,87 | 9,78 | 3,91 |
| 20250918_aosmini_01 | 747 | 5,87 | 7,82 | 3,91 |
| 8.bbl | 301 | 9,86 | 9,86 | 9,86 |

La médiane atteint 5,87 Hz. Cette valeur mesure la couverture de l’identification. Elle ne donne ni la fréquence de coupure du drone ni celle d’un filtre. La résolution est proche de 1,96 Hz. Les fréquences acceptées après un trou restent disponibles pour Welch. Wiener exige une bande continue jusqu’à 80 Hz au minimum puis une couverture de 1 / temps de montée en secondes. Ces critères sont propres à l’application.

- Le **premier trou** vient de la dispersion entre blocs dans 14 cas et de la cohérence dans 7 cas. Le test exige que trois quarts temporels sur quatre atteignent une cohérence de 0,70, un apport d’entrée suffisant et un transfert complexe à moins de 15 % du global. Une seule manœuvre énergique peut dominer la moyenne et être absente des autres blocs.
- Sur **840 raies positives jusqu’à 80 Hz**, 72 passent, 505 manquent de puissance de consigne, 223 échouent sur la cohérence et 40 sur les blocs. Les motifs sont exclusifs par ordre de test. Les raies et axes sont corrélés, ces effectifs ne constituent pas des essais indépendants.
- Près de 80 Hz, la puissance relative médiane atteint −67,87 dB pour un seuil de −50 dB. La cohérence quadratique médiane vaut 0,0016 et le maximum 0,0351 pour un seuil de 0,80. Une bonne cadence d’enregistrement ne crée aucune excitation. Une faible cohérence peut provenir de perturbations, de couplages, de bruit ou de variations de régime. Elle ne permet pas de trancher entre ces causes.

### Essais de sensibilité

1. Conserver uniquement la cohérence quadratique ≥ 0,80 donne une bande continue médiane de 9,78 Hz et un maximum de 21,51 Hz. Garder uniquement le seuil relatif de puissance donne au mieux 44,98 Hz. Supprimer le vote entre blocs ne résout donc pas le problème.
2. Retirer la moyenne de chaque fenêtre avant Hann donne le même total de 112 raies positives passant puissance et cohérence avant vote. Le centrage reste utile pour étudier les fluctuations, mais le gain à zéro doit alors être estimé séparément. Les sondes recalculent les spectres sur les mêmes fenêtres selon les principes de [Welch](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.welch.html) et de [cohérence quadratique](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.coherence.html).
3. Classer les fenêtres par énergie de consigne centrée entre 5 et 30 Hz, garder le quart le plus actif, puis comparer à autant de fenêtres régulièrement espacées. Le nombre médian de raies cohérentes passe de 5 à 6. Le résultat progresse sur 9 axes, reste identique sur 8, régresse sur 4. Le quart calme donne une médiane de 0. Le meilleur bord continu actif atteint 25,42 Hz. Cette sonde utilise la cohérence seule et le recouvrement réduit l’indépendance des fenêtres.
4. Injecter dans l’inversion actuelle un transfert idéal de gain 1 et de retard pur de 3 ms arrondi à la trame, avec Sxy = Sxx × H et les 21 spectres réels de consigne. Aucun bruit de sortie n’est ajouté. La régularisation puis la troncature de la réponse circulaire à sa moitié causale donnent un plateau médian de 0,728. Le rapport pic / médiane du dernier quart sur 100 ms suggère un faux dépassement médian de 6,17 % après renormalisation. Multiplier la régularisation par dix déplace la courbe de 21,76 % du gain unitaire en médiane. Ce test isole le biais de l’inversion. Les garde-fous bloquent effectivement la publication de ces valeurs.

## Évolutions proposées

**1. Séparer la disponibilité de chaque résultat.** Afficher la durée utilisable, le nombre de fenêtres, les bandes retenues et le premier motif de rupture. Préserver les données de suivi temporel, puis afficher gain, phase et cohérence sur les seules bandes valides. Une raie isolée reste un point. Aucune interpolation à travers les trous. Rendre les valeurs de cohérence rejetées inspectables avec leur motif. Afficher l’échelon dans un état indépendant.

**2. Évaluer la répétabilité sur des manœuvres comparables.** Détecter les changements de consigne par leur énergie avant de consulter le gyro, regrouper les fenêtres recouvrantes du même geste et conserver le contexte avant/après. Distinguer gaz, inversions, multi-axes et saturation. Comparer les estimations complexes par geste, mesurer le poids de chaque geste dans Sxx et recalculer le transfert en retirant successivement chaque geste. Afficher la dispersion et le nombre effectif de gestes. Si un seul geste domine, limiter l’affichage à l’observation locale. Valider les seuils sur des vols tenus à l’écart. Un meilleur score sur les seuls segments choisis ne suffit pas.

**3. Proposer une mesure utile même sans échelon.** Sur les manœuvres tenues à l’écart, mesurer l’erreur RMS, le retard apparent par pente de phase sur bande cohérente suffisamment étendue et le rebond après relâchement si la consigne se stabilise. Conserver la commande réellement mesurée et le gyro superposés. Le feedforward contribue au transfert et le retard apparent dépend de la bande. Ne pas convertir ces mesures en marge de phase ou en réglage de gain.

**4. Tester une identification causale avant de publier des chiffres rapides.** Comparer le Wiener actuel à un [modèle FIR régularisé](https://www.mathworks.com/help/ident/ref/impulseest.html) ajusté sur les signaux temporels par segments sans franchir les trous. Limiter l’ordre par l’excitation disponible. Choisir la pénalisation de lissage et la durée sur des gestes distincts de ceux du test final. Vérifier la [prédiction hors apprentissage](https://www.mathworks.com/help/ident/ug/validating-models-after-estimation.html), les résidus, le gain lent et la stabilité des métriques selon les choix de modèle. Deux modèles qui prédisent aussi bien le gyro mais donnent des pics différents doivent conduire à un refus du pic. Un bon score basse fréquence ne valide pas l’extrapolation haute fréquence.

**5. Qualifier avec la 0.5.** Rejouer les consignes réelles sur des systèmes connus avec délais, amortissements, bruit et saturations variables. Mesurer erreurs et faux positifs par métrique. Sur données réelles, isoler les répétitions CHIRP et vérifier le point d’injection et le chemin feedforward avant toute comparaison. Restreindre les écarts aux fréquences communes et aux transferts équivalents. Les sept enregistrements modernes mêlent les deux modes. La généralisation à des vols ordinaires indépendants reste à vérifier.
