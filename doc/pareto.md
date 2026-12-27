# V11 expérimentale — compromis entre les objectifs de réglage PID

**Résultat.** La V11 identifie un compromis reproductible dans le rejeu du roulis du 7 septembre. Le dépassement simulé diminue de 0,80 point et l'effort D de 0,47 %, au prix d'une hausse de 0,72 % de l'erreur de suivi temporel. Aucun essai en vol ne valide les nouveaux PID. Le Tuning Advisor reste inchangé.

[Optimiseur](../scripts/pareto.py) · [Banc](../scripts/study_pareto.py) · [Résultats détaillés](pareto.csv) · [Visualiseur Qt](../scripts/view_pareto.py) · [Tests](../tests/test_pareto.py) · [Référence V10](identification-multivol.md) · [Généralisation V12](transfer.md)

## 1. Examiner les compromis

Avec l'environnement de développement incluant PySide6, depuis la racine du dépôt sous Linux, lancer

```bash
.venv/bin/python scripts/view_pareto.py
```

Sous Windows, utiliser `.venv\Scripts\python.exe scripts\view_pareto.py`. Cette fenêtre Qt lit le CSV du dépôt hors ligne. Elle est indépendante du logiciel distribué.

Sélectionner un journal cible, un axe et deux critères. Les points indiquent les évaluations sur les sources, avec un gain favorable vers le haut et la droite. Le point 0 représente le réglage de départ. Le tableau compare les huit mesures d'un même candidat avant et après ouverture du vol réservé. Les numéros sont des indices locaux à la grille du profil. Les couleurs signalent les fronts calculés sur huit critères ou trois groupes. Un point peut être dominé sur les deux coordonnées affichées et rester intéressant sur une troisième. Lorsque les étiquettes se chevauchent, un trait indique la position réelle.

## 2. Critères et contraintes

La V11 reprend les trois journaux AOS Mini compatibles de la V10. A désigne le 7 septembre 00, B le 18 septembre 00 et C le 18 septembre 01. Pour chaque axe et chaque cible, les deux autres vols servent de sources. Le banc connaît les réglages demandés. Il fige les fronts et les préférences avant de noter les signaux du vol réservé ou les CHIRP. Les deux FlipMini diffèrent par leur filtrage et les deux autres appareils n'ont qu'un journal chacun. Aucun ne fournit deux sources et une cible compatibles.

La grille, les modèles multi-vol et les contraintes physiques de la V10 sont conservés. Chaque scénario doit garder ses pôles à l'intérieur du cercle unité et au moins 90 % de sa distance radiale initiale au cercle. Le taux de saturation ne doit pas augmenter. Le RMS du terme D peut augmenter de 2 % au plus. Une réponse manquante ou non finie exclut le candidat. Une référence non évaluable exclut le couple entier.

Pour chaque critère, la comparaison au réglage initial se fait dans le même scénario avant de prendre le pire gain parmi les modèles et les sources. Un gain positif indique toujours une amélioration. Les scénarios les plus défavorables peuvent différer d'une colonne à l'autre.

| Champ CSV | Mesure dont la réduction est recherchée | Unité du gain |
|---|---|---|
| tracking | RMSE entre consigne et vitesse simulée en rejeu temporel | % |
| acro | Norme de l'erreur spectrale sur les gestes avec feedforward | % |
| band | Norme de 1 − H pour une injection uniforme entre 5 et 60 Hz | % |
| rise | Temps pour atteindre 90 % d'un échelon, franchissement interpolé | % |
| overshoot | Excès du maximum au-dessus de la consigne | points de l'amplitude |
| tail | RMS du défaut de suivi entre 100 et 500 ms après l'échelon | points de l'amplitude |
| noise | Gain RMS du bruit gyro vers la commande PID entre 30 et 60 Hz | % |
| dterm | RMS du terme D sur les gestes simulés | % |

Les tests d'échelon emploient une consigne unitaire de 500 ms sans feedforward, un collectif de 50 % et des états initiaux nuls. Le dépassement et l'erreur tardive décrivent l'amortissement observé dans ce modèle. Pour le bruit, on applique au modèle linéarisé un bruit de mesure de densité uniforme dans la bande. La norme RMS du transfert K/(1 + G K), avec K le retour PID filtré et G la chaîne physique, estime l'amplification vers la commande. Ce calcul ne mesure ni la température des moteurs ni les vibrations hors bande. La partie au-delà de 45 Hz extrapole la dynamique physique identifiée.

