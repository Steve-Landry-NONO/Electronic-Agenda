# Spécifications fonctionnelles · Electronic Agenda V2

## Vision reprise de 2024

Assistant personnel mono-utilisateur pour ne plus manquer un rendez-vous ou un anniversaire, et conserver des notes privées. L'interface web responsive remplace l'ancienne interface Tkinter ; l'application mobile native n'est pas prévue.

## Périmètre livré

| Domaine | Comportement |
| --- | --- |
| Rendez-vous | Ajouter, consulter, éditer, supprimer ; date et heure via sélecteur natif ; ordre chronologique. |
| Anniversaires | Ajouter, consulter, éditer, supprimer ; récurrence annuelle ; prochain anniversaire calculé. |
| Notes | Ajouter, consulter, éditer, supprimer ; notes multiligne, conservation locale. |
| Calendrier | Vue mensuelle avec indicateurs de jours occupés et création d'un rendez-vous depuis un jour. |
| Tableau de bord | Comptage des rendez-vous à venir, anniversaires sur 30 jours et notes. |
| Notifications navigateur | Rappel affiché quand l'interface reste ouverte, sondage toutes les 60 s ; permission système facultative ; panneau de rappels à lire, même sans permission système. |
| Notifications email | Travailleur SMTP indépendant, vérification toutes les 60 s, mémorisation des envois. |
| Connexion | Accès mono-utilisateur protégé par mot de passe serveur, cookie de session signé et protection CSRF. |
| Persistance | SQLite, fichier à conserver en dehors des commits Git. |

## Règles des rappels

- Rendez-vous : un rappel **dans les 24 heures précédentes** (si plus d'une heure restante), puis **dans la dernière heure**. Aucun rappel après l'heure de début.
- Anniversaires : **7 jours avant à partir de 9 h**, puis **le jour même à partir de 9 h**, dans le fuseau configuré (Europe/Paris par défaut).
- 29 février en année non bissextile : célébration le 1er mars.
- Un rappel est mémorisé par événement, échéance et canal. Côté navigateur, le bouton « Lu » enregistre la lecture ; sans cet accusé, le rappel reste visible pendant sa fenêtre et peut être proposé de nouveau au rechargement. Pour les anniversaires, la clé contient l'année.
- En cas d'échec SMTP, le rappel n'est pas mémorisé comme délivré et peut être retenté. En cas de redémarrage après expiration de la fenêtre d'un rendez-vous, les rappels manqués ne sont pas envoyés rétroactivement.

## Contraintes et limites

- Application **mono-utilisateur** ; pas de création de compte, partage, ni synchronisation externe à ce stade.
- Le navigateur doit être ouvert pour afficher les notifications locales ; les notifications système requièrent un contexte sécurisé (HTTPS ou localhost) et l'autorisation de l'utilisateur.
- Le worker Python doit être exécuté sur une machine toujours active pour envoyer les emails même quand le navigateur est fermé ; les secrets SMTP ne sont jamais intégrés aux sources.
- SQLite nécessite un stockage persistant : un hébergement à système de fichiers éphémère ne garantit pas la conservation des données.
- Les dates de rendez-vous utilisent le fuseau Europe/Paris par défaut ; l'affichage suppose un usage dans le même fuseau horaire. Cas de changement d'heure, utilisateurs multi-fuseaux et accessibilité avancée sont à approfondir.
- La livraison SMTP est au moins une fois en cas de panne entre envoi et écriture de l'accusé ; la protection actuelle contre les doublons est simple, adaptée au mono-worker. Un service de production à trafic plus important nécessite une file durable.

## Hors périmètre V2

Google Calendar / Outlook, multi-utilisateur, push mobile, application native, partage d'agenda, tâches récurrentes complexes, IA conversationnelle et authentification fédérée.
