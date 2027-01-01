# Recette de reprise V2

## Vérifications locales — 1er janvier 2027

- 12 tests unitaires et HTTP : réussis (Python 3.12).
- Syntaxe JavaScript : réussie (Node.js).
- Tests couvrant CRUD, persistance après réouverture SQLite, validation des données, sessions, CSRF, fenêtres de rappel, anniversaire bissextile et déduplication SMTP par canal ; SMTP est simulé dans ces tests.
- Parcours navigateur automatisé fourni dans `tests/browser_smoke.py`. L'exécution locale n'a pas pu démarrer : le binaire Chromium annoncé par l'environnement est absent. Le workflow GitHub Actions prévoit un job Chromium séparé.

## Commandes de recette

```bash
python -m unittest discover -s tests -v
node --check web/app.js
python -m pip install playwright==1.51.0
python -m playwright install chromium
PYTHONPATH=. python tests/browser_smoke.py
```

Le test navigateur crée une base temporaire et exerce connexion, rendez-vous, anniversaire, note, édition, acquittement d'un rappel, calendrier, persistance après rechargement, affichage de largeur mobile, suppression et déconnexion.

## Validation encore requise

- Examiner les résultats de la CI et confirmer la recette visuelle.
- Configurer un compte SMTP de test, vérifier réception réelle et reprise en cas de panne.
- Nettoyer/révoquer tout secret historique réel côté fournisseur, sans modifier l'historique Git sans accord.
- Pour toute mise en ligne : HTTPS, stockage persistant, supervision du worker, sauvegardes et revue de sécurité.

La V2 est un projet de portfolio mono-utilisateur, pas un service public homologué.

### Première CI

Les trois jobs Python 3.11, 3.12 et 3.13 sont passés. Le job navigateur a échoué avant l'exécution du test : `ubuntu-latest` a résolu Ubuntu 26.04, non pris en charge par la version Playwright épinglée. Le workflow est maintenant épinglé à Ubuntu 24.04 pour rejouer la recette sans neutraliser les contrôles.
