# V1 de pid_tune — Retrouver, expliquer et comparer un geste

**Décision proposée.** Le pilote dépose une ou plusieurs Blackbox, retrouve un arrêt qui a rebondi, puis examine les arrêts similaires du même vol ou d’un autre réglage. Chaque résultat renvoie aux signaux qui permettent de le vérifier. Une comparaison reste consultable même si les données sont insuffisantes pour conclure.

[Démo sur 31 paires candidates](arrets_v1.html) · [Calcul reproductible](arrets_v1.py) · [Corpus et limites de l’identification fréquentielle](vols_chirp.md)

## 1. Ce que couvre déjà FPV PID Lab

Audit statique du [dépôt public au commit 76354a0 du 24 juillet 2026](https://github.com/eddycek/fpvpidlab/tree/76354a022b331a9b466727f9a67ba369a12067ac). La lecture a porté sur les modules de calcul, les points d’appel et les composants React. Aucune installation ni connexion à une carte de vol. La version distribuée peut différer. Une absence dans ce périmètre ne garantit aucune exclusivité commerciale.

| Besoin | Comportement observé | Conséquence pour nous |
|---|---|---|
| Guider le réglage | [Trois parcours](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/README.md#L143-L185), profil de machine, style choisi, sauvegardes, application et vérification. Filter Tune utilise notamment les variations de gaz, PID Tune les gestes brusques, Flash Tune un vol ordinaire. | Un assistant en trois étapes et un score de qualité ne suffiraient pas à nous distinguer. |
| Examiner un mouvement | [StepDetector](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/main/analysis/StepDetector.ts#L19-L65) sélectionne les fronts de consigne par dérivée, amplitude, maintien et espacement. [StepResponseChart](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/renderer/components/TuningWizard/charts/StepResponseChart.tsx#L98-L167) permet déjà de parcourir les réponses une à une. | Conserver le contexte avant et après le geste, retrouver ses équivalents, montrer aussi les cas réussis. |
| Mesurer le suivi | [StepResponseStacker](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/main/analysis/StepResponseStacker.ts#L1-L28) sépare les petites et grandes commandes autour de 500 °/s. [TransferFunctionEstimator](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/main/analysis/TransferFunctionEstimator.ts#L140-L225) agrège les spectres avec Hann et recouvrement de 50 %, jusqu’à 8 192 points. La cohérence est résumée dans la bande des manches. [ThrottleTFAnalyzer](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/main/analysis/ThrottleTFAnalyzer.ts) étudie l’effet des gaz. | Wiener, Welch, Bode et découpage par régime constituent des outils de mesure courants. |
| Évaluer un autre réglage | [SystemIdentifier](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/main/analysis/SystemIdentifier.ts#L1-L48) estime une dynamique du second ordre avec retard après inversion du suivi et division par un PID. Le modèle est ajusté entre 2 et 60 Hz sous conditions de qualité. [QuickAnalysisStep](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/renderer/components/TuningWizard/QuickAnalysisStep.tsx#L205-L228) affiche des prédictions de réponses Roll et Pitch. | La simulation existe. Une future différence serait de mesurer sur les vols suivants les erreurs des prédictions, en séparant la voie feedforward. |
| Examiner le bruit | [Sélection de stationnaires et rampes](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/main/analysis/SegmentSelector.ts), [diagnostic mécanique](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/main/analysis/MechanicalHealthChecker.ts#L1-L35) par bruit, asymétrie et commandes moteur. [PropWashDetector](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/main/analysis/PropWashDetector.ts#L1-L24) compare l’énergie autour des baisses de gaz à une référence excluant ces passages. | Afficher des épisodes témoins comparables et l’état des moteurs. Éviter de déduire une panne ou du propwash d’un seul spectre. |
| Expliquer une décision | Les [cartes de recommandation](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/renderer/components/TuningWizard/RecommendationCard.tsx#L76-L119) exposent raison, confiance, mesures, déclencheur et impact. Le [feedforward](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/main/analysis/FeedforwardAnalyzer.ts#L1-L36) tient compte de la liaison radio et des premiers instants de réponse. | Ajouter un lien de chaque constat vers les événements sources, les contre-exemples et les motifs d’exclusion. |
| Vérifier une modification | L’[historique](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/renderer/components/TuningHistory/TuningSessionDetail.tsx#L96-L155) compare spectres, spectrogrammes et réponses. Le [contrôle de qualité](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/renderer/App.tsx#L605-L635) peut inviter à refaire le vol. | La valeur ajoutée serait de comparer des gestes de même forme dans des conditions similaires, avec un résultat par situation. |

### Trois nuances qui changent la priorité

1. **Similarité des vols.** [VerificationMatcher](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/main/analysis/VerificationMatcher.ts#L250-L420) définit des scores globaux. Pour PID, il pondère nombre de gestes (30 %), couverture des axes (35 %) et dispersion relative des amplitudes (35 %). L’adaptateur du résumé estime les comptes par axe et met les amplitudes à zéro. Flash compare gaz, activité des manches et cohérence. Le [document de suivi](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/docs/complete/VERIFICATION_FLIGHT_SIMILARITY.md) annonce le travail terminé, mais je n’ai pas identifié d’appel de ces trois fonctions depuis le parcours applicatif hors tests. Comparer les résumés reste différent d’associer deux extraits horodatés.
2. **Optimisation bayésienne.** Le [calcul de suggestion](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/main/analysis/PIDAnalyzer.ts#L593-L598) demande au moins trois observations. Le [gestionnaire PID](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/src/main/ipc/handlers/analysisHandlers.ts#L245-L257) transmet undefined à cet emplacement. La présence du module ne suffit pas à démontrer l’apprentissage automatique en utilisation courante.
3. **CHIRP.** Le [document dédié](https://github.com/eddycek/fpvpidlab/blob/76354a022b331a9b466727f9a67ba369a12067ac/docs/CHIRP_FLIGHT_ANALYSIS.md) indique un projet. La comparaison de la même machine en CHIRP et en pilotage libre est un axe de recherche pour pid_tune. Nos mesures sont encore trop limitées pour en faire une promesse de réglage.

## 2. Vérification sur les sept vols

Exécuter `python3 -B doc/arrets_v1.py` depuis la racine avec NumPy, SciPy et blackbox_decode dans le PATH. Le script régénère la démo autonome. Il utilise les conventions haute résolution de ces sept fichiers. Il ne fait pas partie du décodeur de production.

Un arrêt candidat est un retour de la consigne à ±40 °/s pendant au moins 60 ms après un pic ≥ 150 °/s dans les 150 ms précédentes. Pas d’inversion forte avant le retour, garde de 250 ms par axe. Sur ±150 ms, le drone doit être armé, hors Angle, Horizon et CHIRP, sans intervalle supérieur à 1 ms. Il s’agit d’arrêts de consigne, pas de figures complètes reconnues. Un même mouvement peut toucher plusieurs axes.

| Vol | Candidats | Dont gaz toujours > 5 % |
|---|---:|---:|
| AOS Mini 07/09 | 16 | 0 |
| Apex 5 | 23 | 1 |
| Flip Mini 07/09 | 11 | 0 |
| Flip Mini 08/09 | 13 | 1 |
| AOS Mini 18/09 vol 00 | 13 | 1 |
| AOS Mini 18/09 vol 01 | 26 | 1 |
| KayouMini | 0 | 0 |
| **Total** | **102** | **4** |

Les gaz proviennent de setpoint[3]. Un passage sous 5 % ne signifie pas que les moteurs s’arrêtent. Il faut observer les sorties moteur et les eRPM avant de conclure sur l’autorité restante.

Appariement exploratoire sans réutilisation au sein d’une comparaison. Même axe et même sens, écart d’amplitude relatif au plus grand pic ≤ 20 %, temps pic-retour à 30 ms près et gaz moyens des 150 ms précédentes à 10 points près. Affectation au coût normalisé minimal. Le test strict divise ces trois tolérances par deux. Aucune mesure de réponse gyro n’entre dans la sélection.

| Vols comparés | Paires | Test strict |
|---|---:|---:|
| AOS 07/09 et 18/09 vol 00 | 7 | 6 |
| AOS 07/09 et 18/09 vol 01 | 8 | 7 |
| AOS 18/09 vols 00 et 01 | 8 | 7 |
| Flip Mini 07/09 et 08/09 | 8 | 6 |
| **Total** | **31** | **26** |

Les 31 paires ne sont pas indépendantes. Les mêmes gestes AOS peuvent être utilisés face à deux vols différents. L’identité de la machine est présumée à partir du nom dans le corpus. Le matériel, la batterie et les conditions réelles restent à confirmer. Les deux premiers vols AOS ont les mêmes triplets PID, utiles pour évaluer la variabilité. La répétition du nom ne garantit pas des paramètres identiques.

**Limite de la démo.** Elle affiche les courbes et les temps réels, sans annotation de vérité terrain. Le taux de détection, les faux positifs et la pertinence des paires restent à mesurer. Les pics plafonnés à la limite des rates peuvent rendre le temps pic-retour ambigu. La V1 devra utiliser la forme de la décélération et les autres axes, segmenter les régimes moteur et signaler les corrections du pilote.

## 3. Périmètre recommandé par ordre de livraison

### P0 — Un pilote, un vol, un événement vérifiable

1. **Importer localement.** Déposer un ou plusieurs BBL/BFL, séparer les sessions, afficher machine, firmware, fréquence mesurée, unités, lacunes, modes et champs disponibles. Les capacités indisponibles ont un motif précis. Aucun besoin de brancher la carte.
2. **Retrouver un geste.** Chronologie de trois familles observables, arrêts de rotation, inversions et variations rapides de gaz. Détecter d’abord les arrêts. Distinguer bas régime, régime maintenu et reprise de gaz. Afficher aussi les gestes sans anomalie. Un événement ouvre le signal à son horodatage réel.
3. **Expliquer un arrêt.** Courbes synchronisées consigne, gyro, erreur, P/I/D/F, gaz et commandes moteur. Marquer la première nouvelle consigne pour éviter d’attribuer au drone une correction du pilote. Mesurer rotation résiduelle en degrés, pic inverse en °/s et temps de retour dans une tolérance documentée. Indiquer « observation interrompue » si la nouvelle commande arrive trop tôt.
4. **Montrer un témoin.** Sur « comparer ce geste », chercher d’abord dans le même vol un geste semblable par l’entrée et le régime. Montrer les deux tracés à la même échelle, leur superposition, les critères communs et les écarts. Ne pas étirer le temps de la réponse gyro. À défaut de témoin, montrer les critères bloquants. Permettre de corriger les étiquettes et d’exclure un cas.

**Démonstration attendue.** Depuis un arrêt à gaz bas, ouvrir un geste témoin, localiser le début de l’écart, voir si une nouvelle commande ou une limite moteur intervient avant le rebond, puis partager le passage avec ses deux horodatages. Aucune cause automatique si les signaux ne permettent pas de départager les hypothèses.

### P1 — Deux configurations, une comparaison contrôlable

5. **Comparer des conditions communes.** Diff des réglages et contrôles de configuration, batterie, régime, amplitude, axe, sens et activité des autres axes. Chaque paire peut être inspectée et retirée. Les critères sont fixés avant consultation du résultat. Afficher séparément le nombre de candidats, de paires, de vols et de rejets par motif.
6. **Statuer par situation.** Afficher les différences appariées, leur dispersion et la sensibilité aux tolérances. Avec un seul vol par configuration, rester descriptif. Avec assez de vols indépendants, estimer l’incertitude par rééchantillonnage de vols, puis de manœuvres. Valider le seuil d’effet utile sur des répétitions à réglage inchangé. Afficher « indéterminé » si l’effet dépend d’une paire, si les critères modifient le verdict ou si les régimes ne se recouvrent pas.
7. **Dire ce qui manque.** Par axe et par régime, montrer le nombre de gestes utilisables, les limites de couverture, les champs manquants et les conditions non comparables. Exporter un rapport HTML local contenant les extraits retenus et exclus, sans coordonnées GPS par défaut.

### Critères avant diffusion

- Sur des événements annotés indépendamment, mesurer précision et rappel séparément par classe, axe et régime. Viser initialement 90 % de précision pour les arrêts affichés comme certains. Décider du rappel acceptable après annotation. Tester sur une machine tenue à l’écart.
- Rejouer les sept journaux, vérifier les unités avec un second décodeur, garantir qu’aucun événement ordinaire ne chevauche un balayage ou une lacune.
- Tester l’appariement sur doublons, vols sans recouvrement et sessions aux PID inchangés. Vérifier la symétrie A/B, l’absence de doublons et la stabilité aux seuils. Aucun verdict global sur les seules 31 paires.
- Une donnée absente, une observation tronquée ou un log tranquille ne doivent jamais produire un zéro de performance fictif. KayouMini est le cas de test de repli vers des mouvements plus lents.
- Pour chaque constat, pouvoir retrouver le fichier, le temps, les unités, les extraits et la règle. Vérifier qu’un pilote peut identifier le passage et son témoin sans lire une documentation de théorie du contrôle.

### Hors V1

Reconnaissance de figures complètes comme Split-S et Powerloop, diagnostic de panne par moteur, apprentissage du style, estimation de la marge de phase en vol libre, simulation générale, assistant conversationnel et écriture de gains sur la carte. Garder les spectres et CHIRP comme outils de validation et de contexte. Réexaminer la simulation lorsque les prédictions pourront être vérifiées sur des vols indépendants.
