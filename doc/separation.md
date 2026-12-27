# V16 expérimentale — origine du gain et séparation de la boucle PID

**Décision.** Retenir la correction du retour PID pour étudier les accélérations déjà enregistrées. Sur vol entier réservé, elle porte l'énergie expliquée de 54,96 à 88,31 %. Cette reconstruction utilise les commandes moteur et les eRPM de la cible. Elle ne permet pas de déduire ce que ces moteurs auraient fait avec un autre réglage. Le contrôle indépendant par CHIRP reste insuffisant pour proposer des PID au Tuning Advisor.

[Modèles](../scripts/separation.py) · [Banc](../scripts/study_separation.py) · [Audit](../scripts/audit_separation.py) · [Tests](../tests/test_separation.py) · [V15](timing.md) · [Fusion et optimisation V17](fusion.md)

## 1. Origine des écarts de gain

Les sept journaux fournissent 20 couples vol–axe. Les trois AOS Mini compatibles fournissent 18 transferts orientés. L'apprentissage entre vols reprend les groupes de deux secondes de reste 0, 1 ou 2 modulo 5 du vol source. Le score temporel reste celui de la V15 sur 5–45 Hz. Les moyennes donnent le même poids à chaque transfert.

Sur le vol source, on estime les réponses complexes P et I par projection des termes enregistrés sur l'erreur de suivi et D par projection du terme D sur l'opposé du gyroscope. Avec K = P + I + D, la commande contient une contribution de retour −K × gyro. Quand ce retour domine, le rapport entre vitesse et commande varie approximativement comme l'inverse de K. On multiplie donc la prédiction de Wiener conjointe de V15, fréquence par fréquence, par K_source / K_cible. Le K cible est calculé avec les rapports des paramètres PID des en-têtes et les réponses source. Le calcul ne consulte pas le gyroscope cible pour estimer ce rapport.

### Énergie expliquée sur vol entier, sans calibration de la cible

| Variante | 18 transferts | 8 avec PID différents |
|---|---:|---:|
| V15, commandes et eRPM² | 54,96 % | 19,74 % |
| Correction P seule | 64,27 % | 40,69 % |
| Correction I seule | 53,94 % | 17,45 % |
| Correction D seule | 87,98 % | 94,03 % |
| Correction P, I et D | 88,31 % | 94,77 % |

Les dix transferts à réglages identiques conservent 83,14 %. Sur les huit autres, le gain scalaire résiduel, mesuré pour diagnostic sur le premier tiers de la cible, passe d'une plage de 0,414–1,709 à 0,905–1,147. Celui de la chaîne commande vers eRPM² varie de 0,813 à 1,124. Les facteurs appliqués au modèle V15 dépassent donc largement les écarts observés sur cette partie de la propulsion.

L'effet D domine dans cette décomposition. Les huit cas impliquent tous le roulis ou le tangage du 18 septembre 01. Les trois coefficients ont changé ensemble et le même appareil revient dans chaque comparaison. Les corrections isolées sont des expériences numériques sur un seul signal enregistré. Elles ne démontrent pas un effet causal de D seul.

[Diagnostics des gains](gain.csv) · [Résultats temporels](separation.csv)

## 2. Calibration automatique sur vol classique

Les groupes sont classés chronologiquement parmi ceux contenant des fenêtres admissibles. En mode autonome, le premier sixième entraîne le modèle et la période allant jusqu'au premier tiers sert à le calibrer. En transfert, le premier tiers entier est disponible pour calibrer le modèle appris sur l'autre vol. Le reste est réservé à la mesure. Aucun CHIRP n'intervient dans ces deux protocoles.

Le banc recherche le premier préfixe d'au moins six groupes permettant d'estimer un multiplicateur positif par moindres carrés. Aucun groupe ne doit représenter plus de 40 % de l'énergie prédite. Le gain doit rester entre 0,25 et 4, sa variation au retrait de chaque groupe sous 15 % et la similarité cosinus au moins égale à 0,65. La variante validée exige en plus une réduction d'erreur sur au moins deux groupes restants de la portion de calibration. Le gain reste unitaire en cas d'abstention. Ces seuils sont exploratoires.

| Énergie expliquée sur la partie tardive | Autonome, 20 cas | Transfert, 18 cas |
|---|---:|---:|
| Wiener sans correction | 81,46 % | 56,04 % |
| Gain ajusté sur toute la portion de calibration | 81,46 % | 83,73 % |
| Gain automatique au premier préfixe stable | 81,19 % | 59,43 % |
| Gain automatique validé | 81,58 % | 62,76 % |
| Correction du retour PID seule | — | 88,36 % |
| Correction du retour PID et gain automatique validé | — | 88,49 % |

