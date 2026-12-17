import csv
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Max, Min
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import (
    CompteCreationForm,
    CompteModificationForm,
    ConfigurationSeuilsForm,
    ReinitialiserMotDePasseForm,
)
from .models import ConfigurationSeuils, Dht11, Incident, Operateur
from .services import SEUILS_OPERATEURS
from .utils import (
    extraire_filtres_dates,
    filtrer_mesures_par_dates,
    formater_date_locale,
)


def role_required(*roles):
    """Restreint une vue aux utilisateurs authentifiés ayant un des rôles."""

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            profil = (
                Operateur.objects.filter(user=request.user)
                .select_related("user")
                .first()
            )
            if profil is None or profil.role not in roles:
                return HttpResponseForbidden("Accès refusé")
            request.profil = profil
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator


def _contexte_mesures(request, **extra):
    debut_str, fin_str, _, _ = extraire_filtres_dates(request)
    queryset = filtrer_mesures_par_dates(
        Dht11.objects.all(), debut_str, fin_str
    )
    parametres = []
    if debut_str:
        parametres.append(f"date_debut={debut_str}")
    if fin_str:
        parametres.append(f"date_fin={fin_str}")
    context = {
        "date_debut": debut_str,
        "date_fin": fin_str,
        "export_query": "&".join(parametres),
        "profil": getattr(request, "profil", None),
        "seuils": ConfigurationSeuils.charger(),
        "nb_mesures_filtrees": queryset.count(),
    }
    context.update(extra)
    return context, queryset


@login_required
def dashboard(request):
    profil = Operateur.objects.filter(user=request.user).first()
    if profil is None:
        return HttpResponseForbidden("Profil requis")
    destinations = {
        Operateur.Role.TECH: "dashboard_tech",
        Operateur.Role.MANAGER: "dashboard_manager",
        Operateur.Role.CEO: "dashboard_ceo",
        Operateur.Role.ADMIN: "dashboard_admin",
    }
    return redirect(destinations[profil.role])


@role_required("TECH")
def dashboard_tech(request):
    context, _ = _contexte_mesures(
        request,
        role_code="TECH",
        role_label="Technicien",
        role_titre="Espace Technicien",
    )
    return render(request, "dashboard_tech.html", context)


@role_required("MANAGER")
def dashboard_manager(request):
    context, _ = _contexte_mesures(
        request,
        role_code="MANAGER",
        role_label="Responsable réfrigérateur",
        role_titre="Espace Responsable",
    )
    return render(request, "dashboard_manager.html", context)


@role_required("CEO")
def dashboard_ceo(request):
    context, queryset = _contexte_mesures(
        request,
        role_code="CEO",
        role_label="Directeur",
        role_titre="Espace Direction",
    )
    agregats = queryset.aggregate(
        temperature_moyenne=Avg("temperature"),
        temperature_min=Min("temperature"),
        temperature_max=Max("temperature"),
        humidite_moyenne=Avg("humidity"),
        humidite_min=Min("humidity"),
        humidite_max=Max("humidity"),
    )
    incidents = Incident.objects.all()
    context["stats"] = {
        "total_mesures": queryset.count(),
        "temperature_moyenne": agregats["temperature_moyenne"],
        "temperature_min": agregats["temperature_min"],
        "temperature_max": agregats["temperature_max"],
        "humidite_moyenne": agregats["humidite_moyenne"],
        "humidite_min": agregats["humidite_min"],
        "humidite_max": agregats["humidite_max"],
        "incidents_ouverts": incidents.filter(en_cours=True).count(),
        "incidents_clotures": incidents.filter(en_cours=False).count(),
        "ack1": incidents.filter(ack1=True).count(),
        "ack2": incidents.filter(ack2=True).count(),
        "ack3": incidents.filter(ack3=True).count(),
    }
    return render(request, "dashboard_ceo.html", context)


