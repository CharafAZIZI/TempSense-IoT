from rest_framework import serializers

from .models import Dht11, Incident


class DHT11serialize(serializers.ModelSerializer):

    class Meta:
        model = Dht11
        fields = ["id", "temperature", "humidity", "date"]
        read_only_fields = ["id", "date"]

    def validate_temperature(self, value):
        if value is not None and not (-40.0 <= value <= 80.0):
            raise serializers.ValidationError(
                "Température hors plage physique valide (-40 à 80 °C)."
            )
        return value

    def validate_humidity(self, value):
        if value is not None and not (0.0 <= value <= 100.0):
            raise serializers.ValidationError(
                "Humidité invalide : elle doit être comprise entre 0 et 100 %."
            )
        return value


class IncidentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Incident
        fields = [
            "id",
            "debut",
            "fin",
            "en_cours",
            "compteur",
            "duree",
            "temperature_min",
            "temperature_max",
            "humidity_min",
            "humidity_max",
            "ack1",
            "ack2",
            "ack3",
            "message1",
            "message2",
            "message3",
            "ack1_le",
            "ack2_le",
            "ack3_le",
        ]
        read_only_fields = fields
