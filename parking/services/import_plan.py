"""Import du plan (US1) : vérifie le fichier JSON, puis l'enregistre sous forme de graphe."""
import json
from unicodedata import category

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction

from parking.models import (
    Parking, Niveau, Zone, Noeud, Arc, Place
)


# Une place mesure 52 x 80 : distance minimale entre les centres de deux places.
ECART_MIN_X = 60
ECART_MIN_Y = 80

VALEUR_MAX = 1_000_000  # coordonnées et longueurs
NUMERO_MAX = 99  # niveaux de -99 à 99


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
        or not abs(valeur) <= VALEUR_MAX  # refuse aussi NaN et l'infini
    ):
        raise ValidationError(f"{nom} : nombre invalide.")


def _verifier_texte(valeur, modele, champ, nom):
    """Texte lisible, qui tient dans le champ du modèle."""
    if not isinstance(valeur, str) or not valeur.strip():
        raise ValidationError(f"{nom} : un texte est attendu.")
    if any(category(c) in ("Cc", "Cs") for c in valeur):
        raise ValidationError(f"{nom} : caractère interdit.")
    longueur_max = modele._meta.get_field(champ).max_length
    if len(valeur) > longueur_max:
        raise ValidationError(f"{nom} : {longueur_max} caractères au maximum.")


def _verifier_code(valeur, modele, nom):
    """Un code de parking ou de place sert aussi de niveau dans un topic MQTT (US2)."""
    _verifier_texte(valeur, modele, "code", nom)
    if set(valeur) & set("/+#") or valeur != valeur.strip():
        raise ValidationError(
            f"{nom} : le code ne doit contenir ni « / », « + », « # », ni espace au bord."
        )


def _verifier_noeud(noeud, nom, codes):
    """Un nœud du graphe : entrée, allée ou place."""
    _verifier_champs(noeud, ("code", "x", "y"), nom)
    code = noeud["code"]
    _verifier_code(code, Noeud, f"{nom}, code")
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


def _verifier_acces(entrees, places, arcs, nom):
    """Chaque place doit être atteignable depuis une entrée, en suivant les sens."""
    voisins = {}
    for arc in arcs:
        voisins.setdefault(arc["source"], []).append(arc["cible"])
    atteints, a_visiter = set(entrees), list(entrees)
    while a_visiter:
        for code in voisins.get(a_visiter.pop(), []):
            if code not in atteints:
                atteints.add(code)
                a_visiter.append(code)
    isolees = [p["code"] for p in places if p["code"] not in atteints]
    if isolees:
        raise ValidationError(
            f"{nom} : aucun chemin depuis une entrée vers : {', '.join(isolees[:10])}"
        )


