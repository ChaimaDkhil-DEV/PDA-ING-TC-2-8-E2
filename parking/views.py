"""Vues du conducteur : écran E1, plan en temps réel (US3). Accès sans compte."""
from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .models import Arc, Niveau, Noeud, Place

# Dimensions du dessin, dans l'unité des coordonnées x, y des nœuds.
LARGEUR_PLACE = 52
HAUTEUR_PLACE = 80
MARGE = 42

LIBELLES = {**dict(Place.Etat.choices), Place.HORS_SERVICE: 'Hors service'}


def _allees(niveau):
    """Tronçons à dessiner. Deux arcs opposés forment une seule allée à double sens."""
    arcs = list(
        Arc.objects.filter(source__niveau=niveau, cible__niveau=niveau)
        .exclude(source__type=Noeud.Type.PLACE)
        .exclude(cible__type=Noeud.Type.PLACE)
        .select_related('source', 'cible')
    )
    couples = {(a.source_id, a.cible_id) for a in arcs}
    allees = []
    for a in arcs:
        double_sens = (a.cible_id, a.source_id) in couples
        if double_sens and a.source_id > a.cible_id:
            continue
        s, c = a.source, a.cible
        allees.append({
            'x1': s.x, 'y1': s.y, 'x2': c.x, 'y2': c.y,
            'xm': (s.x + c.x) / 2, 'ym': (s.y + c.y) / 2,
            'sens_unique': not double_sens,
        })
    return allees


def _cadre(noeuds):
    xs = [n.x for n in noeuds] or [0]
    ys = [n.y for n in noeuds] or [0]
    marge_x, marge_y = MARGE, HAUTEUR_PLACE / 2 + 15
    return {
        'x': min(xs) - marge_x,
        'y': min(ys) - marge_y,
        'largeur': max(xs) - min(xs) + 2 * marge_x,
        'hauteur': max(ys) - min(ys) + 2 * marge_y,
    }


@require_GET
@never_cache
def plan(request):
    niveaux = list(Niveau.objects.filter(parking__actif=True).select_related('parking'))
    if not niveaux:
        return render(request, 'parking/plan.html', {'niveau': None})

    numero = request.GET.get('niveau')
    niveau = next((n for n in niveaux if str(n.numero) == numero), niveaux[0])
    noeuds = list(niveau.noeuds.select_related('place').order_by('code'))

    places = [
        {
            'id': n.pk,
            'code': n.code,
            'x': n.x,
            'y': n.y,
            'type': n.place.type_place,
            'type_libelle': n.place.get_type_place_display(),
            'etat': n.place.etat_affiche,
            'libelle': LIBELLES[n.place.etat_affiche],
        }
        for n in noeuds if n.type == Noeud.Type.PLACE and hasattr(n, 'place')
    ]
    return render(request, 'parking/plan.html', {
        'parking': niveau.parking,
        'niveaux': niveaux,
        'niveau': niveau,
        'places': places,
        'entrees': [n for n in noeuds if n.type == Noeud.Type.ENTREE],
        'allees': _allees(niveau),
        'cadre': _cadre(noeuds),
        'largeur_place': LARGEUR_PLACE,
        'hauteur_place': HAUTEUR_PLACE,
        'legende': [{'etat': e, 'libelle': LIBELLES[e]} for e in LIBELLES],
        'config': {
            'intervalle_ms': settings.PLAN_INTERVALLE_MS,
            'libelles': LIBELLES,
        },
    })


@require_GET
@never_cache
def etat_places(request, niveau_id):
    """État des places d'un niveau, demandé en boucle par le navigateur.

    404 si le niveau n'appartient plus au parking actif (nouveau plan importé).
    """
    niveau = get_object_or_404(Niveau, pk=niveau_id, parking__actif=True)
    places = Place.objects.filter(noeud__niveau=niveau).select_related('noeud')
    return JsonResponse({
        'niveau': niveau.numero,
        'places': [
            {'id': p.pk, 'code': p.noeud.code, 'etat': p.etat_affiche} for p in places
        ],
    })
