# 🌡️ TempSense IoT — Surveillance Cold Chain

Application IoT de surveillance de la chaîne du froid : un **ESP8266 + DHT11** envoie
régulièrement la température et l'humidité à un backend **Django / Django REST Framework**.
Les mesures sont stockées en base, affichées dans des tableaux de bord par rôle, et les
anomalies déclenchent des alertes **Email + Telegram** avec notification de rétablissement.

Le projet est déployable sur **PythonAnywhere** et préparé pour une future conteneurisation
Docker (sans modifier le déploiement PythonAnywhere actuel).

## ✨ Fonctionnalités

- Mesures de température et d'humidité toutes les **20 minutes** (firmware ESP8266).
- API REST : envoi d'une mesure, dernière mesure, historique paginé et filtrable.
- Seuils configurables en base de données :
  - température initiale **2 – 8 °C** ;
  - humidité initiale **0 – 100 %** (détection d'humidité désactivée au départ).
- Détection d'incidents avec un seul incident ouvert à la fois, compteur de mesures hors
  plage, extrêmes température / humidité, durée et clôture automatique au retour dans la
  plage.
- Panneau incident en direct sur les dashboards : statut, compteur, opérateurs affichés
  selon les seuils (> 0, > 3, > 6) et acquittement par rôle avec commentaire horodaté,
  conservé en base.
- Archive des incidents clôturés (`/incident/archive/`) et fiche détail
  (`/incident/<pk>/`) avec commentaires des opérateurs.
- Alertes **Email + Telegram** à l'entrée en anomalie, sans répétition tant que le même
  incident reste actif, et notification de rétablissement à la clôture.
- Quatre espaces séparés avec permissions vérifiées côté serveur :

  | Rôle | Accès |
  |---|---|
  | **TECH** | Mesures, graphiques, incidents, acquittement + message, filtres dates, export CSV |
  | **MANAGER** | Idem TECH |
  | **CEO** | Mesures, graphiques, statistiques, incidents, état des ACK, filtres dates, export CSV ; pas d'administration |
  | **ADMIN** | Dashboard dédié, gestion des comptes TECH/MANAGER/CEO, seuils température/humidité, consultation mesures et incidents |

- Filtres par date de début / fin et bouton de réinitialisation sur les quatre dashboards.
- Export CSV compatible Excel (UTF-8 BOM), nom de fichier horodaté, filtres respectés,
  cas « 0 résultat » géré.
- Sécurité production pilotée par variables d'environnement : `DEBUG`, `ALLOWED_HOSTS`,
  cookies sécurisés, HSTS, redirection SSL, `STATIC_ROOT`, throttling DRF.

## 🏗️ Architecture

```text
DHT11 ──► ESP8266 ──HTTP/JSON──► Django REST API ──► SQLite
                                      │
                                      ├──► Détection incidents / seuils BDD
                                      ├──► Alertes Email + Telegram
                                      └──► Dashboards Django (TECH/MANAGER/CEO/ADMIN)
```

## 📂 Structure du dépôt

```text
IOT-Project/
├── backend/
│   ├── manage.py
│   ├── requirements.txt
│   ├── .env.example
│   ├── README.md
│   ├── DHT/                 # application Django (modèles, API, vues, tests, migrations)
│   └── projet/              # configuration Django (settings, urls, wsgi, asgi)
├── frontend/
│   ├── templates/           # templates Django (login, dashboards, incidents, admin)
│   ├── static/              # CSS et JavaScript
│   └── README.md
├── firmware/
│   ├── ESP8266_DHT11/       # sketch Arduino, secrets locaux ignorés par Git
│   └── README.md
├── docs/
│   ├── architecture.md
│   ├── api-documentation.md
│   ├── deployment.md
│   ├── tp-cold-chain.md
│   └── tp-22-decembre.md
├── .gitignore
└── README.md
```

> Le frontend n'est pas une SPA : ce sont des templates Django et du JavaScript vanilla,
> sans étape de build npm. Les bibliothèques Bootstrap, Bootstrap Icons et Chart.js sont
> chargées par CDN.

## 🚀 Démarrage local

Prérequis : Python 3.10+ (testé avec Python 3.14), Git, Arduino IDE pour le firmware.

```powershell
git clone https://github.com/CharafAZIZI/TempSense-IoT.git
cd TempSense-IoT

python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt

Copy-Item backend\.env.example backend\.env
# Éditer backend\.env : DJANGO_SECRET_KEY, ALLOWED_HOSTS, email et Telegram.

cd backend
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Le dashboard est accessible sur `http://127.0.0.1:8000/`. Après connexion, l'utilisateur
est redirigé vers l'espace correspondant à son rôle.

### Créer les profils opérateurs

Un utilisateur Django doit avoir un profil `Operateur` avec un rôle pour accéder aux
espaces. Depuis `/admin/` (compte superuser), créer un `Operateur` lié à l'utilisateur
avec le rôle `ADMIN`, `TECH`, `MANAGER` ou `CEO`. L'espace ADMIN permet ensuite de créer
et gérer les comptes TECH/MANAGER/CEO sans passer par `/admin/`.

Exemple en ligne de commande :

```powershell
python manage.py shell -c "from django.contrib.auth.models import User; from DHT.models import Operateur; u=User.objects.get(username='admin'); Operateur.objects.get_or_create(user=u, defaults={'role': Operateur.Role.ADMIN, 'telephone': '0600000000'})"
```

## 🔌 Firmware ESP8266

Voir [`firmware/README.md`](firmware/README.md). Le fichier `secrets.h` local contient le
Wi-Fi et l'URL du serveur ; il est ignoré par Git. En production, l'URL doit pointer vers
`https://charafazizi.pythonanywhere.com/api/post`.

## 🔗 API

| Méthode | Endpoint | Accès | Description |
|---|---|---|---|
| POST | `/api/post` | Public (capteur) | Enregistrer une mesure |
| GET | `/api/latest` | Authentifié | Dernière mesure |
| GET | `/api/get` | Authentifié | Historique paginé et filtrable |
| GET | `/api/incident/status` | Authentifié | État de l'incident en cours et visibilité des opérateurs |
| POST | `/api/incident/ack` | TECH/MANAGER/CEO | Acquittement JSON du rôle connecté |
| GET | `/mesures/export/csv/` | TECH/MANAGER/CEO/ADMIN | Export CSV filtré |

Documentation détaillée : [`docs/api-documentation.md`](docs/api-documentation.md).

## 🔐 Sécurité

- Secrets uniquement dans `backend/.env` ou les variables d'environnement ; `.env` et
  `secrets.h` sont ignorés par Git.
- Aucune clé API n'est encore imposée sur `/api/post` (le capteur envoie sans session).
  Cette évolution a été volontairement exclue du périmètre de cette version.
- En production : `DJANGO_DEBUG=False`, `ALLOWED_HOSTS` restreint, cookies sécurisés,
  HSTS et redirection SSL activés via `.env`.
- Vérification : `python manage.py check --deploy`.

## 🧪 Tests

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py test DHT -v 2
```

La suite couvre les modèles, la validation des mesures, l'API, les rôles et accès croisés,
la gestion des comptes et des seuils, les notifications, les filtres et l'export CSV.

## 📚 Documentation

- [Architecture](docs/architecture.md)
- [API](docs/api-documentation.md)
- [Déploiement PythonAnywhere et préparation Docker](docs/deployment.md)
- [Compte rendu TP Cold Chain](docs/tp-cold-chain.md)
- [Compte rendu TP Semaine 22 décembre](docs/tp-22-decembre.md)

## 👨‍💻 Auteur

**Charaf AZIZI** — projet académique IoT (ESP8266, DHT11, Django, Django REST Framework).
