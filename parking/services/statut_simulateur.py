"""Dernier statut du simulateur, partagé entre le récepteur MQTT et le site."""

import logging
from time import sleep

from django.conf import settings
from django.core.cache import cache

journal = logging.getLogger('parking')
ESSAIS = 5


def _cle(code_parking):
    return f'statut-simulateur-{code_parking}'


def _reessayer(operation):
    """Sous Windows, un fichier de cache ouvert par un autre programme est verrouillé.

    Le verrou ne dure qu'un instant : on réessaie, sans jamais arrêter l'appelant.
    """
    for _ in range(ESSAIS):
        try:
            return operation()
        except OSError as erreur:
            derniere = erreur
            sleep(0.02)
    journal.warning('Statut du simulateur inaccessible : %s', derniere)
    return None


def enregistrer(code_parking, statut):
    _reessayer(lambda: cache.set(_cle(code_parking), statut, settings.DUREE_STATUT))


def lire(code_parking):
    """Renvoie le dernier statut, ou None si le simulateur est hors ligne."""
    return _reessayer(lambda: cache.get(_cle(code_parking)))
