# Références historiques

Les calculs de [réponse indicielle](gui/trace.py), les tracés et le notebook permettent de comparer les résultats des futures analyses aux travaux initiaux. Ces fichiers restent hors du paquet Python et des dépendances de production.

L’interface expérimentale se lance depuis la racine par `python -m research.gui` dans un environnement contenant le paquet `pid-tune`, Tk, PySimpleGUI, Matplotlib, pandas, SciPy et six. Sa compatibilité avec Python 3.14 reste à vérifier. Le notebook conserve les anciens chemins locaux et ne fait pas partie des tests.

Pour importer les vols et reproduire les contrôles actuels, suivre le [guide du projet](../README.md) et la [procédure de qualification](../doc/qualification.md).
