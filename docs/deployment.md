# Déploiement — TempSense IoT

Ce document couvre le développement local, la mise à jour de la production
**PythonAnywhere** et la préparation à un futur déploiement Docker. Aucune opération de
production n'est exécutée automatiquement : les commandes sont à appliquer après
validation et sauvegarde.

## 1. Développement local

Depuis la racine du dépôt :

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt

Copy-Item backend\.env.example backend\.env
# Éditer backend\.env : DJANGO_SECRET_KEY, DJANGO_DEBUG=True, ALLOWED_HOSTS=localhost,127.0.0.1
# et éventuellement les identifiants Email / Telegram.

cd backend
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Créer ensuite le profil `Operateur` de l'administrateur (rôle `ADMIN`) via `/admin/` ou :

```powershell
python manage.py shell -c "from django.contrib.auth.models import User; from DHT.models import Operateur; u=User.objects.get(username='admin'); Operateur.objects.get_or_create(user=u, defaults={'role': Operateur.Role.ADMIN, 'telephone': '0600000000'})"
```

Vérifications locales :

```powershell
python manage.py check
python manage.py test DHT -v 2
python manage.py collectstatic --noinput
```

## 2. Prérequis de la production PythonAnywhere

État constaté avant cette mise à jour (audit en lecture seule) :

- l'URL `https://charafazizi.pythonanywhere.com/` sert encore l'ancien dashboard sans
  authentification ni section incidents ;
- `/login/` et `/incidents/` répondaient `404` ;
- le fichier WSGI existe à `/var/www/charafazizi_pythonanywhere_com_wsgi.py` ;
- le dépôt est `https://github.com/CharafAZIZI/TempSense-IoT.git`, branche `main`.

À confirmer dans l'onglet **Files** de PythonAnywhere :

- le chemin exact du dépôt, supposé ici `/home/<utilisateur>/TempSense-IoT` ;
- l'emplacement actuel de `db.sqlite3` et de `.env` (anciennement à la racine du dépôt) ;
- le virtualenv configuré dans l'onglet **Web**.

**Point critique après la restructuration** : Django attend désormais la base dans
`backend/db.sqlite3` et le fichier `.env` dans `backend/.env`. Avant de lancer les
migrations, il faut déplacer la base et le `.env` existants vers `backend/`, sinon un
nouveau fichier vide serait créé et les anciennes mesures ne seraient plus visibles.

## 3. Procédure de mise à jour PythonAnywhere

### 3.1 Sauvegarde préalable (obligatoire)

Dans un Bash console PythonAnywhere :

```bash
cd /home/<utilisateur>/TempSense-IoT

# Sauvegarde horodatée du code et de la base
tar czf ~/tempsense_backup_$(date +%Y%m%d_%H%M%S).tar.gz .
find . -maxdepth 3 -name "db.sqlite3" -o -name ".env"

# Sauvegarde spécifique de la base et du .env
cp -av db.sqlite3 ~/tempsense_db_$(date +%Y%m%d_%H%M%S).sqlite3 2>/dev/null || true
cp -av .env ~/tempsense_env_$(date +%Y%m%d_%H%M%S).bak 2>/dev/null || true
```

Vérifier que l'archive et la copie de `db.sqlite3` existent et ne sont pas vides.
Conserver la sauvegarde jusqu'à la validation complète.

### 3.2 Récupérer la nouvelle version

```bash
cd /home/<utilisateur>/TempSense-IoT
git status
git fetch origin
git checkout main
git pull origin main
```

> Les changements doivent être commités et poussés sur GitHub avant ce `git pull`.
> `.env`, `db.sqlite3` et `secrets.h` restent locaux (ignorés par Git).

### 3.3 Déplacer `.env` et `db.sqlite3` vers `backend/`

```bash
cd /home/<utilisateur>/TempSense-IoT

# Si les fichiers sont encore à l'ancienne racine :
[ -f .env ] && [ ! -f backend/.env ] && cp -av .env backend/.env
[ -f db.sqlite3 ] && [ ! -f backend/db.sqlite3 ] && cp -av db.sqlite3 backend/db.sqlite3

ls -lh backend/.env backend/db.sqlite3
```

Utiliser `cp -av` (copie) plutôt que `mv` pour conserver l'original à la racine comme
sauvegarde supplémentaire jusqu'à validation. Vérifier que `backend/db.sqlite3` contient
bien les mesures existantes avant de migrer.

### 3.4 Installer les dépendances

