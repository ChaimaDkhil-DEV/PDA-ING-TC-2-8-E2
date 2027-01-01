"""Règles de gestion sur l'état des places (critère 3 de la US2)."""

from django.db import transaction

from parking.models import Place, Stationnement


class OccupationService:
    @transaction.atomic
    def traiter(self, place, etat):
        """Applique l'état envoyé par un capteur. Renvoie True si l'état a changé.

        La place et le stationnement sont écrits dans la même transaction :
        ils ne peuvent donc pas se contredire.
        """
        place.refresh_from_db()
        change = place.etat != etat
        place.changer_etat(etat)  # met aussi à jour la date du dernier signal

        # Fait même si l'état n'a pas changé : une place du plan peut être déjà
        # occupée sans qu'un séjour ait été enregistré.
        ouvert = place.stationnements.filter(fin__isnull=True)
        if etat == Place.Etat.LIBRE:
            ouvert.update(fin=place.dernier_signal)
        elif not ouvert.exists():
            Stationnement.objects.create(place=place, debut=place.dernier_signal)
        return change

    def places(self, parking):
        return (
            Place.objects.filter(noeud__niveau__parking=parking)
            .select_related('noeud__niveau')
            .order_by('noeud__niveau__numero', 'noeud__code')
        )

    def derniers_evenements(self, parking, nombre=12):
        """Dernières arrivées et derniers départs, lus dans les stationnements."""
        sejours = Stationnement.objects.filter(
            place__noeud__niveau__parking=parking
        ).select_related('place__noeud')
        arrivees = [
            ('Arrivée', s.place.noeud.code, s.debut) for s in sejours.order_by('-debut')[:nombre]
        ]
        departs = [
            ('Départ', s.place.noeud.code, s.fin)
            for s in sejours.filter(fin__isnull=False).order_by('-fin')[:nombre]
        ]
        return sorted(arrivees + departs, key=lambda e: e[2], reverse=True)[:nombre]
