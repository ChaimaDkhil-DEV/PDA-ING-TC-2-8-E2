"""Noms des topics MQTT, regroupés au même endroit."""

import re

_TOPIC_ETAT = re.compile(r'^parking/([^/]+)/places/([^/]+)/etat$')
_TOPIC_COMMANDE = re.compile(r'^parking/([^/]+)/simulateur/commande$')
_TOPIC_STATUT = re.compile(r'^parking/([^/]+)/simulateur/statut$')

TOUS_LES_ETATS = 'parking/+/places/+/etat'
TOUS_LES_STATUTS = 'parking/+/simulateur/statut'
TOUTES_LES_COMMANDES = 'parking/+/simulateur/commande'


def etat(code_parking, code_place):
    return f'parking/{code_parking}/places/{code_place}/etat'


def commande(code_parking):
    return f'parking/{code_parking}/simulateur/commande'


def statut(code_parking):
    return f'parking/{code_parking}/simulateur/statut'


def lire_etat(topic):
    """Renvoie (code_parking, code_place) ou None."""
    trouve = _TOPIC_ETAT.match(topic)
    return (trouve[1], trouve[2]) if trouve else None


def lire_commande(topic):
    """Renvoie code_parking ou None."""
    trouve = _TOPIC_COMMANDE.match(topic)
    return trouve[1] if trouve else None


def lire_statut(topic):
    """Renvoie code_parking ou None."""
    trouve = _TOPIC_STATUT.match(topic)
    return trouve[1] if trouve else None
