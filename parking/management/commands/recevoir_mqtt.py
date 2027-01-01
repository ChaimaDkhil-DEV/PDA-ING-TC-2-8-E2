from django.core.management.base import BaseCommand

from parking.mqtt.recepteur import RecepteurMqtt


class Command(BaseCommand):
    help = "Reçoit les messages des capteurs et met à jour l'état des places."

    def handle(self, *args, **options):
        recepteur = RecepteurMqtt()
        self.stdout.write('Récepteur MQTT lancé (Ctrl+C pour quitter).')
        try:
            recepteur.demarrer()
        except KeyboardInterrupt:
            recepteur.arreter()
