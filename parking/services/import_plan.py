import json
from math import isfinite

from django.db import transaction
from django.core.exceptions import ValidationError

from parking.models import (
    Parking, Niveau, Zone, Noeud, Arc, Place
)


# Une place mesure 52 x 80 : distance minimale entre les centres de deux places.
ECART_MIN_X = 60
ECART_MIN_Y = 80


def _verifier_champs(objet, champs, nom):
    if not isinstance(objet, dict):
        raise ValidationError(f"{nom} : un objet JSON est attendu.")
    for champ in champs:
        if objet.get(champ) in (None, ""):
            raise ValidationError(f"{nom} : champ obligatoire manquant : {champ}")


def _liste(objet, champ, nom):
    valeur = objet.get(champ, [])
    if not isinstance(valeur, list):
        raise ValidationError(f"{nom} : « {champ} » doit être une liste.")
    return valeur


def _verifier_nombre(valeur, nom):
    if (
        isinstance(valeur, bool)
        or not isinstance(valeur, (int, float))
        or not isfinite(valeur)
    ):
        raise ValidationError(f"{nom} : nombre invalide.")


def _verifier_noeud(noeud, nom, codes):
    """Un nœud du graphe : entrée, allée ou place."""
    _verifier_champs(noeud, ("code", "x", "y"), nom)
    code = noeud["code"]
    if not isinstance(code, str):
        raise ValidationError(f"{nom} : le code doit être un texte.")
    _verifier_nombre(noeud["x"], f"{code}, x")
    _verifier_nombre(noeud["y"], f"{code}, y")
    if code in codes:
        raise ValidationError(f"Code déjà utilisé : {code}")
    codes.add(code)


def _verifier_espacement(places):
    for i, p1 in enumerate(places):
        for p2 in places[i + 1:]:
            if (
                abs(p1["x"] - p2["x"]) < ECART_MIN_X
                and abs(p1["y"] - p2["y"]) < ECART_MIN_Y
            ):
                raise ValidationError(
                    f"Espacement insuffisant entre {p1['code']} et {p2['code']}."
                )


def _verifier_arcs(arcs, codes, nom):
    """Les arcs sont orientés : source vers cible donne le sens de circulation."""
    vus = set()
    for arc in arcs:
        _verifier_champs(arc, ("source", "cible", "longueur_m"), f"{nom}, arc")
        source, cible = arc["source"], arc["cible"]
        for code in (source, cible):
            if not isinstance(code, str) or code not in codes:
                raise ValidationError(f"{nom}, arc : nœud inconnu : {code}")
        if source == cible:
            raise ValidationError(f"{nom} : un arc relie {source} à lui-même.")
        if (source, cible) in vus:
            raise ValidationError(f"{nom} : arc en double : {source} -> {cible}")
        vus.add((source, cible))
        _verifier_nombre(arc["longueur_m"], f"Arc {source} -> {cible}")
        if arc["longueur_m"] <= 0:
            raise ValidationError("La longueur d'un arc doit être positive.")


def valider_plan(data):
    """Vérifie tout le plan avant d'écrire en base."""
    _verifier_champs(data, ("code", "nom", "niveaux"), "Parking")
    niveaux = _liste(data, "niveaux", "Parking")
    if not niveaux:
        raise ValidationError("Le parking doit avoir au moins un niveau.")

    numeros = set()
    codes_places = set()  # uniques dans tout le parking (topics MQTT de la US2)
    for niveau in niveaux:
        _verifier_champs(niveau, ("numero", "zones"), "Niveau")
        numero = niveau["numero"]
        if isinstance(numero, bool) or not isinstance(numero, int) or numero in numeros:
            raise ValidationError(f"Numéro de niveau invalide ou en double : {numero}")
        numeros.add(numero)
        nom = f"Niveau {numero}"

        codes, types, places, arcs = set(), set(), [], []
        for zone in _liste(niveau, "zones", nom):
            _verifier_champs(zone, ("nom",), f"{nom}, zone")
            for noeud in _liste(zone, "noeuds", nom):
                _verifier_noeud(noeud, f"{nom}, nœud", codes)
                if noeud.get("type") not in (Noeud.Type.ENTREE, Noeud.Type.ALLEE):
                    raise ValidationError(
                        f"{noeud['code']} : le type doit être ENTREE ou ALLEE."
                    )
                types.add(noeud["type"])
            for place in _liste(zone, "places", nom):
                _verifier_noeud(place, f"{nom}, place", codes)
                if place["code"] in codes_places:
                    raise ValidationError(f"Code de place déjà utilisé : {place['code']}")
                codes_places.add(place["code"])
                if place.get("type_place", "STANDARD") not in Place.TypePlace.values:
                    raise ValidationError(f"Type de place invalide : {place['code']}")
                places.append(place)
            arcs += _liste(zone, "arcs", nom)

        if Noeud.Type.ENTREE not in types:
            raise ValidationError(f"{nom} : il faut au moins une entrée.")
        _verifier_espacement(places)
        _verifier_arcs(arcs, codes, nom)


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
    # (un seul parking actif : le nouveau plan remplace l'ancien)
    Parking.objects.filter(actif=True).update(actif=False)
    parking.actif = True
    parking.save(update_fields=["actif"])

    return parking


def importer_fichier_json(fichier):
    """Lecture du fichier JSON envoyé par le gestionnaire."""

    try:
        data = json.load(fichier)
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
        raise ValidationError("Le fichier JSON est invalide.")

    return importer_plan(data)