Sur un seul vol, 14 calibrations passent le premier contrôle et 7 sont conservées après validation. En transfert après correction du retour, 3 sur 18 sont conservées. Le gain additionnel est faible. Sans correction du retour, une estimation sur un préfixe stable peut mal représenter les manœuvres suivantes. Le premier tiers complet de la V15 fait mieux en moyenne.

Dans le CSV, whole_explained porte uniquement sur les reconstructions sans calibration cible. Le champ explained porte sur la portion tardive commune. Les colonnes de gain joint_gain et feedback_residual décrivent le gain ajusté sur la portion entière, tandis que v15_gain et feedback_gain indiquent le multiplicateur du préfixe stable. Les champs validated indiquent son application après le second contrôle.

## 3. Séparer la dynamique physique de la réponse du contrôleur

Le modèle de propulsion G relie la somme des efforts PID et feedforward à la vitesse angulaire. Le banc compare la régression directe, l'estimation instrumentale par la consigne, l'ajustement paramétrique sur les moments croisés et un nouvel ajustement en boucle fermée. Il réévalue également la méthode différentielle V8 sur les mêmes groupes sources.

Le modèle fermé utilise G(s) = g exp(−sτ) / [s(1 + sT)]. La recherche couvre 121 gains logarithmiques entre 1 et 100 000, une constante moteur de 1 à 31 ms par pas de 2 ms et un délai de 0 à 12 ms par pas de 0,5 ms. La vitesse prédite vaut G × [(P + I) × consigne + F] / (1 + GK). Le modèle minimise l'erreur quadratique complexe sur les gestes ordinaires entre 5 et 60 Hz. Il écarte les dénominateurs de module inférieur à 0,4 aux fréquences observées. Cette précaution ne prouve pas la stabilité sur toute la bande.

Pour les injections, le feedforward est retiré et les PID sont remis à l'échelle. Les modèles et prédictions sont figés avant l'ouverture des références CHIRP. Le score différentiel est la norme de l'erreur sur la variation complexe divisée par celle de la variation mesurée entre les deux vols. Prédire une variation nulle donne 100 %. Seules les fréquences communes valides sont comparées.

### Vérification indépendante sur les huit transferts avec changement de PID

| Méthode | Erreur différentielle médiane | Meilleure que la variation nulle |
|---|---:|---:|
| Régression directe | 13 970,23 % | 0/8 |
| Instrument par la consigne | 352,16 % | 0/8 |
| Modèle paramétrique sur moments croisés | 236,22 % | 0/8 |
| Ajustement en boucle fermée V16 | 78,35 % | 7/8 |
| Différentielle V8, variation nulle si indisponible | 74,75 % | 6/8 |

La V8 s'abstient une fois. Sur les sept paires évaluables en commun, les médianes sont 72,36 % en V8 et 75,49 % en V16. La pire erreur V16 atteint 254,72 %. L'erreur absolue médiane du modèle fermé atteint 39,11 % sur la réponse cible. Les très grandes erreurs de la méthode directe sont compatibles avec un dénominateur de fermeture proche de zéro.

Le modèle fermé appliqué directement à l'effort PID enregistré obtient une énergie expliquée moyenne négative sur les accélérations des vols réservés (−433,67 %). L'ajustement de la réponse en boucle fermée ne suffit donc pas à valider le modèle physique isolé. Les valeurs élevées de reconstruction par retour inverse ne doivent pas être interprétées comme une précision de simulation de nouveaux PID.

[Contrôle des injections](injection.csv). Les champs absolute et unchanged comparent à la cible la réponse prédite avec et sans changement de profil. Le champ delta est vide pour les PID identiques ou en cas d'abstention. Les résultats restent exploratoires sur un corpus déjà utilisé pour les générations précédentes.

## 4. Reproduction

Depuis la racine du dépôt, le premier appel calcule les gains et les erreurs temporelles sans ouvrir les références CHIRP. Le second ajoute la confrontation aux balayages.

```bash
export OPENBLAS_NUM_THREADS=1
.venv/bin/python scripts/study_separation.py --free-only
.venv/bin/python scripts/study_separation.py
for file in gain separation injection; do cmp "build/$file.csv" "doc/$file.csv"; done
.venv/bin/python scripts/audit_separation.py
PIDCORE_CORPUS=1 .venv/bin/pytest -q tests/test_separation.py tests/test_timing.py
```