```bash
source /home/<utilisateur>/.virtualenvs/<virtualenv>/bin/activate
cd /home/<utilisateur>/TempSense-IoT/backend
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -c "import django, rest_framework, telebot, dotenv; print(django.get_version())"
```

Le `requirements.txt` est désormais en UTF-8, sans le paquet erroné
`django-rest-framework==0.1.0`, et inclut `pyTelegramBotAPI`.

### 3.5 Configurer `backend/.env`

Adapter au minimum (ne pas committer ce fichier) :

```env
DJANGO_SECRET_KEY=<clé générée longue et aléatoire>
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=charafazizi.pythonanywhere.com

DJANGO_SECURE_COOKIES=True
DJANGO_SECURE_SSL_REDIRECT=True
DJANGO_SECURE_HSTS_SECONDS=0
DJANGO_SECURE_HSTS_PRELOAD=False
DJANGO_BEHIND_PROXY=True

EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=<compte Gmail>
EMAIL_HOST_PASSWORD=<mot de passe d'application>
TELEGRAM_BOT_TOKEN=<jeton du bot>
TELEGRAM_CHAT_ID=<identifiant du chat>
```

- Commencer avec `DJANGO_SECURE_HSTS_SECONDS=0`, puis passer à `31536000` une fois le
  HTTPS et toutes les URL validés.
- `DJANGO_BEHIND_PROXY=True` est nécessaire derrière le reverse proxy HTTPS de
  PythonAnywhere. En cas de boucle de redirection, vérifier l'en-tête
  `X-Forwarded-Proto` puis ajuster `DJANGO_SECURE_SSL_REDIRECT`.
- Restreindre les permissions du fichier : `chmod 600 backend/.env`.

### 3.6 Migrations et fichiers statiques

```bash
cd /home/<utilisateur>/TempSense-IoT/backend
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py check --deploy
```

