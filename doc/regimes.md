# V29 expérimentale — variations de PID selon les conditions de vol

[Modèles](../scripts/regimes.py) · [Banc](../scripts/study_regimes.py) · [Tests](../tests/test_joint_regimes.py) · [V28](joint_loop.md) · [LPV et optimisation robuste V30](lpv.md)

**Décision.** Sur les trois AOS Mini, la variante locale seule obtient la plus petite erreur médiane sur la variation de réponse. Elle bat la prédiction de variation nulle dans les huit comparaisons avec changement de PID. Le gain vient surtout du retour depuis le profil réduit. La prédiction du gyro en vol ordinaire régresse. Le corpus ne permet pas de valider des recommandations numériques dans le Tuning Advisor.

## 1. Modélisation des non-linéarités

Le banc réutilise les calculs de [quad.py](../scripts/quad.py) à la cadence du journal. Les facteurs P et D suivent l’atténuation selon les gaz (TPA), avec la correction anti-gravité sur P. Si le plafond D-Max dépasse D, le modèle reconstruit sa modulation à partir de l’accélération filtrée et du feedforward. Au changement de profil, il conserve le plafond et recalcule D effectif. Il remet à l’échelle les contributions P, I et D enregistrées, puis applique la limite de somme PID et la compression du différentiel moteur.

La pente locale est nulle au seuil de saturation ou au-delà. Ailleurs elle suit le facteur de compression du mixer. Les facteurs moyens de chaque fenêtre sont divisés par la moyenne d’apprentissage correspondante afin de tenir compte des corrections déjà présentes dans les traces. Chaque réponse fréquentielle utilise ainsi un point de fonctionnement fixe. Ce calcul ne reproduit pas l’évolution échantillon par échantillon du firmware après modification des gains.

Seul **8.bbl** active D-Max (44 vers 47 en roulis, 47 vers 50 en tangage). Les trois AOS Mini ont des plafonds nuls. La pente moyenne minimale des groupes est de 0,9998. L’effet de la saturation est donc très peu éprouvé. Des tests synthétiques sollicitent séparément TPA, D-Max, écrêtage et compression.

## 2. Identification locale

Sur chaque fenêtre Acro de 1 024 points, le banc calcule les gaz moyens, le régime mécanique moyen des quatre moteurs et le logarithme de 1 plus la valeur efficace de la dérivée de consigne sur les trois axes. Il centre et réduit chaque variable sur l’apprentissage. Les terciles de leur moyenne définissent trois niveaux d’activité. Chacun reçoit son propre ajustement conjoint V28. Le repli sur le modèle global prévu sous douze fenêtres n’a servi dans aucun des 21 groupes locaux.

Les groupes de deux secondes de reste 0 à 2 modulo cinq servent à apprendre, ceux de reste 4 au test. Les huit fenêtres d’apprentissage les plus proches dans les trois variables fournissent les facteurs de commande du test. Le régime moteur observé conditionne ces prévisions rétrospectives. Les fenêtres de test ne fournissent ni gyro ni termes PID au prédicteur. Le banc mesure leurs erreurs relatives de spectre gyro et moteur entre 5 et 60 Hz.

Pour chaque transfert AOS, le banc réapprend sur tous les gestes ordinaires de la source. Il simule les deux profils sur la même distribution de fenêtres source et moyenne les réponses complexes sans feedforward. Seuls les PID de la cible interviennent. Les courbes sont figées avant lecture des CHIRP. L’erreur sur ΔH est 100 × ‖ΔH prédit − ΔH mesuré‖ / ‖ΔH mesuré‖ sur les fréquences communes valides. Une variation prédite nulle donne 100 %.

| Variante | Gyro médian, 21 cas | Moteurs médians, 21 cas | Erreur médiane sur ΔH | Meilleur que zéro | Erreur absolue moyenne du gain de suivi |
|---|---:|---:|---:|---:|---:|
| Conjointe V28 | 47,52 % | 77,31 % | 83,76 % | 6/8 | 3,99 points |
| Non-linéarités seules | 47,44 % | 77,46 % | 83,35 % | 6/8 | 4,05 points |
| Modèles locaux seuls | 50,74 % | 75,52 % | 73,50 % | 8/8 | 3,47 points |
| Combinaison | 50,73 % | 75,46 % | 73,91 % | 8/8 | 3,50 points |

Les quatre variantes retrouvent le sens du changement de suivi dans les huit cas. L’erreur médiane des modèles locaux seuls passe de 103,35 % à 71,44 % par rapport à la V28 quand on quitte le profil réduit. Dans l’autre sens elle augmente de 68,09 % à 73,50 %. Les huit cas réutilisent un seul vol au profil réduit, deux axes et les deux directions. Le choix de la meilleure variante après observation de ces résultats reste exploratoire.

[Erreurs locales](regime_local.csv) · [Conditions et facteurs par groupe](regime_support.csv) · [Transferts de PID](regime_changes.csv)

## 3. Incertitude structurelle de la combinaison

Le premier essai comparait des rapports d’erreur de suivi de gestes différents. Les faibles dénominateurs produisaient des marges allant jusqu’à 717 points. Le banc retient une comparaison du même changement de profil sur deux vols.

- La sensibilité aux données source reprend le jackknife V28 sur cinq blocs chronologiques.
- Le troisième AOS, distinct de la source et de la cible, simule les mêmes deux profils sur cinq réajustements retirant chacun un bloc. On conserve le 90e percentile des écarts absolus de gain avec la prédiction source.
- La marge structurelle est le maximum de cet écart et du plus grand désaccord entre la combinaison et les trois autres variantes sur la source. Ces écarts sont calculés avant lecture des CHIRP sur toute la bande. La marge finale est la racine de la somme des carrés de la marge structurelle et de l’erreur standard jackknife.

Les extrêmes des cinq réajustements source encadrent **2 mesures sur 8**. La plage ajustée les couvre toutes, avec des demi-largeurs atteignant 46 points. Le critère de direction exige un profil témoin différent sur l’axe et une plage excluant zéro. Seuls deux cas sur huit passent, tous deux pour le même transfert, dont un à seulement 0,03 point de zéro.

Cette plage mesure des désaccords entre modèles. Elle ne constitue pas un intervalle de confiance calibré. Les réajustements se recouvrent, les modèles peuvent partager le même biais et les simulations de profils identiques ne captent pas la dispersion naturelle entre vols. Les dix contrôles sans changement sur l’axe sont conservés dans les CSV. Il faut d’autres profils et d’autres vols indépendants pour évaluer la couverture hors corpus.

[Marges et témoins par transfert](regime_uncertainty.csv)

## Reproduction depuis la racine

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python -W error::RuntimeWarning scripts/study_regimes.py
OPENBLAS_NUM_THREADS=1 PIDCORE_CORPUS=1 .venv/bin/pytest -q -W error::RuntimeWarning tests/test_joint_regimes.py tests/test_joint_loop.py
```

Le banc écrit les quatre CSV dans build/. Les tests recalculent les résultats, vérifient la séparation des vols et comparent les références locales et les changements de profil au banc V28.
