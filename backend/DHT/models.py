from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from .validators import valider_telephone


class Dht11(models.Model):
    class Meta:
        ordering = ["-date"]
        indexes = [
            models.Index(fields=["date"], name="dht11_date_idx"),
        ]

    temperature = models.FloatField(null=True)
    humidity = models.FloatField(null=True)
    date = models.DateTimeField(auto_now_add=True, null=True)

    def __str__(self):
        return f"{self.temperature} °C / {self.humidity} %"


class ConfigurationSeuils(models.Model):
    """Seuils uniques de détection, modifiables depuis l'espace ADMIN."""

    temperature_min = models.FloatField(
        default=2.0, verbose_name="Température minimale (°C)"
    )
    temperature_max = models.FloatField(
        default=8.0, verbose_name="Température maximale (°C)"
    )
    humidity_min = models.FloatField(
        default=0.0, verbose_name="Humidité minimale (%)"
    )
    humidity_max = models.FloatField(
        default=100.0, verbose_name="Humidité maximale (%)"
    )
    date_mise_a_jour = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Configuration des seuils"
        verbose_name_plural = "Configuration des seuils"

    def clean(self):
        errors = {}
        if (
            self.temperature_min is not None
            and self.temperature_max is not None
            and self.temperature_min >= self.temperature_max
        ):
            errors["temperature_min"] = (
                "La température minimale doit être strictement inférieure "
                "à la température maximale."
            )
        if self.humidity_min is not None and not (0 <= self.humidity_min <= 100):
            errors["humidity_min"] = "L'humidité minimale doit être entre 0 et 100 %."
        if self.humidity_max is not None and not (0 <= self.humidity_max <= 100):
            errors["humidity_max"] = "L'humidité maximale doit être entre 0 et 100 %."
        if (
            self.humidity_min is not None
            and self.humidity_max is not None
            and self.humidity_min >= self.humidity_max
        ):
            errors["humidity_min"] = (
                "L'humidité minimale doit être strictement inférieure "
                "à l'humidité maximale."
            )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def charger(cls):
        configuration, _ = cls.objects.get_or_create(pk=1)
        return configuration

    def __str__(self):
        return (
            f"Température {self.temperature_min}–{self.temperature_max} °C | "
            f"Humidité {self.humidity_min}–{self.humidity_max} %"
        )


class Incident(models.Model):
    class Meta:
        ordering = ["-debut"]
        constraints = [
            models.UniqueConstraint(
                fields=["en_cours"],
                condition=models.Q(en_cours=True),
                name="unique_incident_en_cours",
            )
        ]

    debut = models.DateTimeField()
    fin = models.DateTimeField(null=True, blank=True)
    en_cours = models.BooleanField(default=True)
    temperature_min = models.FloatField(null=True, blank=True)
    temperature_max = models.FloatField(null=True, blank=True)
    humidity_min = models.FloatField(null=True, blank=True)
    humidity_max = models.FloatField(null=True, blank=True)
    ack1 = models.BooleanField(default=False)
    ack2 = models.BooleanField(default=False)
    ack3 = models.BooleanField(default=False)
    ack1_le = models.DateTimeField(null=True, blank=True)
    ack2_le = models.DateTimeField(null=True, blank=True)
    ack3_le = models.DateTimeField(null=True, blank=True)
    message1 = models.TextField(blank=True)
    message2 = models.TextField(blank=True)
    message3 = models.TextField(blank=True)
    compteur = models.PositiveIntegerField(default=0)
    duree = models.DurationField(null=True, blank=True)
    alerte_temperature_envoyee = models.BooleanField(default=False)
    alerte_humidite_envoyee = models.BooleanField(default=False)
    alerte_retablissement_envoyee = models.BooleanField(default=False)

    def cloturer(self, instant):
        if self.en_cours:
            self.fin = instant
            self.duree = instant - self.debut
            self.en_cours = False
            self.save(update_fields=["fin", "duree", "en_cours"])

    def __str__(self):
        etat = "en cours" if self.en_cours else "clôturé"
        return f"Incident #{self.pk} ({etat})"


class Operateur(models.Model):
    class Role(models.TextChoices):
        TECH = "TECH", "Technical Fridge Manager"
        MANAGER = "MANAGER", "Fridge Manager"
        CEO = "CEO", "CEO"
        ADMIN = "ADMIN", "Administrateur système"

    user = models.OneToOneField(settings.AUTH_USER_MODEL,
                                on_delete=models.CASCADE)
    role = models.CharField(max_length=10, choices=Role.choices)
    telephone = models.CharField(max_length=25, validators=[valider_telephone])

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"
