"""Import du plan par le gestionnaire (US1)."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from .services.import_plan import importer_fichier_json
from .views_simulateur import administrateur_requis


@administrateur_requis  # en attendant le rôle « gestionnaire » (US7)
@require_http_methods(['GET', 'POST'])
def importer_plan_view(request):
    if request.method == 'POST':
        fichier = request.FILES.get('fichier_plan')
        if not fichier:
            messages.error(request, 'Veuillez sélectionner un fichier.')
        elif not fichier.name.lower().endswith('.json'):
            messages.error(request, 'Format accepté : JSON.')
        else:
            try:
                parking = importer_fichier_json(fichier)
                messages.success(request, f'Parking {parking.nom} importé et activé avec succès.')
            except ValidationError as erreur:
                messages.error(request, ' '.join(erreur.messages))
        return redirect('parking:importer_plan')
    return render(request, 'parking/importer_plan.html')
