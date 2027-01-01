
from django.shortcuts import render, redirect
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.views.decorators.http import require_http_methods

from parking.services.import_plan import importer_fichier_json


@require_http_methods(["GET", "POST"])
def importer_plan_view(request):

    if request.method == "POST":

        fichier = request.FILES.get("fichier_plan")

        if not fichier:
            messages.error(request, "Veuillez sélectionner un fichier.")
            return redirect("importer_plan")

        if not fichier.name.lower().endswith(".json"):
            messages.error(request, "Format accepté : JSON.")
            return redirect("importer_plan")

        try:
            parking = importer_fichier_json(fichier)

            messages.success(
                request,
                f"Parking {parking.nom} importé et activé avec succès."
            )

            return redirect("importer_plan")

        except ValidationError as e:
            messages.error(request, str(e))

        except Exception as e:
            messages.error(
                request,
                f"Erreur pendant l'importation : {e}"
            )

    return render(request, "parking/importer_plan.html")
