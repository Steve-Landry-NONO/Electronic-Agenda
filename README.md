# ✦ Electronic Agenda

**Un assistant d'organisation personnelle en Python, né en avril 2024 et repris en 2027.**

Electronic Agenda centralise les rendez-vous, les anniversaires et les notes, avec un calendrier, des rappels dans le navigateur et des rappels par email. Le projet conserve l'idée originelle tout en passant d'une interface Tkinter expérimentale à une **application web responsive**.

## Fonctionnalités

- Tableau de bord personnel et calendrier mensuel interactif.
- Gestion complète des rendez-vous (création, consultation, modification, suppression).
- Gestion des anniversaires récurrents, avec prise en charge du 29 février.
- Notes personnelles multiligne.
- Rappels navigateur (interface ouverte) et email (worker indépendant), anti-doublons par canal.
- Stockage SQLite persistant, connexion par mot de passe, sessions signées et protection CSRF.
- Tests automatiques intégrés avec `unittest`.

## Démarrage local (Python 3.11+)

Aucune dépendance externe à installer. Sur Linux/macOS, depuis le dossier du projet :

```bash
# Ne jamais enregistrer ces deux secrets dans Git !
export AGENDA_PASSWORD='un-mot-de-passe-solide-de-plus-de-12-caracteres'
export AGENDA_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
python3 agenda.py serve
```

Ouvrir **http://127.0.0.1:8000** et se connecter avec `AGENDA_PASSWORD`. Les données sont enregistrées dans `data/agenda.sqlite3`, ignoré par Git. Une même clé `AGENDA_SECRET_KEY` doit être conservée entre redémarrages pour maintenir les sessions.

## Rappels navigateur

Dans l'interface, cliquer sur **« Activer les rappels navigateur »** puis autoriser les notifications. Même si la permission est refusée, les rappels restent visibles dans un panneau interne jusqu'à lecture ou expiration, lorsque l'interface est ouverte. Une vérification est effectuée chaque minute.

## Rappels par email

Dans un **second terminal**, configurer les variables SMTP et lancer le worker :

```bash
export SMTP_HOST='smtp.gmail.com'
export SMTP_PORT='587'
export SMTP_FROM='votre-adresse@gmail.com'
export SMTP_PASSWORD='votre-mot-de-passe-application'
export SMTP_TO='votre-adresse-destinataire@gmail.com'
python3 agenda.py worker
```

Pour **un contrôle unique**, utile avec cron : `python3 agenda.py check`.

Gmail demande généralement un **mot de passe d'application** lorsque cette fonction est accessible sur le compte. Ne jamais utiliser un mot de passe principal ni publier un secret. Le worker exige une connexion Internet et doit rester actif pour assurer l'envoi à l'heure prévue.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Structure

```text
agenda.py                    API HTTP + SQLite + moteur de rappels + worker SMTP
web/index.html               Interface HTML accessible depuis le navigateur
web/style.css                Design responsive
web/app.js                   Navigation, formulaires, calendrier, notifications
web/favicon.svg              Icône du projet
tests/test_agenda.py         Tests du stockage, des rappels, des sessions et API
docs/                       Spécifications, architecture, validation
archive/2024/                Prototype historique préservé
.env.example                 Exemple de configuration non sensible
```

## Sécurité & déploiement

L'application est **mono-utilisateur et privée**. Ne jamais exposer le port de développement brut sur Internet. Pour une mise en ligne, utiliser un reverse proxy HTTPS, définir `AGENDA_SECURE_COOKIE=1`, des secrets robustes et stables, sécuriser la base SQLite sur un stockage persistant, limiter l'accès et exploiter un worker supervisé. Le stockage d'un ancien mot de passe SMTP en clair dans l'historique Git 2024 doit être traité comme une compromission si celui-ci était authentique : **révoquer le secret** avant toute publication ou réutilisation.

## Historique du projet

- **Avril 2024** : premiers commits Python ; rendez-vous, anniversaires et notes en terminal.
- **Mai 2024** : première interface Tkinter et premiers essais de notifications.
- **Janvier 2027** : refonte web responsive, persistance SQLite, règles de rappels, contrôle d'accès et tests.

> Le projet illustre une progression réelle. Les commits historiques sont préservés plutôt que réécrits ou antidatés.

Voir [les spécifications](docs/SPECIFICATION.md) pour les comportements exacts et les limitations.

Architecture détaillée : [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Historique conservé

Les cinq fichiers du prototype 2024 sont regroupés dans [archive/2024/](archive/2024/). Quatre fichiers sont identiques aux originaux ; le module de notifications est conservé avec ses anciennes valeurs de messagerie neutralisées. Les commits d'origine restent inchangés. Le prototype historique n'est pas le point d'entrée de V2 et n'est pas maintenu.

## Statut de la version

V2 est destinée à l'exécution locale et à la démonstration. La mise en production, la livraison SMTP avec un compte réel et les notifications système sur tous les navigateurs nécessitent encore une recette. Voir [docs/VALIDATION.md](docs/VALIDATION.md).
