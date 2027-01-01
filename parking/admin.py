from django.contrib import admin

from .models import Arc, Niveau, Noeud, Parking, Place, Stationnement, Zone

admin.site.register([Parking, Niveau, Zone, Noeud, Arc, Place, Stationnement])
