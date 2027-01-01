"""Exceptions métier de l'application."""


class ParkingException(Exception):
    """Classe de base de toutes les erreurs métier."""


class MessageInvalideException(ParkingException):
    """Message MQTT mal formé, place inconnue ou carte non autorisée."""


class BrokerIndisponibleException(ParkingException):
    """Le broker MQTT ne répond pas."""
