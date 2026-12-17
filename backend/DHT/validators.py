import re

from django.core.exceptions import ValidationError


TELEPHONE_PATTERN = re.compile(r"^\+?[0-9][0-9 .-]{7,24}$")


def valider_telephone(value):
    """Valide un numéro de téléphone réel (pas de valeur factice)."""
    valeur = (value or "").strip()
    if not valeur:
        raise ValidationError("Le numéro de téléphone est obligatoire.")
    if set(valeur) <= {"0"}:
        raise ValidationError("Le numéro de téléphone ne peut pas être composé uniquement de zéros.")
    if not TELEPHONE_PATTERN.match(valeur):
        raise ValidationError(
            "Numéro de téléphone invalide (8 à 25 caractères, chiffres, espaces, +, . ou -)."
        )
    chiffres = re.sub(r"\D", "", valeur)
    if len(chiffres) < 8:
        raise ValidationError("Le numéro de téléphone doit contenir au moins 8 chiffres.")
