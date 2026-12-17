# Architecture — TempSense IoT

## Vue d'ensemble

TempSense IoT est composé de trois couches :

1. **Acquisition (firmware)** : ESP8266 NodeMCU + capteur DHT11, envoi HTTP POST JSON
   toutes les 20 minutes.
2. **Backend (Django / DRF)** : réception et validation des mesures, stockage SQLite,
   détection d'incidents selon des seuils en base, alertes Email/Telegram, API de lecture
   paginée et export CSV.
3. **Présentation (frontend Django)** : templates HTML et JavaScript vanilla avec
   Bootstrap, Bootstrap Icons et Chart.js via CDN, organisés en quatre espaces par rôle.

```text
┌──────────┐   Wi-Fi   ┌──────────────┐   HTTP/JSON   ┌───────────────────────────┐
│  DHT11   │──────────►│  ESP8266     │──────────────►│  Django REST API          │
└──────────┘           │  /api/post   │               │  validation + SQLite      │
                       └──────────────┘               └─────────────┬─────────────┘
                                                                  │
                                      ┌───────────────────────────┼─────────────────┐
                                      ▼                           ▼                 ▼
                              Détection incidents         Alertes Email      Dashboards web
                              (seuils en base)            + Telegram          par rôle
```

## Organisation des dossiers

| Dossier | Rôle |
|---|---|
| `backend/projet/` | Configuration Django : `settings.py`, `urls.py`, `wsgi.py`, `asgi.py` |
| `backend/DHT/` | Application métier : modèles, services, notifications, API, vues, formulaires, tests, migrations |
| `frontend/templates/` | Templates Django (login, dashboards, incidents, pages admin) |
| `frontend/static/` | `css/app.css` et `js/dashboard.js` |
| `firmware/ESP8266_DHT11/` | Sketch Arduino et modèle `secrets.example.h` |
| `docs/` | Documentation architecture, API, déploiement et TP |

`backend/projet/settings.py` pointe vers `../frontend/templates` (via `TEMPLATES["DIRS"]`)
et `../frontend/static` (via `STATICFILES_DIRS`). Le dossier `backend/staticfiles/` est
généré par `collectstatic` et ignoré par Git.

## Modèle de données

### `Dht11` (mesure)

| Champ | Type | Remarque |
|---|---|---|
| `id` | AutoField | Clé primaire |
| `temperature` | Float nullable | °C |
| `humidity` | Float nullable | % |
| `date` | DateTime auto | Date/heure d'enregistrement |

Index sur `date`, tri par défaut `-date`.

### `ConfigurationSeuils`

Enregistrement unique (`pk=1`, créé à la demande par `charger()`).

| Champ | Défaut | Rôle |
|---|---|---|
| `temperature_min` | `2.0` | Seuil bas température (°C) |
| `temperature_max` | `8.0` | Seuil haut température (°C) |
| `humidity_min` | `0.0` | Seuil bas humidité (%) |
| `humidity_max` | `100.0` | Seuil haut humidité (%) |
| `date_mise_a_jour` | Auto | Dernière modification |

La validation refuse `min >= max` et une humidité hors `0–100 %`. Les seuils sont lus à
chaque mesure : une modification dans `/espace-admin/seuils/` s'applique immédiatement.
Les seuils d'humidité par défaut (`0–100`) désactivent la détection d'humidité au départ.

### `Incident`

| Champ | Rôle |
|---|---|
| `debut`, `fin`, `en_cours`, `duree` | Cycle de vie de l'incident |
| `temperature_min`, `temperature_max` | Extrêmes des températures anormales observées |
| `humidity_min`, `humidity_max` | Extrêmes des humidités anormales observées |
| `ack1`, `ack2`, `ack3` | Acquittement par rôle : 1=TECH, 2=MANAGER, 3=CEO |
| `ack1_le`, `ack2_le`, `ack3_le` | Date/heure de validation de chaque acquittement |
| `message1`, `message2`, `message3` | Message associé à chaque acquittement |
| `compteur` | Nombre de mesures hors plage comptabilisées dans l'incident |
| `alerte_temperature_envoyee`, `alerte_humidite_envoyee`, `alerte_retablissement_envoyee` | Déduplication des notifications |

Une contrainte d'unicité partielle (`UniqueConstraint` condition `en_cours=True`) garantit
qu'il ne peut exister qu'**un seul incident ouvert** en base, y compris en cas de requêtes
concurrentes.

