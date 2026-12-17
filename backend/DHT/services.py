from django.db import IntegrityError, transaction

from .models import ConfigurationSeuils, Incident
from .notifications import (
    envoyer_alerte_incident,
    envoyer_retablissement_incident,
)


def _hors_plage(valeur, minimum, maximum):
    return valeur is not None and (valeur < minimum or valeur > maximum)


# Visibilité des opérateurs sur le dashboard, exprimée en seuil minimal
# de compteur de mesures hors plage (équivaut à > 0, > 3 et > 6).
SEUILS_OPERATEURS = {
    "TECH": 1,
    "MANAGER": 4,
    "CEO": 7,
}


def operateurs_visibles(compteur):
    """Retourne les rôles d'opérateurs dont la carte doit être affichée."""
    compteur = compteur or 0
    return [
        role
        for role, seuil in SEUILS_OPERATEURS.items()
        if compteur >= seuil
    ]


def _maj_extremes(incident, temp_anormale, t, hum_anormale, h):
    if temp_anormale:
        if incident.temperature_min is None:
            incident.temperature_min = t
        else:
            incident.temperature_min = min(incident.temperature_min, t)
        if incident.temperature_max is None:
            incident.temperature_max = t
        else:
            incident.temperature_max = max(incident.temperature_max, t)
    if hum_anormale:
        if incident.humidity_min is None:
            incident.humidity_min = h
        else:
            incident.humidity_min = min(incident.humidity_min, h)
        if incident.humidity_max is None:
            incident.humidity_max = h
        else:
            incident.humidity_max = max(incident.humidity_max, h)


@transaction.atomic
def traiter_mesure(mesure):
    seuils = ConfigurationSeuils.charger()
    t = mesure.temperature
    h = mesure.humidity

    temp_anormale = _hors_plage(
        t, seuils.temperature_min, seuils.temperature_max
    )
    hum_anormale = _hors_plage(
        h, seuils.humidity_min, seuils.humidity_max
    )

    incident = (
        Incident.objects.select_for_update().filter(en_cours=True).first()
    )

    # Aucune anomalie sur cette mesure
    if not temp_anormale and not hum_anormale:
        if incident is None:
            return
        # Ne pas clôturer si la grandeur anormale n'a pas été mesurée
        temp_ok = incident.temperature_min is None or t is not None
        hum_ok = incident.humidity_min is None or h is not None
        if temp_ok and hum_ok:
            incident.cloturer(mesure.date)
            if not incident.alerte_retablissement_envoyee:
                incident.alerte_retablissement_envoyee = True
                incident.save(update_fields=["alerte_retablissement_envoyee"])
                transaction.on_commit(
                    lambda: envoyer_retablissement_incident(
                        mesure, incident, seuils
                    )
                )
        return

    # Anomalie température et/ou humidité : ouvrir ou mettre à jour l'incident
    if incident is None:
        valeurs = {
            "debut": mesure.date,
            "en_cours": True,
            "compteur": 1,
        }
        if temp_anormale:
            valeurs.update(temperature_min=t, temperature_max=t)
        if hum_anormale:
            valeurs.update(humidity_min=h, humidity_max=h)
        try:
            with transaction.atomic():
                incident = Incident.objects.create(**valeurs)
        except IntegrityError:
            incident = (
                Incident.objects.select_for_update()
                .filter(en_cours=True)
                .first()
            )
            if incident is None:
                return
            _maj_extremes(incident, temp_anormale, t, hum_anormale, h)
            incident.compteur += 1
    else:
        _maj_extremes(incident, temp_anormale, t, hum_anormale, h)
        incident.compteur += 1

    alertes = []
    if temp_anormale and not incident.alerte_temperature_envoyee:
        incident.alerte_temperature_envoyee = True
        alertes.append("temperature")
    if hum_anormale and not incident.alerte_humidite_envoyee:
        incident.alerte_humidite_envoyee = True
        alertes.append("humidite")

    incident.save()

    for type_anomalie in alertes:
        transaction.on_commit(
            lambda typ=type_anomalie: envoyer_alerte_incident(
                mesure, typ, seuils
            )
        )
