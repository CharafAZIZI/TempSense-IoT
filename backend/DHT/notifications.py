import logging

from django.conf import settings
from django.core.mail import send_mail

from .utils import formater_date_locale

logger = logging.getLogger(__name__)


def _format_nombre(valeur):
    return f"{valeur:g}"


def _date_mesure(mesure):
    if mesure.date is None:
        return "date inconnue"
    return formater_date_locale(mesure.date, "%d/%m/%Y %H:%M:%S")


def envoyer_email(sujet, message):
    if not settings.EMAIL_HOST_USER:
        logger.info("Email non configuré : notification ignorée (%s)", sujet)
        return
    try:
        send_mail(
            subject=sujet,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL or settings.EMAIL_HOST_USER,
            recipient_list=[settings.EMAIL_HOST_USER],
            fail_silently=False,
        )
    except Exception:
        logger.exception("Erreur lors de l'envoi de l'email")


def envoyer_telegram(message):
    token = settings.TELEGRAM_BOT_TOKEN
    chat_id = settings.TELEGRAM_CHAT_ID
    if not token or not chat_id:
        logger.info("Telegram non configuré : notification ignorée")
        return
    try:
        import telebot

        bot = telebot.TeleBot(token)
        bot.send_message(chat_id, message)
    except Exception:
        logger.exception("Erreur lors de l'envoi du message Telegram")


def _details_anomalie(mesure, type_anomalie, seuils):
    if type_anomalie == "temperature":
        nom = "Température"
        valeur = mesure.temperature
        unite = "°C"
        minimum = seuils.temperature_min
        maximum = seuils.temperature_max
    else:
        nom = "Humidité"
        valeur = mesure.humidity
        unite = "%"
        minimum = seuils.humidity_min
        maximum = seuils.humidity_max

    if valeur is not None and valeur > maximum:
        seuil = f"seuil maximal dépassé ({_format_nombre(maximum)} {unite})"
    else:
        seuil = f"seuil minimal dépassé ({_format_nombre(minimum)} {unite})"

    return nom, valeur, unite, minimum, maximum, seuil


def envoyer_alerte_incident(mesure, type_anomalie, seuils):
    nom, valeur, unite, minimum, maximum, seuil = _details_anomalie(
        mesure, type_anomalie, seuils
    )
    sujet = f"Alerte TempSense IoT — {nom} hors plage"
    message = (
        f"⚠️ Alerte TempSense IoT — {nom} hors plage\n"
        f"Valeur mesurée : {_format_nombre(valeur)} {unite}\n"
        f"Seuil : {seuil}\n"
        f"Plage autorisée : {_format_nombre(minimum)} – "
        f"{_format_nombre(maximum)} {unite}\n"
        f"Date : {_date_mesure(mesure)}"
    )
    envoyer_email(sujet, message)
    envoyer_telegram(message)


def envoyer_retablissement_incident(mesure, incident, seuils):
    temp = (
        f"{_format_nombre(mesure.temperature)} °C"
        if mesure.temperature is not None
        else "non mesurée"
    )
    hum = (
        f"{_format_nombre(mesure.humidity)} %"
        if mesure.humidity is not None
        else "non mesurée"
    )
    sujet = f"Rétablissement TempSense IoT — Incident #{incident.pk}"
    message = (
        f"✅ Rétablissement TempSense IoT — Incident #{incident.pk} clôturé\n"
        f"Valeurs mesurées : température {temp}, humidité {hum}\n"
        f"Plages autorisées : {_format_nombre(seuils.temperature_min)} – "
        f"{_format_nombre(seuils.temperature_max)} °C | "
        f"{_format_nombre(seuils.humidity_min)} – "
        f"{_format_nombre(seuils.humidity_max)} %\n"
        f"Date : {_date_mesure(mesure)}"
    )
    envoyer_email(sujet, message)
    envoyer_telegram(message)
