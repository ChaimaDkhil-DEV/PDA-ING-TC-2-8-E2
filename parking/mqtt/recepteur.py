"""Réception des messages des capteurs."""

import json
import logging

from django.conf import settings
from django.db import DatabaseError

from parking.exceptions import MessageInvalideException
from parking.models import Place
from parking.services import statut_simulateur
from parking.services.occupation import OccupationService

from . import topics
from .client import creer_client
from .source import SourceCapteurs

journal = logging.getLogger('parking')
ETATS_CAPTEUR = (Place.Etat.LIBRE.value, Place.Etat.OCCUPEE.value)


class RecepteurMqtt(SourceCapteurs):
    def __init__(self, service=None, client=None):
        self._service = service or OccupationService()
        self._client = client or creer_client()
        self._client.on_connect = self._a_la_connexion
        self._client.on_disconnect = self._a_la_deconnexion
        self._client.on_message = lambda client, donnees, m: self.recevoir(m.topic, m.payload)

    def demarrer(self):
        """Écoute jusqu'à l'arrêt du programme ; se reconnecte seul après une coupure."""
        self._client.connect_async(settings.MQTT_HOTE, settings.MQTT_PORT)
        self._client.loop_forever(retry_first_connection=True)

    def arreter(self):
        self._client.disconnect()

    def _a_la_connexion(self, client, donnees, drapeaux, code, proprietes):
        if code.is_failure:
            journal.error('Connexion au broker refusée : %s', code)
            return
        client.subscribe([(topics.TOUS_LES_ETATS, 1), (topics.TOUS_LES_STATUTS, 1)])
        journal.info('Récepteur connecté au broker %s:%s', settings.MQTT_HOTE, settings.MQTT_PORT)

    def _a_la_deconnexion(self, client, donnees, drapeaux, code, proprietes):
        if code.is_failure:
            journal.warning('Connexion au broker perdue, nouvelle tentative...')

    def recevoir(self, topic, contenu):
        """Traite un message. Un message invalide est noté puis ignoré."""
        try:
            message = self._lire_json(contenu)
            code_parking = topics.lire_statut(topic)
            if code_parking is not None:
                statut_simulateur.enregistrer(code_parking, message)
                return
            place = self._controler(topic, message)
            if self._service.traiter(place, message['etat']):
                journal.info('Place %s : %s', place, message['etat'])
        except MessageInvalideException as erreur:
            journal.warning('Message ignoré (%s) : %s', topic, erreur)
        except Place.DoesNotExist:
            journal.warning('Message ignoré (%s) : place supprimée entre-temps', topic)
        except DatabaseError as erreur:
            # L'état sera renvoyé au prochain signe de vie du capteur.
            journal.error('Base de données indisponible : %s', erreur)

    @staticmethod
    def _lire_json(contenu):
        try:
            message = json.loads(contenu)
        except ValueError as erreur:
            raise MessageInvalideException('contenu illisible') from erreur
        if not isinstance(message, dict):
            raise MessageInvalideException('un objet JSON est attendu')
        return message

    @staticmethod
    def _controler(topic, message):
        """Vérifie le topic, l'état, la place et la carte. Renvoie la place."""
        cible = topics.lire_etat(topic)
        if cible is None:
            raise MessageInvalideException('topic inconnu')
        if message.get('etat') not in ETATS_CAPTEUR:
            raise MessageInvalideException('état attendu : LIBRE ou OCCUPEE')
        places = list(
            Place.objects.filter(
                noeud__niveau__parking__actif=True,
                noeud__niveau__parking__code=cible[0],
                noeud__code=cible[1],
            ).select_related('noeud')[:2]
        )
        if not places:
            raise MessageInvalideException('place inconnue')
        if len(places) > 1:
            raise MessageInvalideException('code présent sur plusieurs niveaux')
        place = places[0]
        if place.carte != message.get('carte'):
            raise MessageInvalideException('carte non autorisée pour cette place')
        if place.hors_service:
            raise MessageInvalideException('place hors service')
        return place
