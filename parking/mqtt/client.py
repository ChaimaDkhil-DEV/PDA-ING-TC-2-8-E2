"""Création d'un client MQTT avec les réglages du projet."""

import paho.mqtt.client as mqtt
from django.conf import settings


def creer_client():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    if settings.MQTT_UTILISATEUR:
        client.username_pw_set(settings.MQTT_UTILISATEUR, settings.MQTT_MOT_DE_PASSE)
    client.reconnect_delay_set(min_delay=1, max_delay=10)
    return client
