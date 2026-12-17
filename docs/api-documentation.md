# Documentation API — TempSense IoT

## Base URL

| Environnement | URL de base |
|---|---|
| Local | `http://127.0.0.1:8000` |
| Production | `https://charafazizi.pythonanywhere.com` |

Les routes n'ont pas de slash final (`/api/get`, `/api/latest`, `/api/post`,
`/api/incident/status`, `/api/incident/ack`), sauf `/mesures/export/csv/` et les routes web
(`/incidents/`, `/incident/archive/`, `/incident/<pk>/`).

## Authentification

- **`POST /api/post`** : public, utilisé par l'ESP8266 sans session.
- **`GET /api/get`**, **`GET /api/latest`**, **`GET /api/incident/status`**,
  **`POST /api/incident/ack`**, **`GET /mesures/export/csv/`** : session Django requise.
  Sans session, l'API renvoie `401`/`403` et l'export redirige vers `/login/`.
- Les requêtes d'écriture depuis le navigateur (`POST /api/incident/ack`) utilisent le jeton
  CSRF Django ; le capteur n'utilise ni session ni CSRF.

## `POST /api/post`

Enregistre une mesure. Une mesure valide déclenche la détection d'incident.

### Corps de la requête

```json
{
  "temperature": 5.2,
  "humidity": 62.0
}
```

| Champ | Type | Contraintes |
|---|---|---|
| `temperature` | nombre ou `null` | `-40.0 <= temperature <= 80.0` |
| `humidity` | nombre ou `null` | `0.0 <= humidity <= 100.0` |

`date` et `id` sont en lecture seule. Une valeur `null` est acceptée et n'est pas
considérée comme une anomalie.

### Réponses

`201 Created` :

```json
{
  "id": 566,
  "temperature": 5.2,
  "humidity": 62.0,
  "date": "2026-12-17T13:30:00.123456Z"
}
```

`400 Bad Request` (exemple) :

```json
{
  "humidity": ["Humidité invalide : elle doit être comprise entre 0 et 100 %."]
}
```

Exemple `curl` :

```bash
curl -X POST "http://127.0.0.1:8000/api/post" \
  -H "Content-Type: application/json" \
  -d '{"temperature": 5.2, "humidity": 62.0}'
```

> En production, n'envoyez une mesure de test que si vous acceptez qu'elle soit enregistrée
> définitivement dans la base.

## `GET /api/latest`

Retourne la mesure la plus récente. Session requise.

`200 OK` :

```json
{
  "data": {
    "id": 566,
    "temperature": 5.2,
    "humidity": 62.0,
    "date": "2026-12-17T13:30:00.123456Z"
  }
}
```

`404 Not Found` s'il n'existe aucune mesure : `{"detail": "no data"}`.

## `GET /api/get`

Historique paginé et filtrable. Session requise.

### Paramètres de requête

| Paramètre | Défaut | Description |
|---|---|---|
| `limit` | `200` | Nombre maximum de mesures renvoyées ; borné entre `1` et `1000` |
| `offset` | `0` | Décalage dans l'historique trié du plus récent au plus ancien |
| `date_debut` | — | Date ISO `YYYY-MM-DD`, incluse |
| `date_fin` | — | Date ISO `YYYY-MM-DD`, incluse |

Les valeurs `limit` / `offset` non numériques sont ignorées (retour aux valeurs par
défaut). Un `limit` supérieur à 1000 est ramené à 1000.

### Réponse `200 OK`

```json
{
  "data": [
    {
      "id": 566,
      "temperature": 5.2,
      "humidity": 62.0,
      "date": "2026-12-17T13:30:00.123456Z"
    }
  ],
  "count": 1,
  "limit": 200,
  "offset": 0
}
```

`count` est le nombre total de mesures correspondant aux filtres, avant pagination.

### Exemples

```bash
# Historique limité aux 50 dernières mesures d'une journée
curl "https://charafazizi.pythonanywhere.com/api/get?limit=50&date_debut=2026-12-17&date_fin=2026-12-17" \
  -H "Accept: application/json" \
  -b cookies.txt

# Page suivante
curl "https://charafazizi.pythonanywhere.com/api/get?limit=50&offset=50" \
  -H "Accept: application/json" \
  -b cookies.txt
```

## `GET /api/incident/status`

Retourne l'état de l'incident en cours et la visibilité des opérateurs. Session requise.

- Sans incident ouvert : `en_cours: false`, `compteur: 0`, `incident: null` et toutes les
  cartes opérateurs avec `visible: false`.
- Avec incident ouvert : compteur, extrêmes, ACK/messages/dates et pour chaque opérateur
  `visible` selon le seuil (`TECH` : compteur ≥ 1, `MANAGER` : ≥ 4, `CEO` : ≥ 7) et
  `editable` vrai uniquement pour le rôle connecté tant que son ACK n'est pas enregistré.

```json
{
  "en_cours": true,
  "compteur": 4,
  "role_courant": "MANAGER",
  "seuils_operateurs": {"TECH": 1, "MANAGER": 4, "CEO": 7},
  "operateurs": [
    {
      "numero": 1,
      "role": "TECH",
      "libelle": "Opérateur 1",
      "seuil": 1,
      "visible": true,
      "ack": true,
      "message": "Intervention en cours",
      "saved_at": "2026-12-17T13:35:00.000000Z",
      "editable": false
    },
    {
      "numero": 2,
      "role": "MANAGER",
      "libelle": "Opérateur 2",
      "seuil": 4,
      "visible": true,
      "ack": false,
      "message": "",
      "saved_at": null,
      "editable": true
    },
    {
      "numero": 3,
      "role": "CEO",
      "libelle": "Opérateur 3",
      "seuil": 7,
      "visible": false,
      "ack": false,
      "message": "",
      "saved_at": null,
      "editable": false
    }
  ],
  "incident": {
    "id": 3,
    "debut": "2026-12-17T13:30:00.000000Z",
    "fin": null,
    "en_cours": true,
    "compteur": 4,
    "duree": null,
    "temperature_min": 9.0,
    "temperature_max": 11.0,
    "humidity_min": null,
    "humidity_max": null,
    "ack1": true,
    "ack2": false,
    "ack3": false,
    "message1": "Intervention en cours",
    "message2": "",
    "message3": "",
    "ack1_le": "2026-12-17T13:35:00.000000Z",
    "ack2_le": null,
    "ack3_le": null
  }
}
```

