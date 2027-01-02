"""Écran E5 : console du simulateur (US2). Réservé à l'administrateur."""

from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .acces import administrateur_requis
from .exceptions import BrokerIndisponibleException
from .forms import DEBIT_MAX, CommandeForm
from .models import Parking, Place
from .mqtt import topics
from .mqtt.publieur import publier_une_fois
from .services import statut_simulateur
from .services.occupation import OccupationService

MESSAGES = {
    'DEMARRER': 'Simulateur démarré.',
    'ARRETER': 'Simulateur arrêté. Les voitures garées restent en place.',
    'REINITIALISER': 'Simulateur réinitialisé : toutes les places sont libres.',
}


@administrateur_requis
@require_GET
def console(request):
    return render(
        request, 'parking/console.html', {'parking': Parking.en_service(), 'debit_max': DEBIT_MAX}
    )


@administrateur_requis
@require_GET
def etat(request):
    """État complet de la console, demandé par le navigateur toutes les 2 s."""
    parking = Parking.en_service()
    if parking is None:
        return JsonResponse({'erreur': 'Aucun parking.'}, status=404)
    service = OccupationService()
    places = list(service.places(parking))
    totaux = dict.fromkeys(Place.LIBELLES, 0)
    for p in places:
        totaux[p.etat_affiche] += 1
    return JsonResponse(
        {
            'simulateur': statut_simulateur.lire(parking.code),  # None = hors ligne
            'totaux': totaux,
            'places': [
                {
                    'code': p.noeud.code,
                    'niveau': p.noeud.niveau.libelle,
                    'etat': p.etat_affiche,
                    'libelle': Place.LIBELLES[p.etat_affiche],
                }
                for p in places
            ],
            'evenements': [
                {'type': type_, 'place': code, 'heure': f'{timezone.localtime(date):%H:%M:%S}'}
                for type_, code, date in service.derniers_evenements(parking)
            ],
        }
    )


@administrateur_requis
@require_POST
def commande(request):
    """Envoie une commande au simulateur par MQTT."""
    parking = Parking.en_service()
    if parking is None:
        return JsonResponse({'erreur': 'Aucun parking.'}, status=404)
    formulaire = CommandeForm(request.POST)
    if not formulaire.is_valid():
        erreurs = [f'{formulaire[c].label} : {e[0]}' for c, e in formulaire.errors.items()]
        return JsonResponse({'erreur': ' '.join(erreurs)}, status=400)
    if statut_simulateur.lire(parking.code) is None:
        return JsonResponse(
            {'erreur': 'Le simulateur est hors ligne : lancez recevoir_mqtt et simuler_capteurs.'},
            status=503,
        )
    try:
        publier_une_fois(topics.commande(parking.code), formulaire.cleaned_data)
    except BrokerIndisponibleException as erreur:
        return JsonResponse({'erreur': str(erreur)}, status=503)
    return JsonResponse({'message': MESSAGES[formulaire.cleaned_data['action']]})