@role_required("ADMIN")
def dashboard_admin(request):
    context, _ = _contexte_mesures(
        request,
        role_code="ADMIN",
        role_label="Administrateur",
        role_titre="Espace Administrateur",
    )
    context["seuils"] = ConfigurationSeuils.charger()
    context["nb_comptes"] = Operateur.objects.filter(
        role__in=[
            Operateur.Role.TECH,
            Operateur.Role.MANAGER,
            Operateur.Role.CEO,
        ]
    ).count()
    context["nb_incidents_ouverts"] = Incident.objects.filter(
        en_cours=True
    ).count()
    context["nb_incidents_clotures"] = Incident.objects.filter(
        en_cours=False
    ).count()
    return render(request, "dashboard_admin.html", context)


@role_required("TECH", "MANAGER", "CEO", "ADMIN")
def incidents(request):
    role = request.profil.role
    seuil_role = SEUILS_OPERATEURS.get(role)
    liste_incidents = list(Incident.objects.order_by("-debut"))
    for incident in liste_incidents:
        incident.peut_acquitter = bool(
            incident.en_cours
            and seuil_role is not None
            and incident.compteur >= seuil_role
        )
        incident.en_attente_seuil = bool(
            incident.en_cours
            and seuil_role is not None
            and incident.compteur < seuil_role
        )
    return render(request, "incidents.html", {
        "incidents": liste_incidents,
        "profil": request.profil,
        "seuils": ConfigurationSeuils.charger(),
        "seuil_role": seuil_role,
        "nb_ouverts": Incident.objects.filter(en_cours=True).count(),
        "nb_clotures": Incident.objects.filter(en_cours=False).count(),
    })


@role_required("TECH", "MANAGER", "CEO", "ADMIN")
def incident_archive(request):
    incidents_fermes = Incident.objects.filter(en_cours=False).order_by(
        "-fin", "-debut"
    )
    return render(request, "incident_archive.html", {
        "incidents": incidents_fermes,
        "profil": request.profil,
        "nb_incidents": incidents_fermes.count(),
    })


@role_required("TECH", "MANAGER", "CEO", "ADMIN")
def incident_detail(request, pk):
    incident = get_object_or_404(Incident, pk=pk)
    return render(request, "incident_detail.html", {
        "incident": incident,
        "profil": request.profil,
    })


@role_required("TECH", "MANAGER", "CEO")
@require_POST
def acquitter(request, pk):
    profil = request.profil
    incident = get_object_or_404(Incident, pk=pk)
    n = {"TECH": 1, "MANAGER": 2, "CEO": 3}[profil.role]
    ack = f"ack{n}"
    msg = f"message{n}"
    date_ack = f"ack{n}_le"
    if getattr(incident, ack):
        return HttpResponseForbidden("Incident déjà acquitté pour ce rôle")
    setattr(incident, ack, True)
    setattr(incident, msg, request.POST.get("message", ""))
    setattr(incident, date_ack, timezone.now())
    incident.save(update_fields=[ack, msg, date_ack])
    return redirect("incidents")


@role_required("TECH", "MANAGER", "CEO", "ADMIN")
def exporter_mesures(request):
    debut_str, fin_str, _, _ = extraire_filtres_dates(request)
    queryset = filtrer_mesures_par_dates(
        Dht11.objects.all(), debut_str, fin_str
    ).order_by("-date")
    horodatage = timezone.localtime().strftime("%Y-%m-%d_%H%M%S")
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="mesures_{horodatage}.csv"'
    )
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["ID", "Température (°C)", "Humidité (%)", "Date et heure"])
    for mesure in queryset:
        writer.writerow([
            mesure.id,
            mesure.temperature,
            mesure.humidity,
            formater_date_locale(mesure.date),
        ])
    return response


# =====================================
# ESPACE ADMINISTRATEUR
# =====================================