## `POST /api/incident/ack`

Enregistre l'accusé de réception et le commentaire du rôle connecté sur l'incident ouvert.
Session requise, CSRF requis (en-tête `X-CSRFToken`), rôle déduit du profil `Operateur`
(`TECH` → `ack1`, `MANAGER` → `ack2`, `CEO` → `ack3`). L'ADMIN reçoit `403`.

### Corps de la requête

```json
{
  "message": "Intervention en cours",
  "incident_id": 3
}
```

| Champ | Type | Remarque |
|---|---|---|
| `message` | chaîne | Optionnel |
| `incident_id` | entier | Optionnel ; s'il est fourni et ne correspond plus à l'incident ouvert courant, renvoie `409` |

### Réponses

- `200 OK` : état complet identique à `GET /api/incident/status` avec l'ACK horodaté
  (`ackN_le`) et `editable: false` pour le rôle concerné ;
- `400 Bad Request` : `incident_id` invalide ;
- `403 Forbidden` : profil absent, rôle ADMIN ou session expirée ;
- `404 Not Found` : aucun incident en cours ;
- `405 Method Not Allowed` : méthode autre que `POST` ;
- `409 Conflict` : incident modifié ou déjà acquitté pour ce rôle.

## `GET /mesures/export/csv/`

Export CSV des mesures filtrées. Accessible aux rôles `TECH`, `MANAGER`, `CEO`, `ADMIN`.

| Paramètre | Description |
|---|---|
| `date_debut` | Date ISO `YYYY-MM-DD`, incluse |
| `date_fin` | Date ISO `YYYY-MM-DD`, incluse |

Réponse `200 OK` :

- `Content-Type: text/csv; charset=utf-8`
- `Content-Disposition: attachment; filename="mesures_YYYY-MM-DD_HHMMSS.csv"`
- Encodage UTF-8 avec BOM (`\ufeff`) pour une ouverture correcte dans Excel ;
- Colonnes : `ID`, `Température (°C)`, `Humidité (%)`, `Date et heure` ;
- Tri du plus récent au plus ancien ;
- Si aucun résultat : seule la ligne d'en-tête est présente.

Exemple d'URL : `/mesures/export/csv/?date_debut=2026-12-01&date_fin=2026-12-17`.

## Routes web principales

| Route | Méthode | Accès | Description |
|---|---|---|---|
| `/` | GET | authentifié | Redirige vers l'espace du rôle |
| `/login/` | GET/POST | public | Connexion |
| `/logout/` | POST | authentifié | Déconnexion |
| `/tech/` | GET | TECH | Dashboard technicien |
| `/manager/` | GET | MANAGER | Dashboard responsable |
| `/ceo/` | GET | CEO | Dashboard direction (statistiques, ACK) |
| `/espace-admin/` | GET | ADMIN | Dashboard administrateur |
| `/espace-admin/comptes/` | GET | ADMIN | Liste des comptes |
| `/espace-admin/comptes/creer/` | GET/POST | ADMIN | Créer un compte TECH/MANAGER/CEO |
| `/espace-admin/comptes/<pk>/modifier/` | GET/POST | ADMIN | Modifier un compte |
| `/espace-admin/comptes/<pk>/supprimer/` | POST | ADMIN | Supprimer un compte |
| `/espace-admin/comptes/<pk>/basculer/` | POST | ADMIN | Activer / désactiver un compte |
| `/espace-admin/comptes/<pk>/mot-de-passe/` | GET/POST | ADMIN | Réinitialiser le mot de passe |
| `/espace-admin/seuils/` | GET/POST | ADMIN | Configurer les seuils |
| `/incidents/` | GET | tous rôles | Liste des incidents (compteur, ACK, dates, lien détail) |
| `/incidents/<pk>/ack/` | POST | TECH/MANAGER/CEO | Acquitter avec message (formulaire) |
| `/incident/archive/` | GET | tous rôles | Archive des incidents clôturés |
| `/incident/<pk>/` | GET | tous rôles | Fiche détail d'un incident et commentaires |
| `/api/incident/status` | GET | tous rôles | État JSON de l'incident courant |
| `/api/incident/ack` | POST | TECH/MANAGER/CEO | Acquittement JSON du rôle connecté |
| `/mesures/export/csv/` | GET | tous rôles | Export CSV |

Toute tentative d'accès à un espace non autorisé renvoie `403` (ou redirige vers `/login/`
si la session a expiré). Un second acquittement pour le même rôle renvoie `403` via le
formulaire `/incidents/<pk>/ack/` et `409` via `/api/incident/ack`.

## Limitation de débit

DRF applique `AnonRateThrottle` et `UserRateThrottle` configurés par
`DRF_THROTTLE_ANON` (défaut `120/min`) et `DRF_THROTTLE_USER` (défaut `1000/min`).
Une réponse `429 Too Many Requests` peut donc être retournée en cas d'abus.
