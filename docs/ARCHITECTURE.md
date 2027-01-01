# Architecture — Electronic Agenda V2

```mermaid
flowchart TD
  U[Utilisateur] --> W[Navigateur : HTML / CSS / JS]
  W -->|API HTTP JSON + cookie session| A[Serveur Python agenda.py]
  A -->|CRUD| DB[(SQLite)]
  W -->|Rappels à l'écran| N[Notification navigateur]
  R[Worker Python indépendant] -->|Lecture échéances + suivi des livraisons| DB
  R -->|SMTP TLS| E[Serveur email]
```

## Principe de conception

- **Interface** : les vues et formulaires sont gérés par `web/app.js`. Les descriptions/notes sont échappées avant insertion dans le DOM pour éviter les injections HTML.
- **API** : `BaseHTTPRequestHandler`, réponses JSON, erreurs avec codes HTTP, formulaires validés côté serveur.
- **Persistance** : SQLite, transactions courtes par requête, clés uniques pour les rappels délivrés.
- **Accès** : mot de passe serveur de 12 caractères minimum, protection par cookies de session signés expirant après 7 jours, jeton CSRF, limites sur les tentatives de connexion.
- **Rappels** : une seule fonction de calcul des échéances utilisée par l'API navigateur et le processus worker email ; accusés de livraison distincts (`browser`, `email`).
- **Livraison** : le processus `worker` fonctionne séparément du serveur web pour que l'email ne soit pas lié à la présence du navigateur.

## Développement futur

Pour étendre l'usage vers plusieurs personnes ou un déploiement public significatif, introduire une authentification par utilisateur avec mots de passe hachés, un serveur ASGI/WSGI maintenu, un ORM/migrations, des traitements asynchrones en file de tâches, des sauvegardes chiffrées, de la supervision et des tests de bout en bout en navigateur. Ne pas exposer cette petite application expérimentale sur un réseau ouvert sans protections et revue de sécurité supplémentaires.
