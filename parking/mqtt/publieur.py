"""Envoi de messages MQTT."""

import json
from threading import Event

from django.conf import settings

from parking.exceptions import BrokerIndisponibleException

from .client import creer_client


class PublieurMqtt:
    """Publie des messages JSON avec un client déjà connecté."""

    def __init__(self, client):
        self._client = client

    def publier(self, topic, message):
        return self._client.publish(topic, json.dumps(message), qos=1)


def publier_une_fois(topic, message, delai=3):
    """Se connecte, envoie un message, attend l'accusé du broker, puis se déconnecte.

    Utilisé par le site web, qui n'a pas de connexion MQTT permanente.
    """
    client = creer_client()
    client.connect_timeout = delai
    connecte = Event()

    def a_la_connexion(client, donnees, drapeaux, code, proprietes):
        if not code.is_failure:
            connecte.set()

    client.on_connect = a_la_connexion
    try:
        client.connect(settings.MQTT_HOTE, settings.MQTT_PORT)
        client.loop_start()
        if not connecte.wait(delai):
            raise BrokerIndisponibleException('Le broker MQTT refuse la connexion.')
        envoi = PublieurMqtt(client).publier(topic, message)
        envoi.wait_for_publish(delai)
        if not envoi.is_published():
            raise BrokerIndisponibleException("Le broker MQTT n'a pas confirmé le message.")
    except (OSError, RuntimeError, ValueError) as erreur:
        raise BrokerIndisponibleException('Le broker MQTT est injoignable.') from erreur
    finally:
        client.disconnect()
        client.loop_stop()
