# TP Cold Chain — Compte rendu d'application

Application du TP « Cold Chain » (réfrigérateur, rôles, plage normale 2–8 °C) sur le projet
TempSense IoT, à partir de `Cold_Chain_TP_final.docx`. Ce document conserve la trace des
adaptations du TP ; l'état final après professionnalisation est décrit dans
[`architecture.md`](architecture.md) et [`api-documentation.md`](api-documentation.md).

## Adaptations par rapport à la base `pythonProject.zip`

| TP (base fournie) | Projet initial | Projet final |
|---|---|---|
| `Dht11.temp`, `Dht11.hum`, `Dht11.dt` | `Dht11.temperature`, `Dht11.humidity`, `Dht11.date` | inchangé |
| `GET /api` | `GET /api/get` | `GET /api/get` paginé + `GET /api/latest` |
| `POST /api/post` | `POST /api/post` public | inchangé (validation renforcée) |
| `views.latest_json`, `graph_temp`, `graph_hum` | non présents | `/api/latest` + graphiques Chart.js |
| `templates/dashboard.html` | `DHT/templates/DHT/dashboard.html` | `frontend/templates/dashboard_*.html` |
| Templates à la racine | `DHT/templates/` | `frontend/templates/` (`TEMPLATES["DIRS"]`) |

## Travail réalisé (TP puis évolution)

### 02. Modèle `Incident`
- `backend/DHT/models.py` : `Incident` (debut, fin, en_cours, extrêmes température,
  extrêmes humidité, ack1..3, message1..3, duree, drapeaux d'alerte) et
  `cloturer(instant)` idempotente.
- Contrainte d'unicité partielle : un seul incident `en_cours=True`.
- Migration initiale : `0003_incident_operateur.py` ; extensions : `0004_...`.

### 03. Profils `Operateur` et comptes
- `Operateur` lié à `User` (`OneToOneField`, `CASCADE`) : rôles `TECH`, `MANAGER`, `CEO`
  et `ADMIN` ; `telephone` validé ; plusieurs comptes par rôle autorisés.
- Aucun jeton Telegram en base : les secrets restent dans `backend/.env`.
- Gestion des comptes TECH/MANAGER/CEO depuis l'espace ADMIN (`/espace-admin/comptes/`).
- Création manuelle historique :

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py createsuperuser
..\.venv\Scripts\python.exe manage.py runserver
```

Puis dans `/admin/` : créer les utilisateurs et les `Operateur` liés avec les rôles
souhaités (dont `ADMIN` pour le superuser).

### 04. Connexion / déconnexion
- `backend/DHT/urls.py` : `login/`, `logout/` et redirection `/` selon le rôle.
- `backend/projet/settings.py` : `LOGIN_URL`, `LOGIN_REDIRECT_URL`,
  `LOGOUT_REDIRECT_URL`.
- `frontend/templates/login.html` : formulaire CSRF.
- Chaque dashboard (`/tech/`, `/manager/`, `/ceo/`, `/espace-admin/`) est protégé par
  `role_required` et dispose de son bouton de déconnexion.
- En cas de session expirée pendant un appel API, `dashboard.js` redirige vers
  `/login/?next=...`.

### 05. Détection automatique des incidents
- `backend/DHT/services.py` : `traiter_mesure(mesure)` — seuils lus dans
  `ConfigurationSeuils` (2–8 °C par défaut, humidité 0–100 % désactivée au départ),
  ouverture/mise à jour d'incident, clôture au retour à la normale, notifications
  déclenchées après commit.
- `backend/DHT/api.py` : `perform_create` transactionnel ; ancienne alerte 25 °C supprimée.
- Validation `DHT/serializers.py` : température -40 à 80 °C, humidité 0 à 100 %, `null`
  accepté.

### 06. Affichage des incidents
- `backend/DHT/views.py` : vue `incidents` (tous rôles authentifiés avec profil).
- `frontend/templates/incidents.html` : compteurs, extrêmes température et humidité,
  seuils actifs, ACK et messages.

### 07. Acquittement
- `DHT/views.py::acquitter` (`@require_POST`) : ack1 pour TECH, ack2 pour MANAGER, ack3
  pour CEO, message associé. Un second ACK pour le même rôle renvoie `403`. Un ACK ne
  touche jamais `fin` ni `duree`.
- L'ADMIN peut consulter les incidents mais pas les acquitter.

### 08. Sécurité, rôles et administration
- `GET /api/get` et `GET /api/latest` protégés par session ; `POST /api/post` reste public
  pour le capteur (l'ajout d'une clé d'API a été volontairement exclu du périmètre).
- Rôles séparés TECH / MANAGER / CEO / ADMIN avec permissions backend (`403` en cas
  d'accès croisé).
- Espace ADMIN : gestion des comptes et des seuils en base.
- Export CSV filtré par dates pour les quatre rôles.

### 09. Validation
Suite `backend/DHT/tests.py` : **89 tests** couvrant modèles, validation, API paginée et
filtrée, exports CSV, authentification, rôles et accès croisés, comptes, seuils,
notifications Email/Telegram et déduplication, ainsi que les ajouts du TP du 22 décembre
(compteur d'incident, visibilité des opérateurs, API incident/ACK, archives et détails —
voir [`tp-22-decembre.md`](tp-22-decembre.md)).

Commande depuis le dépôt :

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py test DHT -v 2
```

## Pourquoi sécuriser la route capteur avant déploiement ?

`POST /api/post` accepte toute requête sans authentification. Sur un réseau isolé cela
reste tolérable pour le TP, mais exposé publiquement n'importe qui pourrait injecter de
fausses mesures, ouvrir/fermer des incidents ou déclencher des alertes. Une clé/API token
par appareil, HTTPS et une limitation de débit sont recommandés pour une évolution
ultérieure. Le throttling DRF est déjà activé ; l'authentification du capteur reste à
décider.

## Réflexion bonus — plusieurs réfrigérateurs / plusieurs opérateurs par rôle

Le modèle gère déjà plusieurs comptes par rôle. Pour plusieurs réfrigérateurs :

- **Refrigerateur** (`id`, `nom`, `emplacement`, `seuil_min`, `seuil_max`) ;
- **Dht11** : clé étrangère `refrigerateur` ;
- **Incident** : clé étrangère `refrigerateur`, recherche de l'incident ouvert par frigo ;
- **Acquittement** : table dédiée `(incident, operateur, role, message, date)` avec
  contrainte d'unicité, à la place des colonnes `ack1..3`.

## Remarque firmware

Le firmware `firmware/ESP8266_DHT11/ESP8266_DHT11.ino` transmet désormais une mesure
toutes les **20 minutes** (`delay(20UL * 60UL * 1000UL)`). Voir
[`../firmware/README.md`](../firmware/README.md).
