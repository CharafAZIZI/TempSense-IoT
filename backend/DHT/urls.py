from django.contrib.auth import views as auth_views
from django.urls import path

from . import api, views

urlpatterns = [
    path("api/get", api.Dlist, name="api_get"),
    path("api/latest", api.derniere_mesure, name="api_latest"),
    path("api/post", api.Dhtviews.as_view(), name="api_post"),
    path("api/incident/status", api.statut_incident,
         name="api_incident_status"),
    path("api/incident/ack", api.acquitter_incident,
         name="api_incident_ack"),
    path("login/", auth_views.LoginView.as_view(
        template_name="login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),

    # Espaces par rôle
    path("tech/", views.dashboard_tech, name="dashboard_tech"),
    path("manager/", views.dashboard_manager, name="dashboard_manager"),
    path("ceo/", views.dashboard_ceo, name="dashboard_ceo"),
    path("espace-admin/", views.dashboard_admin, name="dashboard_admin"),

    # Gestion des comptes (ADMIN)
    path("espace-admin/comptes/", views.admin_comptes,
         name="admin_comptes"),
    path("espace-admin/comptes/creer/", views.admin_compte_creer,
         name="admin_compte_creer"),
    path("espace-admin/comptes/<int:pk>/modifier/",
         views.admin_compte_modifier, name="admin_compte_modifier"),
    path("espace-admin/comptes/<int:pk>/supprimer/",
         views.admin_compte_supprimer, name="admin_compte_supprimer"),
    path("espace-admin/comptes/<int:pk>/basculer/",
         views.admin_compte_basculer, name="admin_compte_basculer"),
    path("espace-admin/comptes/<int:pk>/mot-de-passe/",
         views.admin_compte_reinitialiser,
         name="admin_compte_reinitialiser"),

    # Gestion des seuils (ADMIN)
    path("espace-admin/seuils/", views.admin_seuils, name="admin_seuils"),

    # Incidents et export
    path("incidents/", views.incidents, name="incidents"),
    path("incidents/<int:pk>/ack/", views.acquitter, name="ack"),
    path("incident/archive/", views.incident_archive,
         name="incident_archive"),
    path("incident/<int:pk>/", views.incident_detail,
         name="incident_detail"),
    path("mesures/export/csv/", views.exporter_mesures,
         name="export_csv"),

    path('', views.dashboard, name='dashboard'),
]