### `Operateur`

Profil lié en `OneToOne` à `User` :

- `role` : `TECH`, `MANAGER`, `CEO`, `ADMIN` ;
- `telephone` : validé (au moins 8 chiffres, valeurs factices comme `0000000000` refusées) ;
- aucun secret n'est stocké en base : les jetons Email/Telegram restent en variables
  d'environnement.

## Détection et cycle de vie d'un incident

`DHT/services.py::traiter_mesure(mesure)` est exécuté dans la transaction de création de
la mesure (`perform_create`).

1. Chargement des seuils via `ConfigurationSeuils.charger()`.
2. Calcul de `temp_anormale` (`t < min` ou `t > max`) et `hum_anormale` (`h < min` ou
   `h > max`) ; une valeur `None` n'est jamais considérée comme anormale.
3. Si aucune anomalie :
   - sans incident ouvert, rien ne se passe ;
   - avec un incident ouvert, l'incident est clôturé si les grandeurs concernées ont été
     mesurées (`cloturer()` calcule `fin`, `duree` et passe `en_cours` à `False`).
4. Si anomalie :
   - aucun incident ouvert : création d'un incident avec les extrêmes de la mesure et
     `compteur = 1` ;
   - incident déjà ouvert : mise à jour des extrêmes (température et/ou humidité) et
     incrémentation de `compteur` (une seule fois par mesure, même si température et
     humidité sont toutes deux hors plage) ;
   - à la clôture, `compteur` est conservé dans l'historique ; le prochain incident
     repart à `1` ;
   - en cas de collision d'unicité (deux mesures simultanées), l'incident ouvert existant
     est récupéré et mis à jour.
5. Notification : l'alerte température et/ou humidité n'est envoyée que si son drapeau est
   encore à `False`. À la clôture, une notification de rétablissement est envoyée une fois.
6. Les envois sont programmés avec `transaction.on_commit(...)` pour ne partir qu'après
   validation effective de la transaction.

## Notifications