@role_required("ADMIN")
def admin_seuils(request):
    seuils = ConfigurationSeuils.charger()
    if request.method == "POST":
        form = ConfigurationSeuilsForm(request.POST, instance=seuils)
        if form.is_valid():
            form.save()
            messages.success(request, "Seuils enregistrés et appliqués.")
            return redirect("dashboard_admin")
    else:
        form = ConfigurationSeuilsForm(instance=seuils)
    return render(request, "admin_seuils.html", {
        "form": form,
        "seuils": seuils,
        "profil": request.profil,
    })


@role_required("ADMIN")
def admin_comptes(request):
    comptes = Operateur.objects.select_related("user").order_by(
        "role", "user__username"
    )
    return render(request, "admin_comptes.html", {
        "comptes": comptes,
        "profil": request.profil,
    })


@role_required("ADMIN")
def admin_compte_creer(request):
    if request.method == "POST":
        form = CompteCreationForm(request.POST)
        if form.is_valid():
            operateur = form.save()
            messages.success(
                request, f"Compte {operateur.user.username} créé."
            )
            return redirect("admin_comptes")
    else:
        form = CompteCreationForm()
    return render(request, "admin_compte_form.html", {
        "form": form,
        "titre": "Créer un compte",
        "profil": request.profil,
    })


@role_required("ADMIN")
def admin_compte_modifier(request, pk):
    operateur = get_object_or_404(
        Operateur.objects.select_related("user"), pk=pk
    )
    if operateur.role == Operateur.Role.ADMIN:
        return HttpResponseForbidden(
            "Le compte administrateur ne peut pas être modifié ici."
        )
    if request.method == "POST":
        form = CompteModificationForm(request.POST, operateur=operateur)
        if form.is_valid():
            form.save()
            messages.success(request, "Compte modifié.")
            return redirect("admin_comptes")
    else:
        form = CompteModificationForm(operateur=operateur)
    return render(request, "admin_compte_form.html", {
        "form": form,
        "titre": f"Modifier le compte {operateur.user.username}",
        "profil": request.profil,
    })


@role_required("ADMIN")
@require_POST
def admin_compte_supprimer(request, pk):
    operateur = get_object_or_404(
        Operateur.objects.select_related("user"), pk=pk
    )
    if operateur.role == Operateur.Role.ADMIN:
        return HttpResponseForbidden(
            "Le compte administrateur ne peut pas être supprimé ici."
        )
    username = operateur.user.username
    operateur.user.delete()
    messages.success(request, f"Compte {username} supprimé.")
    return redirect("admin_comptes")


@role_required("ADMIN")
@require_POST
def admin_compte_basculer(request, pk):
    operateur = get_object_or_404(
        Operateur.objects.select_related("user"), pk=pk
    )
    if operateur.role == Operateur.Role.ADMIN:
        return HttpResponseForbidden(
            "Le compte administrateur ne peut pas être désactivé ici."
        )
    utilisateur = operateur.user
    utilisateur.is_active = not utilisateur.is_active
    utilisateur.save(update_fields=["is_active"])
    etat = "activé" if utilisateur.is_active else "désactivé"
    messages.success(
        request, f"Compte {utilisateur.username} {etat}."
    )
    return redirect("admin_comptes")


@role_required("ADMIN")
def admin_compte_reinitialiser(request, pk):
    operateur = get_object_or_404(
        Operateur.objects.select_related("user"), pk=pk
    )
    if operateur.role == Operateur.Role.ADMIN:
        return HttpResponseForbidden(
            "Le mot de passe administrateur ne peut pas être réinitialisé ici."
        )
    if request.method == "POST":
        form = ReinitialiserMotDePasseForm(
            request.POST, utilisateur=operateur.user
        )
        if form.is_valid():
            form.save()
            messages.success(
                request,
                f"Mot de passe de {operateur.user.username} réinitialisé.",
            )
            return redirect("admin_comptes")
    else:
        form = ReinitialiserMotDePasseForm(utilisateur=operateur.user)
    return render(request, "admin_reset_password.html", {
        "form": form,
        "compte": operateur,
        "profil": request.profil,
    })