Migrations attendues (selon l'état de la base de production) :

| Migration | Effet |
|---|---|
| `0003_incident_operateur` | Création des tables `Incident` et `Operateur` |
| `0004_...` | `ConfigurationSeuils`, champs humidité/alertes de `Incident`, index sur `Dht11.date`, contrainte d'unicité de l'incident ouvert, rôle `ADMIN` |
| `0005_...` | Suppression des champs Telegram de `Operateur` |
| `0006_...` | Validation du téléphone |

Aucune table de mesures n'est supprimée ni vidée. En cas d'erreur, ne pas relancer de
migration destructive : restaurer la sauvegarde et analyser le message.

Créer ou compléter le profil ADMIN du superuser :

```bash
python manage.py shell -c "from django.contrib.auth.models import User; from DHT.models import Operateur; u=User.objects.get(username='admin'); Operateur.objects.get_or_create(user=u, defaults={'role': Operateur.Role.ADMIN, 'telephone': '0600000000'})"
```

Remplacer `admin` par le nom exact du superuser. Compléter ensuite prénom, nom, email et
téléphone depuis `/espace-admin/comptes/` ou `/admin/`.

### 3.7 Mettre à jour le fichier WSGI

Fichier : `/var/www/charafazizi_pythonanywhere_com_wsgi.py`

Exemple de contenu (adapter `<utilisateur>` et le chemin réel du dépôt) :

```python
import os
import sys

project_path = "/home/<utilisateur>/TempSense-IoT/backend"
if project_path not in sys.path:
    sys.path.insert(0, project_path)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "projet.settings")

from django.core.wsgi import get_wsgi_application

application = get_wsgi_application()
```

Le chargement de `backend/.env` est assuré par `projet/settings.py` à partir de
`BASE_DIR`, indépendamment du répertoire courant.

Dans l'onglet **Web**, si le champ **Source code** est utilisé, indiquer
`/home/<utilisateur>/TempSense-IoT/backend`.

### 3.8 Mapper les fichiers statiques

Dans l'onglet **Web** de PythonAnywhere :

- URL `/static/` → `/home/<utilisateur>/TempSense-IoT/backend/staticfiles` ;
- supprimer ou corriger toute ancienne correspondance pointant vers un dossier obsolète ;
- vérifier que le virtualenv sélectionné est le bon.

Puis cliquer sur **Reload**.

### 3.9 Vérifications après déploiement

```bash
# Pages et API
curl -I https://charafazizi.pythonanywhere.com/login/       # 200
curl -I https://charafazizi.pythonanywhere.com/             # 302 vers /login/
curl -I https://charafazizi.pythonanywhere.com/api/get      # 401 ou 403 sans session
curl -I https://charafazizi.pythonanywhere.com/admin/       # 302 vers login admin
```

Dans un navigateur :

1. se connecter avec le compte ADMIN puis ouvrir `/espace-admin/` ;
2. vérifier les seuils (`/espace-admin/seuils/`) : 2–8 °C et 0–100 % par défaut ;
3. compléter les comptes TECH/MANAGER/CEO existants ou les créer ;
4. vérifier que chaque rôle est redirigé vers son espace et qu'un accès croisé renvoie
   `403` ;
5. vérifier que `/tech/` affiche les mesures historiques, les filtres de dates et le
   bouton « Exporter CSV » ;
6. consulter `/incidents/` et l'état des ACK.

Vérifier le nombre de mesures historiques avant/après :

```bash
cd /home/<utilisateur>/TempSense-IoT/backend
python manage.py shell -c "from DHT.models import Dht11; print(Dht11.objects.count())"
```

### 3.10 Mettre à jour l'ESP8266

Dans `firmware/ESP8266_DHT11/secrets.h` local (non versionné) :

```cpp
#define SERVER_URL "https://charafazizi.pythonanywhere.com/api/post"
```

Téléverser le sketch sur l'ESP8266, ouvrir le moniteur série à 115200 bauds et vérifier
la réception d'une mesure. Le firmware envoie toutes les 20 minutes.

Ne pas envoyer de mesure de test sur la production sans accord : toute mesure POSTée est
enregistrée définitivement et peut déclencher un incident et des notifications réelles.

### 3.11 Rollback

En cas de problème bloquant :

1. restaurer `/var/www/charafazizi_pythonanywhere_com_wsgi.py` et les fichiers de
   l'archive `~/tempsense_backup_*.tar.gz` ;
2. restaurer la base sauvegardée à l'emplacement attendu par la version restaurée ;
3. restaurer le `.env` sauvegardé ;
4. remettre l'ancien mapping `/static/` si nécessaire ;
5. recharger l'application et vérifier `/` et les mesures.

## 4. Préparation Docker (sans Dockerfiles à ce stade)

Le dépôt est structuré pour une conteneurisation ultérieure sans impact sur
PythonAnywhere :

- `backend/requirements.txt` contient toutes les dépendances Python nécessaires ;
- `backend/.env.example` documente les variables d'environnement ;
- `backend/` est autonome (Django, migrations, tests) ;
- `frontend/` est séparé et sans étape de build (templates + statique) ;
- `firmware/` reste hors conteneur ;
- les URLs de l'API dans le JavaScript sont relatives et les secrets passent par
  l'environnement.

Pistes pour l'étape suivante :

- image backend Python avec `backend/` copié, `collectstatic` exécuté et volume persistant
  pour `db.sqlite3` ou migration vers une base serveur ;
- montage ou copie de `frontend/templates` et `frontend/static` dans l'image backend, ou
  service Nginx séparé ;
- `docker-compose.yml` avec variables d'environnement et healthcheck ;
- terminaison HTTPS par un reverse proxy et `DJANGO_BEHIND_PROXY=True` ;
- aucune dépendance Docker ne doit être ajoutée au chemin de déploiement PythonAnywhere.

## 5. Liste de contrôle production

- [ ] Sauvegarde de `db.sqlite3` et `.env` effectuée et vérifiée.
- [ ] `backend/.env` présent, permissions restreintes, secrets non commités.
- [ ] `DJANGO_DEBUG=False`, `ALLOWED_HOSTS` restreint au domaine PythonAnywhere.
- [ ] Options `DJANGO_SECURE_*` adaptées et `manage.py check --deploy` sans alerte bloquante.
- [ ] `backend/db.sqlite3` contient les anciennes mesures avant migration.
- [ ] `python manage.py migrate` terminé sans erreur.
- [ ] `python manage.py collectstatic --noinput` terminé.
- [ ] WSGI pointe vers `backend/` et `projet.settings`.
- [ ] Mapping `/static/` vers `backend/staticfiles/`.
- [ ] Profil `ADMIN` opérationnel, comptes TECH/MANAGER/CEO renseignés.
- [ ] Accès croisés par rôle refusés (`403`).
- [ ] Alertes Email + Telegram testées sur un compte de test ou environnement local.
- [ ] URL ESP8266 mise à jour vers `https://charafazizi.pythonanywhere.com/api/post`.
