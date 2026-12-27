# V28 expérimentale — identifier ensemble le drone et le contrôleur

[Modèle](../scripts/joint_loop.py) · [Banc](../scripts/study_joint_loop.py) · [Tests](../tests/test_joint_loop.py) · [V27](adaptive.md) · [Modèles locaux V29](regimes.md)

**Décision.** Sur les huit comparaisons AOS Mini avec changement de PID, l’ajustement conjoint réduit l’erreur complexe médiane de 94,88 % à 83,76 % face à la MIMO directe V26. Il sous-estime systématiquement l’amplitude du changement de suivi. L’incertitude mesurée sur la source ne couvre pas ce biais. Le Tuning Advisor reste inchangé.

## 1. Identification conjointe

La V27 a montré la fragilité d’un ajustement évalué avec les commandes moteur enregistrées. Ici, à partir de la consigne pilote R, le modèle prédit simultanément le différentiel moteur U et la vitesse gyro Y entre 5 et 60 Hz. Pour la réponse moteur–vitesse G, le contrôleur K = P + I + D et le feedforward F, les équations sont

    U = (Id + K G)⁻¹ (P + I + F) R
    Y = G U

Le point de départ est la réponse directe V26, intégrée avec la différence discrète utilisée à l’identification. Les termes P, I, D et F sont estimés sur les traces séparées, avec la conversion du mixer source. L’optimisation par axe ajuste ensemble le gain de G, son retard et les quatre facteurs du contrôleur. Elle conserve le pôle et le terme de réaction du lacet. Les coefficients sont des corrections effectives du modèle, sans interprétation directe en réglages Betaflight.

Les échelles des corrections logarithmiques de G, P, I, D et F valent 0,6, 0,2, 0,3, 0,3 et 0,3. L’échelle du décalage temporel vaut 1 ms. Chaque correction est bornée à deux échelles, avec retard total positif ou nul. La recherche par coordonnées pénalise la somme des corrections normalisées au carré avec un facteur 0,01. Elle ne garantit ni unicité des paramètres ni stabilité en dehors de la bande étudiée.

## 2. Erreur de prédiction et perturbations

Chaque variante effectue trois passes de minimisation de la somme des énergies résiduelles relatives du gyro et des moteurs. Les régressions complexes sur R et sa puissance permettent de calculer la partie de cette erreur qui dépend des paramètres. La variante « colored » estime après chaque passe utile la puissance des résidus par fréquence, axe et sortie. Elle la lisse sur cinq fréquences et ajoute 5 % de sa moyenne avant pondération inverse. Cette approximation diagonale ne sépare pas les perturbations aérodynamiques, le bruit des capteurs et les défauts de modélisation.

Les sept vols fournissent des fenêtres Acro disjointes hors CHIRP. Les groupes de deux secondes de reste 0 à 2 modulo cinq servent à apprendre, ceux de reste 4 au test local. Le reste 3 est inutilisé. Les erreurs locales sont les médianes de 21 rapports de normes spectrales en pourcentage. Elles portent sur les sorties prédites depuis la consigne et ne sont pas directement comparables aux erreurs d’accélération de la V27.

| Modèle | Gyro local | Moteurs locaux | Erreur médiane sur ΔH | Meilleur que zéro | Sens du suivi | Erreur absolue moyenne du gain |
|---|---:|---:|---:|---:|---:|---:|
| Direct V26 | 46,30 % | 78,40 % | 95,30 % | 6/8 | 8/8 | 4,21 points |
| MIMO V26 | 46,30 % | 78,27 % | 94,88 % | 6/8 | 8/8 | 4,19 points |
| Conjoint | 47,52 % | 77,31 % | 83,76 % | 6/8 | 8/8 | 3,99 points |
| Conjoint pondéré | 47,77 % | 77,23 % | 84,70 % | 6/8 | 8/8 | 4,08 points |
| Sélection sur témoin | — | — | 83,76 % | 6/8 | 8/8 | 3,99 points |

[Paramètres et erreurs locales](joint_local.csv) · [Comparaisons par profil](joint_changes.csv)

## 3. Sélection sur vol témoin et incertitude

Pour chaque paire AOS orientée, les modèles sont réajustés sur toutes les fenêtres ordinaires de la source. Le troisième vol sert de témoin. Le score est la moyenne des erreurs relatives gyro et moteur des trois axes sur ce témoin, après adaptation des facteurs P, I et D au rapport des gains. La cible fournit uniquement ses PID. Le banc fige les courbes d’injection sans feedforward avant de charger les CHIRP de référence. Sur les fréquences communes valides, l’erreur vaut 100 × ‖ΔH prédit − ΔH mesuré‖ / ‖ΔH mesuré‖. Une prédiction de variation nulle donne 100 %. Le sens concerne la réduction relative de ‖1 − H‖.

Les deux vols suffixés 00 ont les mêmes PID. Le 01 du 18 septembre réduit P, I et D en roulis et tangage. Les quatre transferts avec changement choisissent le modèle conjoint. Les deux transferts sans changement choisissent respectivement le modèle direct et le modèle pondéré. La sélection n’apporte donc aucun gain sur le conjoint seul dans les huit cas modifiés.

| Direction | Rôle du témoin | Cas | MIMO V26 | Sélection V28 |
|---|---|---:|---:|---:|
| Vers le profil réduit | Même profil que la source, répétabilité seulement | 4 | 74,06 % | 68,09 % |
| Depuis le profil réduit | Autre profil que la source | 4 | 104,92 % | 103,35 % |

Les deux échecs face à zéro concernent le roulis depuis le profil réduit. Les huit cas partagent un même vol, avec deux axes et les deux directions. Les balayages ont déjà servi aux études précédentes. Le résultat reste exploratoire.

Pour le modèle sélectionné, le banc réestime les paramètres cinq fois en retirant successivement un cinquième des groupes chronologiques de la source. Il rapporte le minimum, le maximum et l’erreur standard jackknife approximative (écart type population multiplié par √4) du gain de suivi prédit. La médiane de cette erreur standard vaut 1,14 point. **Une seule mesure sur huit se situe entre les extrêmes.** Cette plage décrit la sensibilité aux données source, sans inclure les erreurs structurelles, la sélection du modèle ou la variabilité du vol cible. Elle ne constitue pas un intervalle de confiance calibré.

[Scores sur témoins](joint_selection.csv) · [Sensibilité par retrait de blocs](joint_spread.csv)

## Reproduction depuis la racine

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python -W error::RuntimeWarning scripts/study_joint_loop.py
OPENBLAS_NUM_THREADS=1 PIDCORE_CORPUS=1 .venv/bin/pytest -q -W error::RuntimeWarning tests/test_joint_loop.py tests/test_adaptive.py tests/test_instrumental.py
```

Le banc écrit les quatre CSV dans build/. Les tests recalculent les résultats, contrôlent la séparation des vols et comparent les références directes et MIMO aux valeurs V26.