## 3. Fronts et préférences

Une alternative domine une autre si elle est au moins aussi bonne sur chaque objectif et strictement meilleure sur au moins un. L'algorithme compare exhaustivement les candidats admissibles du même couple vol–axe, réglage initial compris. Les égalités restent sur le front si aucune autre solution ne les domine.

Le front complet est peu sélectif sur ce corpus. Le second front regroupe les trois mesures de suivi, les trois mesures d'échelon et les deux mesures de bruit et d'effort D. Chaque groupe prend son plus mauvais gain normalisé. La normalisation divise les gains exprimés en pourcentage par 2 et les gains en points par 1. Le second front sert à explorer les compromis. Il ne remplace pas le premier pour la sélection.

Les préférences utilisent le front complet avec une limite de perte de 2 % par critère relatif et d'un point par critère en points. Ces limites sont des hypothèses exploratoires. Elles n'assouplissent aucune contrainte physique.

- **Équilibre** maximise la moyenne des huit gains normalisés limités à l'intervalle [−1, 1].
- **Suivi** maximise le moins bon gain entre suivi temporel et suivi Acro.
- **Bruit** maximise le moins bon gain entre réduction du bruit et réduction de l'effort D.

Une préférence sans score strictement positif conserve le réglage initial. L'ordre de la grille départage les égalités. Le fichier indique les choix dans `preferences`. Le champ `within` signale le respect des limites de perte à la sélection. Les champs `front` et `compact` indiquent les deux fronts. Les décomptes ci-dessous excluent le réglage initial.

## 4. Résultats sur les vols réservés

| Étape | Alternatives |
|---|---:|
| Grilles des neuf couples vol–axe | 162 |
| Admissibles et non dominées sur huit critères | 29 |
| Non dominées après regroupement | 7 |
| Dans les limites de perte sur le front complet en sélection | 3 |
| Parmi les 29, encore admissibles en test | 13 |
| Parmi les 29, respectant aussi les limites de perte en test | 4 |
| Parmi les trois présélections, respectant encore toutes les limites | 1 |

La V10 exigeait un gain simultané d'au moins 0,1 % sur les trois suivis et s'abstenait neuf fois. La V11 autorise explicitement des compromis. Les 29 alternatives admissibles sont toutes non dominées sur huit critères. Le roulis de C reste indisponible, la projection fréquentielle de référence donnant des valeurs non finies. Les quatre alternatives qui respectent les limites après ouverture de la cible ne peuvent pas servir à refaire la sélection.

| Vol et axe | Préférence | Gain de suivi temporel | Gain de dépassement | Résultat simulé sur la cible |
|---|---|---:|---:|---|
| A, roulis | Équilibre | −0,72 % | +0,80 point | Limites respectées |
| B, roulis | Équilibre | −1,22 % | +1,44 point | Saturation en hausse de 0,00225 point |
| A, lacet | Suivi | −0,74 % | −1,06 point | Dépassement en hausse de plus d'un point |

La préférence Bruit ne sélectionne aucun changement. Même pour le candidat retenu sur A en roulis, le gain de suivi Acro de 0,39 % coexiste avec une dégradation temporelle. La V11 aide à comprendre ce compromis, sans démontrer une amélioration globale ou un bénéfice en vol.

Le test rejoue les gestes actifs du vol réservé sur les modèles sources avec les perturbations V10. Le suivi sur injection est recalculé en remplaçant la réponse initiale par les CHIRP concordants de la cible. Pour l'échelon et le bruit, deux modèles physiques sont ajustés séparément sur la cible après gel des choix (V4 et V6). Ces vérifications restent des simulations contrefactuelles. Aucun réglage candidat n'est exporté vers Betaflight.

## 5. Reproduction

```bash
mkdir -p build
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_pareto.py > build/pareto.csv
cmp doc/pareto.csv build/pareto.csv
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_pareto.py
```

Une cellule vide indique un calcul indisponible ou non effectué. Le banc évalue sur cible toutes les alternatives du front complet, sans modifier les choix. Les colonnes `test_*` reprennent les critères sur cible, `test_admissible` contrôle les contraintes physiques et `test_budget` ajoute les limites de perte.
