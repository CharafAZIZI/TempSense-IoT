from django.db import transaction
from django.utils import timezone
from rest_framework import generics
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .models import Dht11, Incident, Operateur
from .serializers import DHT11serialize, IncidentSerializer
from .services import SEUILS_OPERATEURS, operateurs_visibles, traiter_mesure
from .utils import extraire_filtres_dates, filtrer_mesures_par_dates

DEFAULT_LIMIT = 200
MAX_LIMIT = 1000

# Association rôle -> numéro d'opérateur et champs d'acquittement associés.
ROLE_VERS_OPERATEUR = {
    Operateur.Role.TECH: (1, "ack1", "message1", "ack1_le"),
    Operateur.Role.MANAGER: (2, "ack2", "message2", "ack2_le"),
    Operateur.Role.CEO: (3, "ack3", "message3", "ack3_le"),
}

OPERATEURS = (
    (1, Operateur.Role.TECH, "Opérateur 1"),
    (2, Operateur.Role.MANAGER, "Opérateur 2"),
    (3, Operateur.Role.CEO, "Opérateur 3"),
)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def Dlist(request):
    debut_str, fin_str, _, _ = extraire_filtres_dates(request)
    queryset = filtrer_mesures_par_dates(
        Dht11.objects.all(), debut_str, fin_str
    ).order_by("-date")

    total = queryset.count()

    try:
        limit = int(request.query_params.get("limit", DEFAULT_LIMIT))
    except (TypeError, ValueError):
        limit = DEFAULT_LIMIT
    limit = max(1, min(limit, MAX_LIMIT))

    try:
        offset = int(request.query_params.get("offset", 0))
    except (TypeError, ValueError):
        offset = 0
    offset = max(0, offset)

    page = queryset[offset:offset + limit]
    data = DHT11serialize(page, many=True).data
    return Response({
        'data': data,
        'count': total,
        'limit': limit,
        'offset': offset,
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def derniere_mesure(request):
    latest = Dht11.objects.order_by("-date").first()
    if latest is None:
        return Response({'detail': 'no data'}, status=404)
    return Response({'data': DHT11serialize(latest).data})


class Dhtviews(generics.CreateAPIView):
    queryset = Dht11.objects.all()
    serializer_class = DHT11serialize
    # Le capteur ESP8266 envoie sans session : route conservee publique
    permission_classes = [AllowAny]

    def perform_create(self, serializer):
        with transaction.atomic():
            mesure = serializer.save()
            traiter_mesure(mesure)


def _profil_operateur(request):
    return Operateur.objects.filter(user=request.user).first()


def _etat_incident(incident=None, profil=None):
    """Construit l'état de l'incident courant pour le dashboard."""
    if incident is None:
        incident = (
            Incident.objects.filter(en_cours=True).order_by("-debut").first()
        )
    role_courant = profil.role if profil else None
    compteur = incident.compteur if incident else 0
    visibles = set(operateurs_visibles(compteur))

    operateurs = []
    for numero, role, libelle in OPERATEURS:
        if incident is not None:
            ack = getattr(incident, f"ack{numero}")
            message = getattr(incident, f"message{numero}")
            saved_at = getattr(incident, f"ack{numero}_le")
        else:
            ack = False
            message = ""
            saved_at = None
        operateurs.append({
            "numero": numero,
            "role": role,
            "libelle": libelle,
            "seuil": SEUILS_OPERATEURS[role],
            "visible": role in visibles,
            "ack": ack,
            "message": message,
            "saved_at": saved_at.isoformat() if saved_at else None,
            "editable": bool(
                incident is not None
                and incident.en_cours
                and role == role_courant
                and not ack
            ),
        })

    return {
        "en_cours": bool(incident is not None and incident.en_cours),
        "compteur": compteur,
        "role_courant": role_courant,
        "seuils_operateurs": SEUILS_OPERATEURS,
        "operateurs": operateurs,
        "incident": (
            IncidentSerializer(incident).data if incident is not None else None
        ),
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def statut_incident(request):
    """Retourne l'état de l'incident en cours et des opérateurs."""
    profil = _profil_operateur(request)
    if profil is None:
        return Response(
            {"detail": "Profil opérateur requis."}, status=403
        )
    return Response(_etat_incident(profil=profil))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def acquitter_incident(request):
    """Enregistre l'ACK et le commentaire du rôle connecté."""
    profil = _profil_operateur(request)
    if profil is None:
        return Response(
            {"detail": "Profil opérateur requis."}, status=403
        )

    infos = ROLE_VERS_OPERATEUR.get(profil.role)
    if infos is None:
        return Response(
            {"detail": "Ce rôle ne peut pas acquitter un incident."},
            status=403,
        )

    _, champ_ack, champ_message, champ_date = infos
    message = request.data.get("message", "")
    message = "" if message is None else str(message)
    incident_id = request.data.get("incident_id")

    if incident_id not in (None, ""):
        try:
            incident_id = int(incident_id)
        except (TypeError, ValueError):
            return Response(
                {"detail": "Identifiant d'incident invalide."}, status=400
            )
    else:
        incident_id = None

    with transaction.atomic():
        incident = (
            Incident.objects.select_for_update()
            .filter(en_cours=True)
            .order_by("-debut")
            .first()
        )
        if incident is None:
            return Response(
                {"detail": "Aucun incident en cours."}, status=404
            )
        if incident_id is not None and incident_id != incident.pk:
            return Response(
                {"detail": "Incident modifié, rechargez l'état."},
                status=409,
            )
        if getattr(incident, champ_ack):
            return Response(
                {"detail": "Incident déjà acquitté pour ce rôle."},
                status=409,
            )
        setattr(incident, champ_ack, True)
        setattr(incident, champ_message, message)
        setattr(incident, champ_date, timezone.now())
        incident.save(
            update_fields=[champ_ack, champ_message, champ_date]
        )

    return Response(_etat_incident(incident=incident, profil=profil))
