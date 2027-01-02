"""Plan de démonstration, prêt à l'emploi sans fichier à importer."""
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from parking.models import Arc, Niveau, Noeud, Parking, Place, Zone

CODE = 'DEMO'
COLONNES = 6
TYPES = {1: Place.TypePlace.PMR, 2: Place.TypePlace.PMR, 12: Place.TypePlace.ELECTRIQUE}
OCCUPEES = {3, 4, 9, 14, 17, 20}
HORS_SERVICE = {6, 19}


class Command(BaseCommand):
    help = 'Crée (ou recrée) un parking de démonstration de 48 places sur 2 niveaux.'

    @transaction.atomic
    def handle(self, *args, **options):
        Parking.objects.filter(code=CODE).delete()
        Parking.objects.filter(actif=True).update(actif=False)
        parking = Parking.objects.create(code=CODE, nom='Parking de démonstration', actif=True)
        zone = Zone.objects.create(parking=parking, nom='Zone A')
        for numero, libelle in [(0, 'Rez-de-chaussée'), (1, 'Niveau 1')]:
            self.creer_niveau(parking, zone, numero, libelle)
        self.stdout.write(self.style.SUCCESS('Parking de démonstration créé (48 places).'))

    def creer_niveau(self, parking, zone, numero, libelle):
        niveau = Niveau.objects.create(parking=parking, numero=numero, libelle=libelle)

        def noeud(code, type_, x, y):
            return Noeud.objects.create(niveau=niveau, code=code, type=type_, x=x, y=y)

        def arc(source, cible, longueur, double=False):
            Arc.objects.create(source=source, cible=cible, longueur_m=longueur)
            if double:
                Arc.objects.create(source=cible, cible=source, longueur_m=longueur)

        entree = noeud(f'E{numero + 1}', Noeud.Type.ENTREE, 30, 50)
        # Boucle à sens unique autour des places centrales : allée haute vers la
        # droite, allée basse vers la gauche. Le premier et le dernier point de
        # chaque allée sont les coins de la boucle.
        xs = [30] + [95 + col * 60 for col in range(COLONNES)] + [460]
        dernier = len(xs) - 1
        allees = {}
        for rang, y in enumerate([140, 380]):
            for i, x in enumerate(xs):
                allees[rang, i] = noeud(
                    f'A{rang * len(xs) + i + 1}', Noeud.Type.ALLEE, x, y
                )
        arc(entree, allees[0, 0], 10, double=True)
        for i in range(dernier):
            arc(allees[0, i], allees[0, i + 1], 5)
            arc(allees[1, i + 1], allees[1, i], 5)
        arc(allees[0, dernier], allees[1, dernier], 20)
        arc(allees[1, 0], allees[0, 0], 20)

        i = 0
        for rang, ys in enumerate([(60, 220), (300, 460)]):
            for y in ys:
                for col in range(COLONNES):
                    i += 1
                    n = noeud(f'{numero}{i:02d}', Noeud.Type.PLACE, 95 + col * 60, y)
                    arc(allees[rang, col + 1], n, 5)
                    Place.objects.create(
                        noeud=n,
                        zone=zone,
                        type_place=TYPES.get(i, Place.TypePlace.STANDARD),
                        etat=Place.Etat.OCCUPEE if i in OCCUPEES else Place.Etat.LIBRE,
                        hors_service=i in HORS_SERVICE,
                        dernier_signal=timezone.now(),
                    )
