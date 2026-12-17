from datetime import date

from django.utils import timezone


def parse_date(value):
    """Convertit une date ISO (YYYY-MM-DD) en objet date, sinon None."""
    if not value:
        return None
    try:
        return date.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None


def filtrer_mesures_par_dates(queryset, date_debut=None, date_fin=None):
    """Filtre un queryset de mesures sur une période inclusive."""
    debut = parse_date(date_debut)
    fin = parse_date(date_fin)
    if debut is not None:
        queryset = queryset.filter(date__date__gte=debut)
    if fin is not None:
        queryset = queryset.filter(date__date__lte=fin)
    return queryset


def extraire_filtres_dates(request):
    """Retourne (date_debut_str, date_fin_str, date_debut, date_fin)."""
    debut_str = (request.GET.get("date_debut") or "").strip()
    fin_str = (request.GET.get("date_fin") or "").strip()
    return debut_str, fin_str, parse_date(debut_str), parse_date(fin_str)


def date_locale(value):
    """Retourne une datetime locale quand la valeur est consciente du fuseau."""
    if value is None:
        return None
    if timezone.is_naive(value):
        return value
    return timezone.localtime(value)


def formater_date_locale(value, fmt="%Y-%m-%d %H:%M:%S"):
    """Formate une date en heure locale, ou chaîne vide si absente."""
    valeur = date_locale(value)
    return valeur.strftime(fmt) if valeur is not None else ""
