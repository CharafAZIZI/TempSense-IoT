# TP Semaine 22 décembre — Compte rendu d'application

Application du TP `Tp_semaine_22_Décembre (2).zip` (supervision température & humidité
DHT11) sur TempSense IoT. Le TP source est en quatre étapes autour d'un dashboard, d'un
compteur d'alertes, d'acquittements opérateurs et d'une archive d'incidents.

## Correspondance TP → projet

| Étape du TP | Attendu | Implémentation retenue |
|---|---|---|
| **Étape 1** — détection et affichage | Incident si T < 2 ou T > 8 °C, compteur incrémenté par nouvelle mesure hors plage, remise à zéro au retour à la normale, opérateurs visibles si compteur > 0, > 3, > 6 | Détection déjà côté serveur (`DHT/services.py`) avec seuils en base (2–8 °C par défaut). Ajout du champ `Incident.compteur` (migration `0007`) : `1` à l'ouverture, `+1` par mesure hors plage, conservé à la clôture ; un nouvel incident repart à `1`. Panneau « Incidents » en direct dans `dashboard_base.html`, alimenté par `GET /api/incident/status` toutes les 10 s |
| **Étape 2** — ACK et commentaires | Pour chaque opérateur affiché : case ACK, commentaire, bouton Valider ; état conservé après rafraîchissement | Persistance en base (pas de `localStorage`) via `ack1..3`, `message1..3` et nouveaux `ack1_le..ack3_le`. Le panneau dashboard permet de valider via `POST /api/incident/ack` (JSON + CSRF) sans rechargement ; le formulaire `/incidents/<pk>/ack/` reste disponible et horodate aussi l'ACK |
| **Étape 3** — enregistrement | Modèle `Incident` : début, fin, compteur, température max, ACK + commentaires ; incident enregistré à la clôture | Déjà couvert et élargi : `debut`, `fin`, `en_cours`, `duree`, extrêmes température et humidité, ACK/messages/dates, `compteur`, drapeaux de déduplication des alertes. Un seul incident ouvert grâce à une contrainte d'unicité partielle |
| **Étape 4** — archive et détails | `/incident/archive/` (liste des clôturés : début, fin, compteur, temp max, lien Détails) et page détails avec commentaires | Ajout de `GET /incident/archive/` et `GET /incident/<pk>/` (`views.incident_archive`, `views.incident_detail`) avec les templates `incident_archive.html` et `incident_detail.html`. Les quatre rôles y accèdent en lecture seule |

## Choix d'adaptation par rapport aux fichiers du TP

- Les fichiers fournis utilisent `temp`/`hum`/`dt` et `created_at`/`ended_at` (ces derniers
  sont incohérents avec `start_at`/`end_at` du modèle `etape3`). Le projet conserve ses
  noms `temperature`/`humidity`/`date` et `debut`/`fin`/`en_cours`.
- Le TP stocke ACK et commentaires dans `localStorage` ; le projet les stocke en base via
  l'API, ce qui garantit la persistance multi-navigateur et alimente l'archive.
- Les seuils de visibilité (`TECH > 0`, `MANAGER > 3`, `CEO > 6`) sont appliqués côté
  affichage (dashboard et page `/incidents/`). Les permissions backend restent basées sur le
  rôle : TECH/MANAGER/CEO peuvent acquitter, ADMIN est refusé. Le rôle n'est jamais fourni
  par le client (`op` du TP ignoré) : il est déduit du profil connecté.
- Seule la carte de l'opérateur correspondant au rôle connecté est éditable ; les autres
  cartes et l'ADMIN sont en lecture seule.
- Le compteur compte toute mesure hors des seuils configurés (température et/ou humidité).
  Avec les seuils d'humidité par défaut `0–100 %`, cela correspond au cas température du TP.
- Le polling du panneau incident est fixé à 10 s, comme le reste du dashboard (au lieu de
  5 s dans l'exemple du TP), pour limiter la charge sur PythonAnywhere.
- Les pages `/incidents/` restent accessibles ; elles affichent désormais le compteur, les
  dates de validation, un lien détail et un accès aux archives. Les formulaires d'ACK n'y
  apparaissent que pour un incident en cours et une fois le seuil du rôle atteint.

## Migration et impact données

- Migration `DHT/0007_incident_ack1_le_incident_ack2_le_incident_ack3_le_and_more.py` :
  ajout purement additif de `compteur` (défaut `0`) et `ack1_le`/`ack2_le`/`ack3_le`
  (nullable).
- Aucune mesure ni aucun incident supprimé ; en local, les 565 mesures sont conservées.
- Les incidents éventuellement existants en production recevront `compteur = 0` et des dates
  de validation `NULL` (non reconstructibles). Les incidents locaux étaient au nombre de 0
  avant application.
- Commandes locales appliquées :

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py migrate
```

## Validation

- Suite `backend/DHT/tests.py` : **89 tests** (60 existants + 29 nouveaux) couvrant le
  compteur, les seuils de visibilité, les API `incident/status` et `incident/ack`, les
  horodatages, l'archive, le détail, les accès par rôle, le panneau dashboard et la
  non-régression.
- `manage.py check` sans erreur.
- Le déploiement en production (migration `0007` + collecte des fichiers statiques) reste
  une étape séparée à valider avant exécution.
