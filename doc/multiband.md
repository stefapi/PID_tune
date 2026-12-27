# V31 expérimentale — optimisation multibande par axe et par groupe de vols

[Optimiseur](../scripts/multiband.py) · [Banc](../scripts/study_multiband.py) · [Tests](../tests/test_multiband.py) · [V30](lpv.md) · [Marges et incertitude V32](loop_margins.md)

**Décision.** Aucun candidat ne passe à la fois la recherche dense et le contrôle sur les données réservées. Les modèles du vol AOS Mini du 7 septembre révèlent un pic de sensibilité entre les points de fonctionnement de la grille initiale. Le Tuning Advisor reste inchangé.

## 1. Intégrer les bandes de fréquence dans la sélection

Le banc conserve les modèles locaux interpolés de la V30, en version diagonale et couplée. Pour chaque axe excité, il calcule la norme de la colonne correspondante de Id − H, toutes sorties comprises. Le gain est la réduction relative de cette norme face au profil de référence, en pourcentage. Les critères s’appliquent simultanément à chaque vol d’apprentissage et chaque scénario.

- Le pire gain de suivi entre 5 et 60 Hz doit dépasser 0,1 % en roulis et tangage.
- Aucune perte de suivi n’est admise sur les bandes [5, 20], ]20, 40] et ]40, 60] Hz pour ces deux axes.
- Si le lacet est modifié, les mêmes exigences s’appliquent aussi à cet axe. Sinon sa perte globale est limitée à 0,1 %.
- La hausse du coût moteur est limitée à 5 % et celle du pic de sensibilité à 2 %. Ce pic est le maximum fréquentiel de la plus grande valeur singulière de la matrice de sensibilité. Ces critères relatifs sur une bande limitée ne prouvent pas la stabilité.

Le banc rejoue les 182 candidats de la grille V30 sur les mêmes modèles d’apprentissage. Les tests comparent les métriques globales aux archives. **5 sur 182** passent avec les trois contraintes de bande, contre 29 avec les contrôles V30. [Grille commune](multiband_grid.csv).

## 2. Recherche adaptative sur les gains entiers

Les bornes par coefficient sont 95 % et 105 % de sa valeur initiale, arrondies à l’entier le plus proche. Tous les entiers de cet intervalle sont admis. Un terme nul reste nul. Chaque axe dispose de son propre triplet P, I, D. Le lacet peut rester inchangé. Le profil de référence reste en place si aucun candidat ne convient.

La recherche utilise une séparation et évaluation progressive. Les scénarios diagonaux font partie des scénarios obligatoires. Ils donnent donc une borne supérieure sur le pire gain possible pour chaque triplet indépendamment des autres axes. Le banc élimine les triplets qui violent déjà les contraintes de suivi ou de commande. Il parcourt les autres par borne décroissante et cesse d’explorer une branche dès qu’elle ne peut plus battre le meilleur résultat admissible. Il recalcule la boucle matricielle complète pour les combinaisons restantes.

Le CSV de recherche distingue la taille théorique de la grille, les triplets retenus par axe, les combinaisons effectivement évaluées et les contrôles denses. Les neuf valeurs d’un profil correspondent à P, I, D en roulis, tangage, puis lacet. Une cellule candidat vide indique une abstention.

### Validation temporelle sur sept journaux

Les modèles de sélection utilisent les fenêtres Acro hors CHIRP des groupes de deux secondes de reste 0 à 2 modulo cinq. Les modèles de contrôle sont ajustés séparément sur les restes 3 et 4. La recherche initiale couvre 50 scénarios par vol, soit cinq points de fonctionnement, deux structures de modèle et cinq hypothèses de gain et retard. Le contrôle utilise 21 points de fonctionnement, soit 210 scénarios.

Deux journaux fournissent un candidat. Aucun des deux ne passe sur les gestes réservés.

| AOS Mini | Pire gain global simulé | Critère en échec |
|---|---:|---|
| 7 septembre, 00 | +0,871 % | Pic de sensibilité en hausse de 2,750 % |
| 18 septembre, 01 | +0,599 % | Suivi en baisse de 0,0098 % entre 40 et 60 Hz |

Le second écart est très faible au regard des incertitudes de modélisation. Le seuil de non-régression est maintenu. La recherche indépendante choisit ici un P de tangage différent d’une unité du candidat V30. Aucun des deux choix ne modifie le lacet.

## 3. Optimisation multi-vol simultanée

Chacun des trois AOS Mini est réservé à tour de rôle. Les deux autres vols servent à maximiser le pire gain sur leurs scénarios réunis. Le banc essaie chaque profil de référence distinct présent dans ces deux vols. Il simule le même profil absolu initial et le même candidat sur chaque modèle en recalant les gains par rapport à ceux du journal. Les deux vols suffixés 00 ont des PID identiques. Les trois découpages donnent donc cinq recherches, dont deux depuis le profil réduit du 18 septembre 01.

La grille initiale ne donne aucun candidat depuis le profil 00. Les deux recherches depuis le profil réduit choisissent la même combinaison. Sur les modèles réservés, le pire gain vaut +0,668 % le 18 septembre 00 et +0,644 % le 7 septembre 00. Le premier contrôle passe. Le second échoue avec une hausse de 2,171 % du pic de sensibilité.

### Vérification complémentaire sur grille dense

Après ce constat, une seconde passe ajoute les 210 scénarios dès la sélection. Elle conserve tous les seuils. Les deux protocoles sont archivés avec dense égal à 0 ou 1. Ce second essai reste exploratoire sur un corpus déjà observé.

| Vol réservé | Sélection dense depuis le profil réduit | Résultat |
|---|---|---|
| 7 septembre 00 | Candidat retenu | Échec sur le pic de sensibilité du vol réservé |
| 18 septembre 00 | Aucun candidat | Les 108 combinaisons examinées dépassent le seuil de sensibilité à l’apprentissage |
| 18 septembre 01 | Profil réduit absent des sources | Aucun candidat depuis le profil 00 |

L’augmentation de densité porte sur les conditions de vol interpolées. La résolution fréquentielle ne change pas. Quand le modèle du 7 septembre est disponible, la grille dense détecte en apprentissage le risque que la grille à cinq points avait manqué. Quand il manque, les deux autres vols ne suffisent pas à anticiper ce risque.

[Découpages et comptages](multiband_search.csv) · [Scores par vol et par bande](multiband_validation.csv)

## Portée et reproduction

Le banc teste les réglages sur des modèles identifiés à partir de journaux réels. Aucun nouveau profil n’a été essayé physiquement. Un seul AOS possède le profil réduit. Les tests portent sur la généralisation des simulations et ne constituent pas une validation en vol des gains numériques. Le banc ne réutilise pas les CHIRP pour choisir les candidats.

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python -W error::RuntimeWarning scripts/study_multiband.py
OPENBLAS_NUM_THREADS=1 PIDCORE_CORPUS=1 .venv/bin/pytest -q -W error::RuntimeWarning tests/test_multiband.py tests/test_lpv.py
```

Le script écrit trois CSV dans build/. Les tests recalculent les résultats, contrôlent la séparation des vols, vérifient les seuils et comparent la recherche à une énumération exhaustive sur un cas synthétique.
