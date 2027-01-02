"""Change l'état de places à la main, sans broker MQTT ni simulateur."""
import random
import time

from django.core.management.base import BaseCommand, CommandError

from parking.models import Place
from parking.services.occupation import OccupationService


class Command(BaseCommand):
    help = "Change l'état d'une place, ou de places au hasard avec --auto."

    def add_arguments(self, parser):
        parser.add_argument('code', nargs='?', help='Code de la place, par exemple 001')
        parser.add_argument('etat', nargs='?', choices=Place.Etat.values)
        parser.add_argument(
            '--auto', action='store_true',
            help='Change une place au hasard chaque seconde (Ctrl+C pour arrêter)',
        )

    def handle(self, *args, code=None, etat=None, auto=False, **options):
        places = Place.objects.filter(noeud__niveau__parking__actif=True)
        if auto:
            try:
                while True:
                    self.basculer_au_hasard(places)
                    time.sleep(1)
            except KeyboardInterrupt:
                return
        if not code or not etat:
            raise CommandError('Indiquez un code et un état, ou utilisez --auto.')
        trouvees = list(places.filter(noeud__code=code).select_related('noeud'))
        if len(trouvees) != 1:
            raise CommandError(f'{len(trouvees)} place(s) avec le code {code} ; il en faut une.')
        self.changer(trouvees[0], etat)

    def basculer_au_hasard(self, places):
        candidates = list(places.filter(hors_service=False).select_related('noeud'))
        if not candidates:
            raise CommandError('Aucune place en service : lancez charger_plan_demo.')
        place = random.choice(candidates)
        libre = place.etat == Place.Etat.LIBRE
        self.changer(place, Place.Etat.OCCUPEE if libre else Place.Etat.LIBRE)

    def changer(self, place, etat):
        if etat == Place.Etat.INCONNU:
            place.changer_etat(etat)  # le séjour en cours, s'il existe, est conservé
        else:
            OccupationService().traiter(place, etat)
        self.stdout.write(f'Place {place} : {place.get_etat_display()}')
