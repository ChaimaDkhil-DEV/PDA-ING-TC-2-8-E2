
import json
from math import hypot

from django.db import transaction
from django.core.exceptions import ValidationError

from parking.models import (
    Parking, Niveau, Zone, Noeud, Arc, Place
)


LARGEUR_PLACE = 52
LONGUEUR_PLACE = 80
ESPACEMENT_MIN = 60


def valider_plan(data):
    """Vérifie la structure et les contraintes du plan."""

    if not isinstance(data, dict):
        raise ValidationError("Le fichier doit contenir un objet JSON.")

    for field in ("code", "nom", "niveaux"):
        if field not in data:
            raise ValidationError(f"Champ obligatoire manquant : {field}")

    if not data["niveaux"]:
        raise ValidationError("Le parking doit avoir au moins un niveau.")

    codes_places = set()

    for niveau in data["niveaux"]:

        if "numero" not in niveau or "zones" not in niveau:
            raise ValidationError("Niveau incomplet.")

        for zone in niveau["zones"]:

            for place in zone.get("places", []):

                code = place.get("code")

                if not code:
                    raise ValidationError("Une place ne possède pas de code.")

                if code in codes_places:
                    raise ValidationError(
                        f"Code de place déjà utilisé : {code}"
                    )

                codes_places.add(code)

                if "x" not in place or "y" not in place:
                    raise ValidationError(
                        f"Coordonnées manquantes pour {code}"
                    )

                if place.get("type_place", "STANDARD") not in Place.TypePlace.values:
                    raise ValidationError(
                        f"Type de place invalide : {code}"
                    )

    # Vérification de l'espacement entre places d'un même niveau.
    for niveau in data["niveaux"]:

        all_places = [
            p
            for zone in niveau["zones"]
            for p in zone.get("places", [])
        ]

        for i, p1 in enumerate(all_places):
            for p2 in all_places[i + 1:]:

                dx = abs(float(p1["x"]) - float(p2["x"]))
                dy = abs(float(p1["y"]) - float(p2["y"]))

                # Rectangles de 52 x 80.
                # Les rectangles doivent être séparés
                # d'au moins 60 unités sur un axe.
                gap_x = dx - LARGEUR_PLACE
                gap_y = dy - LONGUEUR_PLACE

                if max(gap_x, gap_y) < ESPACEMENT_MIN:
                    raise ValidationError(
                        f"Espacement insuffisant entre "
                        f"{p1['code']} et {p2['code']}."
                    )

    return True


@transaction.atomic
def importer_plan(data):
    """
    Importe un plan JSON et remplit les tables :
    parking, niveau, zone, noeud, arc et place.

    Le parking est activé uniquement après validation.
    """

    valider_plan(data)

    code = data["code"]

    if Parking.objects.filter(code=code).exists():
        raise ValidationError("Ce code de parking existe déjà.")

    if Parking.objects.filter(actif=True).exists():
        raise ValidationError(
            "Un autre parking est déjà actif. "
            "Désactivez-le avant l'importation."
        )

    parking = Parking.objects.create(
        code=code,
        nom=data["nom"],
        actif=False
    )

    noeuds = {}
    codes_places = set()

    # 1. Création des niveaux, zones et places
    for niveau_data in data["niveaux"]:

        niveau = Niveau.objects.create(
            parking=parking,
            numero=niveau_data["numero"],
            libelle=niveau_data.get(
                "libelle", f"Niveau {niveau_data['numero']}"
            )
        )

        for zone_data in niveau_data["zones"]:

            zone = Zone.objects.create(
                parking=parking,
                nom=zone_data["nom"]
            )

            # Entrées et allées
            for node_data in zone_data.get("noeuds", []):

                node_code = node_data["code"]

                key = (niveau.numero, node_code)

                if key in noeuds:
                    raise ValidationError(
                        f"Nœud dupliqué : {node_code}"
                    )

                node = Noeud.objects.create(
                    niveau=niveau,
                    code=node_code,
                    type=node_data["type"],
                    x=node_data["x"],
                    y=node_data["y"]
                )

                noeuds[key] = node

            # Places de stationnement
            for place_data in zone_data.get("places", []):

                place_code = place_data["code"]

                if place_code in codes_places:
                    raise ValidationError(
                        f"Code de place dupliqué : {place_code}"
                    )

                codes_places.add(place_code)

                node = Noeud.objects.create(
                    niveau=niveau,
                    code=place_code,
                    type=Noeud.Type.PLACE,
                    x=place_data["x"],
                    y=place_data["y"]
                )

                noeuds[(niveau.numero, place_code)] = node

                Place.objects.create(
                    noeud=node,
                    zone=zone,
                    type_place=place_data.get(
                        "type_place", Place.TypePlace.STANDARD
                    ),
                    hors_service=False,
                    etat=Place.Etat.INCONNU,
                    carte=place_data.get("carte", "SIM-01")
                )

    # 2. Création des arcs orientés
    for niveau_data in data["niveaux"]:

        numero = niveau_data["numero"]

        for zone_data in niveau_data["zones"]:

            for arc_data in zone_data.get("arcs", []):

                source_key = (numero, arc_data["source"])
                cible_key = (numero, arc_data["cible"])

                if source_key not in noeuds:
                    raise ValidationError(
                        f"Nœud source inconnu : {source_key}"
                    )

                if cible_key not in noeuds:
                    raise ValidationError(
                        f"Nœud cible inconnu : {cible_key}"
                    )

                source = noeuds[source_key]
                cible = noeuds[cible_key]

                longueur = float(arc_data["longueur_m"])

                if longueur <= 0:
                    raise ValidationError(
                        "La longueur d'un arc doit être positive."
                    )

                Arc.objects.create(
                    source=source,
                    cible=cible,
                    longueur_m=longueur
                )

    # 3. Activation après importation réussie
    parking.actif = True
    parking.save(update_fields=["actif"])

    return parking


def importer_fichier_json(fichier):
    """Lecture du fichier JSON envoyé par le gestionnaire."""

    try:
        data = json.load(fichier)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValidationError("Le fichier JSON est invalide.")

    return importer_plan(data)
