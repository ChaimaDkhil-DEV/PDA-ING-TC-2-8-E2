"""Programme du simulateur : relie SimulateurCapteurs à MQTT."""

import json
import logging
import time
from queue import Empty, Queue

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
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

    def handle(self, *args, **options):
        parking = Parking.objects.filter(actif=True).first()
        etats = self._etats_initiaux(parking) if parking else {}
        if not etats:
            raise CommandError(
                "Aucune place à simuler. Lancez d'abord : python manage.py charger_plan_demo"
            )

        # Les messages MQTT arrivent dans un autre fil d'exécution : la file évite les conflits.
        file = Queue()
        client = creer_client()

        def a_la_connexion(client, donnees, drapeaux, code, proprietes):
            if code.is_failure:
                journal.error('Connexion au broker refusée : %s', code)
                return
            client.subscribe(topics.commande(parking.code), qos=1)
            file.put({'action': 'SIGNALER'})
            journal.info('Simulateur connecté : %s places', len(etats))

        client.on_connect = a_la_connexion
        client.on_message = lambda client, donnees, m: file.put(m.payload)

        publieur = PublieurMqtt(client)
        simulateur = SimulateurCapteurs(
            etats,
            lambda code, etat: publieur.publier(
                topics.etat(parking.code, code), {'carte': settings.CARTE_SIMULATEUR, 'etat': etat}
            ),
        )
        client.connect_async(settings.MQTT_HOTE, settings.MQTT_PORT)
        client.loop_start()
        self.stdout.write('Simulateur lancé (Ctrl+C pour quitter). Pilotage : page /simulateur/')
        try:
            self._boucler(client, publieur, simulateur, file, topics.statut(parking.code))
        except KeyboardInterrupt:
            pass
        finally:
            client.disconnect()
            client.loop_stop()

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

    def _boucler(self, client, publieur, simulateur, file, topic_statut):
        avant = dernier_signe = time.monotonic()
        dernier_statut = 0.0
        while True:
            time.sleep(0.2)
            maintenant = time.monotonic()
            ecoule, avant = maintenant - avant, maintenant
            if not client.is_connected():
                continue  # la simulation attend le retour du broker

            commande_recue = self._executer_commandes(simulateur, file)
            simulateur.avancer(ecoule)
            if maintenant - dernier_signe >= settings.PERIODE_SIGNE_DE_VIE:
                simulateur.signaler_tout()
                dernier_signe = maintenant
            if commande_recue or maintenant - dernier_statut >= settings.PERIODE_STATUT:
                publieur.publier(topic_statut, simulateur.statut())
                dernier_statut = maintenant

    @staticmethod
    def _executer_commandes(simulateur, file):
        recue = False
        while True:
            try:
                element = file.get_nowait()
            except Empty:
                return recue
            try:
                message = element if isinstance(element, dict) else json.loads(element)
                action = message['action']
                if action == 'DEMARRER':
                    simulateur.demarrer(
                        int(message['debit_arrivees']), int(message['debit_departs'])
                    )
                elif action == 'ARRETER':
                    simulateur.arreter()
                elif action == 'REINITIALISER':
                    simulateur.reinitialiser()
                elif action == 'SIGNALER':
                    simulateur.signaler_tout()
                else:
                    raise ValueError('action inconnue')
            except (ValueError, KeyError, TypeError) as erreur:
                journal.warning('Commande ignorée : %r', erreur)
                continue
            recue = True
            journal.info('Commande exécutée : %s', action)
