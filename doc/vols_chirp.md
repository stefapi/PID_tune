# Comparaison CHIRP et pilotage libre dans sept Blackbox

[Manifeste des fichiers publics et empreintes SHA-256](vols_chirp.sha256) · [Calcul](vols_chirp.py) · [Résultats par axe](vols_chirp.csv)

Les six premiers vols viennent de [pichim](https://github.com/pichim/bf_controller_tuning), le dernier de [SebGalina](https://github.com/SebGalina/betaflight-chirp-core). Chaque enregistrement contient deux séries roulis, tangage, lacet. Les comparaisons restent internes à chaque enregistrement. Les profils changent entre certains vols du même appareil. La date de compilation du KayouMini est le 2 juin 2026, son horloge de vol est invalide.

| Fichier | Durée (s) | Hors CHIRP brut (s) | Fin du dernier CHIRP (s) | ff_weight |
|---|---:|---:|---:|---|
| 20250907_aosmini_00.bbl | 253,6 | 119,3 | 176,8 | 0/0/0 |
| 20250907_apex5_00.bbl | 297,2 | 168,3 | 185,2 | 0/0/0 |
| 20250907_flipmini_00.bbl | 246,8 | 114,0 | 172,0 | 0/0/0 |
| 20250908_flipmini_00.bbl | 284,9 | 154,1 | 182,5 | 0/0/0 |
| 20250918_aosmini_00.bbl | 301,0 | 169,6 | 253,7 | 0/0/0 |
| 20250918_aosmini_01.bbl | 329,3 | 193,5 | 287,7 | 0/0/0 |
| 8.bbl (KayouMini) | 203,9 | 78,9 | 188,7 | 80/84/84 |

Les temps du tableau proviennent des horodatages depuis la première trame, pauses incluses. Dans le CSV, chirp_s est la durée échantillonnée estimée par comptage, hors lacunes. Les passages hors CHIRP incluent des transitions et du vol stationnaire. Ils ne constituent pas des vols indépendants.

## Méthode

- Décodeur local blackbox_decode du 13 janvier 2019, sorties brutes. Vérification du nom des champs, de la croissance des horodatages, des six balayages et de la phase debug[0]. Aucune trame déclarée indécodable, mais il existe des lacunes, et un second décodeur serait utile pour confirmer les valeurs. Le bit 6 de flightModeFlags repère CHIRP. L'axe est déterminé par la consigne dominante, car debug[1] ne code pas l'axe de façon fiable dans ces versions. Les champs gyroADC et setpoint sont en haute résolution.
- Welch, Hann symétrique, 1 024 points, 50 % de recouvrement, cadence mesurée proche de 2 kHz. Exclusion des fenêtres dont la durée indique un trou. Référence complexe moyenne des deux balayages, avec cohérence ≥ 0,8 chacun et écart relatif entre eux ≤ 15 %. Ce contrôle ne garantit pas une référence exacte.
- Sélection all hors CHIRP avec garde d'une seconde de chaque côté, appareil armé, ni Angle ni Horizon, phase nulle et gaz > 5 %. Sélection moderate exploratoire supplémentaire avec gaz entre 12 et 45 %, consignes sous 400 °/s en valeur absolue et écart-type de consigne sur l'axe > 6 °/s. Ces seuils ont été explorés sur le corpus même.
- Entre 5 et 100 Hz, cohérence globale ≥ 0,8 et au moins trois quarts chronologiques des fenêtres avec cohérence ≥ 0,7 et réponse complexe à moins de 15 % du résultat global. Les fenêtres se chevauchent, ces tests ne sont pas des intervalles de confiance.
- L'écart est la médiane de 100 × |H_libre/H_CHIRP − 1| sur les seules fréquences retenues. La sélection est figée avant correction. Une case vide indique une couverture insuffisante. La correction expérimentale ajoute axisF/(Kp + Ki/s) à la consigne dans le domaine fréquentiel, avec les [échelles du firmware](https://github.com/betaflight/betaflight/blob/db7df6e48/src/main/flight/pid.h#L46-L47) et le [facteur de lacet](https://github.com/betaflight/betaflight/blob/db7df6e48/src/main/flight/pid_init.c#L395-L405). Elle néglige notamment TPA variable et I-Term Relax.

## Interprétation

Sur KayouMini, les fréquences 5,9, 7,9 et 9,9 Hz passent les tests sur les trois axes en sélection all. La correction réduit l'écart sur chaque axe. Un seul appareil avec feedforward actif, des fréquences voisines et deux balayages par axe restent insuffisants pour généraliser. Aucun croisement ni gain PID n'est déduit.

Sur les six vols sans feedforward, aucune fréquence ne passe tous les critères en sélection all. La sélection moderate donne au moins un point dans 8 des 18 couples vol-axe. Sur apex5 en lacet, quatre points entre 5,9 et 11,7 Hz donnent 4,41 % d'écart médian. Il faudrait des vols indépendants pour évaluer la sélection, notamment des passages répétés de pilotage actif à gaz comparables.

## Reproduction

Les sept [journaux Blackbox originaux](../data/blackbox/chirp/) sont inclus dans le dépôt. Le script vérifie leur empreinte SHA-256 avant décodage. Depuis la racine du dépôt, avec Python 3, NumPy et `blackbox_decode` dans le PATH, lancer la comparaison hors ligne.

```bash
python3 -B doc/vols_chirp.py > /tmp/vols_chirp.csv
```

Un dossier différent peut être passé en argument. L’option `--download` récupère les fichiers manquants depuis les versions référencées dans le manifeste.