`DHT/notifications.py` lit la configuration via `django.conf.settings` (elle-même alimentée
par les variables d'environnement `.env`) :

- Email : `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`,
  `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` ; destinataire = `EMAIL_HOST_USER` ;
- Telegram : `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` via `pyTelegramBotAPI`.

Chaque canal est isolé : une exception SMTP ou Telegram est journalisée et n'empêche pas
l'autre canal ni l'enregistrement de la mesure. Les messages contiennent la valeur mesurée,
le seuil dépassé (minimal ou maximal) et la date/heure locale. Aucune logique 25 °C ne
subsiste.

## Rôles, sessions et permissions

| Route | TECH | MANAGER | CEO | ADMIN |
|---|---|---|---|---|
| `/` (redirection selon rôle) | oui | oui | oui | oui |
| `/tech/` | oui | 403 | 403 | 403 |
| `/manager/` | 403 | oui | 403 | 403 |
| `/ceo/` | 403 | 403 | oui | 403 |
| `/espace-admin/` | 403 | 403 | 403 | oui |
| `/incidents/` | oui | oui | oui (consultation + ACK) | oui (consultation) |
| `/incident/archive/` | oui | oui | oui | oui (lecture seule) |
| `/incident/<pk>/` | oui | oui | oui | oui (lecture seule) |
| `POST /incidents/<pk>/ack/` | ack1 | ack2 | ack3 | 403 |
| `GET /api/incident/status` | oui | oui | oui | oui (lecture seule) |
| `POST /api/incident/ack` | ack1 | ack2 | ack3 | 403 |
| `/mesures/export/csv/` | oui | oui | oui | oui |
| `/api/get`, `/api/latest` | oui | oui | oui | oui |
| `/api/post` | public (capteur) | public | public | public |

- Authentification : sessions Django (`LoginView` / `LogoutView`), `LOGIN_URL = "login"`,
  redirection après connexion vers `/` puis vers l'espace du rôle.
- Le contrôle d'accès est fait côté serveur par `role_required` (`DHT/views.py`) : un
  utilisateur authentifié sans profil ou avec un autre rôle reçoit `403`.
- Le CEO peut consulter les statistiques et l'état des ACK, et acquitter l'incident
  (ack3) conformément au TP Cold Chain ; il n'a aucun accès aux opérations d'administration.
- L'ADMIN ne peut pas acquitter les incidents. Les comptes ADMIN ne peuvent pas être
  modifiés, supprimés, désactivés ou réinitialisés depuis `/espace-admin/comptes/`.
- Chaque espace dispose de son bouton de déconnexion (POST avec CSRF).
- Le JavaScript redirige vers `/login/?next=...` si un appel API retourne `401` ou `403`
  (session expirée ou perdue).

## Frontend et filtres

- `dashboard_base.html` mutualise la navigation, le panneau **incident en direct**, le
  formulaire de filtre (`date_debut`, `date_fin`), le bouton « Réinitialiser », le bouton
  « Exporter CSV », les cartes température/humidité et les graphiques Chart.js.
- Le panneau incident interroge `GET /api/incident/status` toutes les 10 s (et au clic
  « Actualiser ») : badge `OK` / `ALERTE`, statut, compteur, et cartes opérateurs affichées
  selon les seuils `TECH > 0`, `MANAGER > 3`, `CEO > 6`. Seule la carte du rôle connecté
  est éditable ; les autres rôles et l'ADMIN sont en lecture seule.
- La validation d'un acquittement depuis le dashboard envoie `POST /api/incident/ack`
  (JSON + CSRF) ; le rôle est déduit du profil serveur, jamais d'un paramètre client. Les
  données étant en base, elles restent visibles après rafraîchissement (pas de
  `localStorage`). Un second ACK pour le même rôle est refusé (`409`).
- `dashboard.js` interroge `/api/latest` toutes les 10 s et ne recharge l'historique
  (`/api/get?limit=200` + filtres) qu'au chargement, sur clic « Actualiser » ou lorsqu'une
  nouvelle mesure est détectée.
- `incidents.html` liste les incidents avec compteur, extrêmes, ACK/messages, dates de
  validation et lien « Détails ». Les formulaires d'acquittement ne s'affichent que pour un
  incident en cours et lorsque le seuil du rôle est atteint.
- `incident_archive.html` (`/incident/archive/`) liste uniquement les incidents clôturés
  (début, fin, compteur, température max, durée, lien détail) ;
  `incident_detail.html` (`/incident/<pk>/`) affiche la fiche complète et les commentaires
  des trois opérateurs.
- L'export CSV est généré côté backend (`views.exporter_mesures`), avec en-tête UTF-8 BOM,
  colonnes `ID`, `Température (°C)`, `Humidité (%)`, `Date et heure`, nom de fichier
  `mesures_YYYY-MM-DD_HHMMSS.csv`. Un filtre sans résultat produit un CSV contenant
  uniquement l'en-tête.

## Sécurité et configuration

- `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, réglages HTTPS et secrets de notification sont
  pilotés par `backend/.env` (ou l'environnement du serveur).
- `SECRET_KEY` absent bloque le démarrage (`ImproperlyConfigured`).
- Options production disponibles : `DJANGO_SECURE_COOKIES`, `DJANGO_SECURE_SSL_REDIRECT`,
  `DJANGO_SECURE_HSTS_SECONDS`, `DJANGO_SECURE_HSTS_PRELOAD`, `DJANGO_BEHIND_PROXY`.
- En-têtes : `SECURE_CONTENT_TYPE_NOSNIFF`, `X_FRAME_OPTIONS = "DENY"`.
- DRF : permission par défaut `IsAuthenticated`, throttling `AnonRateThrottle` /
  `UserRateThrottle` configurable par `DRF_THROTTLE_ANON` / `DRF_THROTTLE_USER`.
- `POST /api/post` reste public pour le capteur : aucune clé d'API n'est imposée dans cette
  version (choix de périmètre validé).

## Préparation Docker

Le découpage `backend/`, `frontend/`, `firmware/`, `docs/` et la configuration par
variables d'environnement permettent une conteneurisation ultérieure sans casser
PythonAnywhere :

- le backend peut tourner dans une image Python avec `backend/` comme code et un volume
  pour `db.sqlite3` (ou une base externe ultérieure) ;
- le frontend n'a pas de build : ses dossiers `templates/` et `static/` peuvent être
  copiés/montés dans l'image backend ou servis par un reverse proxy après `collectstatic` ;
- le firmware reste hors conteneur (matériel) et utilise une URL d'API configurable ;
- tous les réglages et secrets passent par l'environnement.

Aucun `Dockerfile` ni `docker-compose.yml` n'est ajouté à ce stade.