def valider_plan(data):
    """Vérifie tout le plan avant d'écrire en base."""
    _verifier_champs(data, ("code", "nom", "niveaux"), "Parking")
    _verifier_code(data["code"], Parking, "Parking, code")
    _verifier_texte(data["nom"], Parking, "nom", "Parking, nom")
    niveaux = _liste(data, "niveaux", "Parking")
    if not niveaux:
        raise ValidationError("Le parking doit avoir au moins un niveau.")

    numeros = set()
    codes_places = set()  # uniques dans tout le parking (topics MQTT de la US2)
    for niveau in niveaux:
        _verifier_champs(niveau, ("numero", "zones"), "Niveau")
        numero = niveau["numero"]
        if (
            isinstance(numero, bool)
            or not isinstance(numero, int)
            or abs(numero) > NUMERO_MAX
        ):
            raise ValidationError(
                f"Numéro de niveau invalide : entier de -{NUMERO_MAX} à {NUMERO_MAX} attendu."
            )
        if numero in numeros:
            raise ValidationError(f"Numéro de niveau en double : {numero}")
        numeros.add(numero)
        nom = f"Niveau {numero}"
        if "libelle" in niveau:
            _verifier_texte(niveau["libelle"], Niveau, "libelle", f"{nom}, libellé")

        codes, entrees, places, arcs = set(), [], [], []
        for zone in _liste(niveau, "zones", nom):
            _verifier_champs(zone, ("nom",), f"{nom}, zone")
            _verifier_texte(zone["nom"], Zone, "nom", f"{nom}, nom de zone")
            for noeud in _liste(zone, "noeuds", nom):
                _verifier_noeud(noeud, f"{nom}, nœud", codes)
                if noeud.get("type") not in (Noeud.Type.ENTREE, Noeud.Type.ALLEE):
                    raise ValidationError(
                        f"{noeud['code']} : le type doit être ENTREE ou ALLEE."
                    )
                if noeud["type"] == Noeud.Type.ENTREE:
                    entrees.append(noeud["code"])
            for place in _liste(zone, "places", nom):
                _verifier_noeud(place, f"{nom}, place", codes)
                if place["code"] in codes_places:
                    raise ValidationError(f"Code de place déjà utilisé : {place['code']}")
                codes_places.add(place["code"])
                if place.get("type_place", "STANDARD") not in Place.TypePlace.values:
                    raise ValidationError(f"Type de place invalide : {place['code']}")
                if "carte" in place:
                    _verifier_texte(place["carte"], Place, "carte", f"{place['code']}, carte")
                places.append(place)
            arcs += _liste(zone, "arcs", nom)

        if not entrees:
            raise ValidationError(f"{nom} : il faut au moins une entrée.")
        _verifier_espacement(places)
        _verifier_arcs(arcs, codes, nom)
        _verifier_acces(entrees, places, arcs, nom)

    if not codes_places:
        raise ValidationError("Le parking doit avoir au moins une place.")


def _creer_niveau(parking, data):
    """Enregistre un niveau déjà validé : nœuds et places, puis arcs orientés."""
    niveau = Niveau.objects.create(
        parking=parking,
        numero=data["numero"],
        libelle=data.get("libelle", f"Niveau {data['numero']}"),
    )
    noeuds = {}

    def creer_noeud(noeud, type_):
        noeuds[noeud["code"]] = Noeud.objects.create(
            niveau=niveau, code=noeud["code"], type=type_, x=noeud["x"], y=noeud["y"]
        )
        return noeuds[noeud["code"]]

    for zone_data in data["zones"]:
        zone = Zone.objects.create(parking=parking, nom=zone_data["nom"])
        for noeud in zone_data.get("noeuds", []):
            creer_noeud(noeud, noeud["type"])
        for place in zone_data.get("places", []):
            # Sans signal de capteur, l'état est inconnu (valeur par défaut du modèle).
            Place.objects.create(
                noeud=creer_noeud(place, Noeud.Type.PLACE),
                zone=zone,
                type_place=place.get("type_place", Place.TypePlace.STANDARD),
                carte=place.get("carte", settings.CARTE_SIMULATEUR),
            )

    # Après toutes les zones : un arc peut relier deux zones du même niveau.
    Arc.objects.bulk_create(
        Arc(
            source=noeuds[arc["source"]],
            cible=noeuds[arc["cible"]],
            longueur_m=arc["longueur_m"],
        )
        for zone_data in data["zones"]
        for arc in zone_data.get("arcs", [])
    )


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

    for niveau_data in data["niveaux"]:
        _creer_niveau(parking, niveau_data)

    # Activation après importation réussie
    # (un seul parking actif : le nouveau plan remplace l'ancien)
    Parking.objects.filter(actif=True).update(actif=False)
    parking.actif = True
    parking.save(update_fields=["actif"])

    return parking


def importer_fichier_json(fichier):
    """Lecture du fichier JSON envoyé par le gestionnaire."""

    try:
        data = json.load(fichier)
    except (ValueError, RecursionError):  # JSON, encodage ou nombre illisible
        raise ValidationError("Le fichier JSON est invalide.")

    return importer_plan(data)
