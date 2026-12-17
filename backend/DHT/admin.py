from django.contrib import admin

from .models import ConfigurationSeuils, Dht11, Incident, Operateur


@admin.register(Dht11)
class Dht11Admin(admin.ModelAdmin):
    list_display = ("id", "temperature", "humidity", "date")
    list_filter = ("date",)
    readonly_fields = ("date",)


@admin.register(Incident)
class IncidentAdmin(admin.ModelAdmin):
    list_display = (
        "id", "debut", "fin", "en_cours", "compteur",
        "temperature_min", "temperature_max",
        "humidity_min", "humidity_max",
        "ack1", "ack2", "ack3",
    )
    list_filter = ("en_cours", "ack1", "ack2", "ack3")
    readonly_fields = ("duree",)


@admin.register(Operateur)
class OperateurAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "telephone")
    list_filter = ("role",)
    search_fields = ("user__username", "user__first_name", "user__last_name")


@admin.register(ConfigurationSeuils)
class ConfigurationSeuilsAdmin(admin.ModelAdmin):
    list_display = (
        "temperature_min", "temperature_max",
        "humidity_min", "humidity_max", "date_mise_a_jour",
    )

    def has_add_permission(self, request):
        return not ConfigurationSeuils.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
