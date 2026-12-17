# Backend Django — TempSense IoT

Le backend est une application **Django 6.1 + Django REST Framework 3.18** avec base
**SQLite** (`backend/db.sqlite3`). Il expose l'API consommée par l'ESP8266 et les
dashboards par rôle, et gère la détection d'incidents, les seuils et les notifications.

## Structure

```text
backend/
├── manage.py
├── requirements.txt
├── .env.example
├── db.sqlite3              # base locale (ignorée par Git)
├── .env                    # configuration locale (ignorée par Git)
├── DHT/
│   ├── models.py           # Dht11, ConfigurationSeuils, Incident, Operateur
│   ├── services.py         # traiter_mesure : détection et clôture d'incidents
│   ├── notifications.py    # Email + Telegram (alertes et rétablissement)
│   ├── serializers.py      # validation des mesures
│   ├── api.py              # /api/get, /api/latest, /api/post
│   ├── views.py            # dashboards par rôle, incidents, ACK, CSV, admin
│   ├── forms.py            # formulaires comptes et seuils
│   ├── validators.py       # validation du téléphone
│   ├── utils.py            # filtres de dates
│   ├── urls.py
│   ├── admin.py
│   ├── migrations/
│   └── tests.py
└── projet/
    ├── settings.py
    ├── urls.py
    ├── wsgi.py
    └── asgi.py
```

Les templates et fichiers statiques sont dans `../frontend/` et référencés dans
`projet/settings.py` via `FRONTEND_DIR`.

## Installation

```powershell
# depuis la racine du dépôt
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt

Copy-Item backend\.env.example backend\.env
# Renseigner backend\.env

cd backend
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Variables importantes de `backend/.env` :

| Variable | Rôle |
|---|---|
| `DJANGO_SECRET_KEY` | Obligatoire, clé secrète Django |
| `DJANGO_DEBUG` | `True` en local, `False` en production |
| `DJANGO_ALLOWED_HOSTS` | Hôtes autorisés séparés par des virgules |
| `DJANGO_SECURE_COOKIES`, `DJANGO_SECURE_SSL_REDIRECT`, `DJANGO_SECURE_HSTS_SECONDS`, `DJANGO_SECURE_HSTS_PRELOAD` | Sécurité HTTPS en production |
| `DJANGO_BEHIND_PROXY` | Active `SECURE_PROXY_SSL_HEADER` derrière un proxy (PythonAnywhere / Docker) |
| `EMAIL_*` | Configuration SMTP Gmail pour les alertes |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Bot Telegram et destinataire des alertes |

Les secrets ne sont jamais stockés en base ni dans le code : ils sont lus depuis
l'environnement via `python-dotenv`.

## Rôles et accès

| Rôle | Espace | Permissions |
|---|---|---|
| `TECH` | `/tech/` | Mesures, graphiques, incidents, ACK + message, filtres, CSV |
| `MANAGER` | `/manager/` | Idem TECH |
| `CEO` | `/ceo/` | Mesures, statistiques, incidents, état ACK, filtres, CSV, ACK possible |
| `ADMIN` | `/espace-admin/` | Comptes, seuils, consultation mesures/incidents, CSV |

Les accès sont contrôlés côté serveur par le décorateur `role_required` dans
`DHT/views.py` (réponse `403` hors rôle). Le dashboard `/` redirige chaque utilisateur
vers son espace. Un utilisateur sans profil `Operateur` reçoit `403`.

Routes d'administration applicative (rôle `ADMIN` uniquement) :

- `/espace-admin/` : dashboard administrateur ;
- `/espace-admin/comptes/` : liste, création, modification, suppression,
  activation/désactivation et réinitialisation de mot de passe des comptes
  TECH/MANAGER/CEO ;
- `/espace-admin/seuils/` : seuils température et humidité.

## Seuils et alertes

- `ConfigurationSeuils` contient un enregistrement unique (créé à la demande) :
  température `2.0 – 8.0 °C` par défaut, humidité `0.0 – 100.0 %` par défaut.
- Une mesure hors plage ouvre un `Incident` (un seul incident ouvert possible grâce à
  une contrainte d'unicité partielle).
- Les notifications Email et Telegram sont envoyées à l'entrée en anomalie, une seule
  fois par type d'anomalie et par incident, puis une notification de rétablissement est
  envoyée à la clôture. Les erreurs d'un canal n'empêchent pas l'autre canal.
- Les envois sont déclenchés après commit de la transaction (`transaction.on_commit`).

## API

- `POST /api/post` : public, reçoit `{"temperature": 5.0, "humidity": 60.0}`. Validation :
  température entre `-40` et `80 °C`, humidité entre `0` et `100 %`, `null` accepté.
- `GET /api/latest` : authentifié, renvoie la dernière mesure.
- `GET /api/get` : authentifié, renvoie `{"data": [...], "count": ..., "limit": ..., "offset": ...}`.
  `limit` par défaut `200`, plafonné à `1000` ; `offset` et filtres `date_debut` /
  `date_fin` (`YYYY-MM-DD`, bornes incluses).
- `GET /mesures/export/csv/` : authentifié (4 rôles), export CSV UTF-8 BOM compatible
  Excel avec les mêmes filtres de dates.

## Tests et vérifications

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py check
..\.venv\Scripts\python.exe manage.py test DHT -v 2
```

Pour une vérification de configuration de production (avec les variables adaptées) :

```powershell
..\.venv\Scripts\python.exe manage.py check --deploy
```

## Migrations

Migrations présentes :

- `0001_initial` : modèle `Dht11` initial ;
- `0002_...` : renommage `temp/hum/dt` vers `temperature/humidity/date` ;
- `0003_incident_operateur` : `Incident` et `Operateur` (TP Cold Chain) ;
- `0004_...` : `ConfigurationSeuils`, humidité et drapeaux d'alerte sur `Incident`,
  index sur `Dht11.date`, contrainte d'unicité de l'incident ouvert, rôle `ADMIN` ;
- `0005_...` : suppression des champs Telegram de `Operateur` (secrets uniquement en env) ;
- `0006_...` : validation du numéro de téléphone.

En production, sauvegarder `db.sqlite3` avant d'appliquer les migrations. Voir
[`../docs/deployment.md`](../docs/deployment.md).
