"""Programme du simulateur : relie SimulateurCapteurs à MQTT."""

import json
import logging
import time
from queue import Empty, Queue
from threading import Event

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import DatabaseError
from django.db.models import Q

from parking.models import Parking, Place, Stationnement
from parking.mqtt import topics
from parking.mqtt.client import creer_client
from parking.mqtt.publieur import PublieurMqtt
from parking.services.occupation import OccupationService
from parking.simulateur import SimulateurCapteurs

journal = logging.getLogger('parking')


class Command(BaseCommand):
    help = 'Simule les capteurs des places : arrivées et départs de voitures.'

    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        # Les messages MQTT arrivent dans un autre fil d'exécution : la file évite les conflits.
        self.commandes = Queue()
        self.connexion = Event()
        self.publieur = None
        self.parking = None
        self.simulateur = None

    def handle(self, *args, **options):
        client = creer_client()
        client.on_connect = self._a_la_connexion
        client.on_message = lambda client, donnees, m: self.commandes.put((m.topic, m.payload))
        self.publieur = PublieurMqtt(client)
        client.connect_async(settings.MQTT_HOTE, settings.MQTT_PORT)
        client.loop_start()
        self.stdout.write('Simulateur lancé (Ctrl+C pour quitter). Pilotage : page /simulateur/')
        if Parking.en_service() is None:
            self.stdout.write("Aucun plan actif : en attente de l'import d'un plan.")
        try:
            self._boucler(client)
        except KeyboardInterrupt:
            pass
        finally:
            client.disconnect()
            client.loop_stop()

    def _a_la_connexion(self, client, donnees, drapeaux, code, proprietes):
        if code.is_failure:
            journal.error('Connexion au broker refusée : %s', code)
            return
        client.subscribe(topics.TOUTES_LES_COMMANDES, qos=1)
        self.connexion.set()
        journal.info('Simulateur connecté au broker')

    def suivre_plan_actif(self):
        """Recommence avec les nouvelles places quand un autre plan a été importé."""
        parking = Parking.en_service()
        if parking == self.parking:
            return
        etats = self._etats_initiaux(parking) if parking else {}
        self.parking = parking
        if parking is None:
            self.simulateur = None
            journal.warning("Aucun plan actif : en attente de l'import d'un plan.")
            return
        self.simulateur = SimulateurCapteurs(
            etats,
            lambda code, etat: self.publieur.publier(
                topics.etat(parking.code, code), {'carte': settings.CARTE_SIMULATEUR, 'etat': etat}
            ),
        )
        journal.info('Plan « %s » : %s places simulées', parking, len(etats))
        self.simulateur.signaler_tout()

    @staticmethod
    def _etats_initiaux(parking):
        """Reprend la situation enregistrée pour les places en service du simulateur."""
        places = (
            OccupationService()
            .places(parking)
            .filter(carte=settings.CARTE_SIMULATEUR, hors_service=False)
        )
        occupees = set(
            places.filter(
                Q(etat=Place.Etat.OCCUPEE)
                | Q(pk__in=Stationnement.objects.filter(fin__isnull=True).values('place'))
            ).values_list('pk', flat=True)
        )
        return {
            p.noeud.code: SimulateurCapteurs.OCCUPEE
            if p.pk in occupees
            else SimulateurCapteurs.LIBRE
            for p in places
        }

    def _boucler(self, client):
        avant = dernier_signe = time.monotonic()
        dernier_plan = dernier_statut = float('-inf')
        while True:
            time.sleep(0.2)
            maintenant = time.monotonic()
            ecoule, avant = maintenant - avant, maintenant
            if not client.is_connected():
                continue  # la simulation attend le retour du broker

            if maintenant - dernier_plan >= settings.PERIODE_PLAN:
                dernier_plan = maintenant
                try:
                    self.suivre_plan_actif()
                except DatabaseError as erreur:
                    journal.error('Base de données indisponible : %s', erreur)
            commande_recue = self.executer_commandes()
            if self.simulateur is None:
                continue

            self.simulateur.avancer(ecoule)
            if self.connexion.is_set() or maintenant - dernier_signe >= settings.PERIODE_SIGNE_DE_VIE:
                self.connexion.clear()
                self.simulateur.signaler_tout()
                dernier_signe = maintenant
            if commande_recue or maintenant - dernier_statut >= settings.PERIODE_STATUT:
                self.publieur.publier(topics.statut(self.parking.code), self.simulateur.statut())
                dernier_statut = maintenant

    def executer_commandes(self):
        """Exécute les commandes reçues. Renvoie True si l'une d'elles a été acceptée."""
        recue = False
        while True:
            try:
                topic, contenu = self.commandes.get_nowait()
            except Empty:
                return recue
            if self.parking is None or topics.lire_commande(topic) != self.parking.code:
                continue  # commande destinée à un autre parking
            try:
                action = self._executer(json.loads(contenu))
            except (ValueError, KeyError, TypeError) as erreur:
                journal.warning('Commande ignorée : %r', erreur)
                continue
            recue = True
            journal.info('Commande exécutée : %s', action)

    def _executer(self, message):
        action = message['action']
        if action == 'DEMARRER':
            self.simulateur.demarrer(
                int(message['debit_arrivees']), int(message['debit_departs'])
            )
        elif action == 'ARRETER':
            self.simulateur.arreter()
        elif action == 'REINITIALISER':
            self.simulateur.reinitialiser()
        else:
            raise ValueError('action inconnue')
        return action
