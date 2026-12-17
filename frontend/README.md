# Frontend — Templates Django et assets statiques

Le frontend de TempSense IoT est volontairement léger : **Django Templates**, HTML,
CSS et JavaScript vanilla, sans framework SPA ni étape de build npm. Les dépendances
d'interface sont chargées par CDN :

- Bootstrap 5.3.3 (CSS) ;
- Bootstrap Icons 1.11.3 ;
- Chart.js (graphiques).

## Structure

```text
frontend/
├── templates/
│   ├── login.html                 # Connexion
│   ├── dashboard_base.html        # Layout commun : navigation, filtres, cartes, graphiques
│   ├── dashboard_tech.html        # Espace TECH
│   ├── dashboard_manager.html     # Espace MANAGER
│   ├── dashboard_ceo.html         # Espace CEO (statistiques et état ACK)
│   ├── dashboard_admin.html       # Espace ADMIN (raccourcis comptes / seuils)
│   ├── incidents.html             # Liste des incidents et acquittements
│   ├── admin_base.html            # Layout des pages d'administration applicative
│   ├── admin_comptes.html         # Liste et actions sur les comptes
│   ├── admin_compte_form.html     # Création / modification de compte
│   ├── admin_reset_password.html  # Réinitialisation de mot de passe
│   └── admin_seuils.html          # Configuration des seuils
└── static/
    ├── css/app.css                # Styles du dashboard et des pages
    └── js/dashboard.js            # Poll de la dernière mesure, graphiques, tables, session
```

## Intégration Django

Dans `backend/projet/settings.py` :

```python
FRONTEND_DIR = BASE_DIR.parent / "frontend"

TEMPLATES[0]["DIRS"] = [FRONTEND_DIR / "templates"]
STATICFILES_DIRS = [FRONTEND_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
```

En développement, `python manage.py runserver` sert les fichiers statiques. En production,
exécuter `python manage.py collectstatic --noinput` puis mapper `/static/` vers le dossier
`backend/staticfiles/` (voir `docs/deployment.md`).

## Comportement JavaScript

- Les URLs de l'API sont fournies par Django via des attributs `data-*` sur
  `#dashboardMain` (`data-api-get`, `data-api-latest`, `data-login-url`) : aucun hôte
  n'est codé en dur, ce qui facilite un déploiement derrière reverse proxy / Docker.
- Au chargement : appel de `/api/latest` et de `/api/get?limit=200` (avec filtres de dates).
- Toutes les 10 secondes : seul `/api/latest` est interrogé ; l'historique n'est rechargé
  que si une nouvelle mesure est détectée.
- En cas de réponse `401` ou `403` (session expirée), le navigateur est redirigé vers
  `/login/?next=...`.
- Le formulaire de filtre est un GET standard avec `date_debut` et `date_fin`. Le bouton
  « Réinitialiser » recharge l'espace courant sans paramètres. Le bouton « Exporter CSV »
  pointe vers `/mesures/export/csv/` en conservant les filtres actifs.
- Le tableau des incidents affiche les extrêmes température et humidité et les seuils
  actifs ; les boutons d'acquittement sont rendus selon le rôle de l'utilisateur et
  revérifiés côté serveur.

## Modification du frontend

Aucune compilation n'est nécessaire : modifier les templates ou les fichiers
`static/css/app.css` et `static/js/dashboard.js`, puis actualiser la page. Pour une
nouvelle page, étendre `dashboard_base.html` (espaces utilisateurs) ou `admin_base.html`
(pages d'administration applicative).

## Préparation Docker

Le dossier `frontend/` est prêt à être monté séparément dans une future image ou servi
par un reverse proxy : les templates et le statique sont isolés du code Python, et le
JavaScript utilise uniquement des URLs relatives. Les Dockerfiles et `docker-compose`
sont volontairement laissés pour une étape ultérieure.
