"""Contrat commun à toutes les sources de capteurs."""

from abc import ABC, abstractmethod


class SourceCapteurs(ABC):
    """Une source reçoit l'état des places et le transmet à OccupationService."""

    @abstractmethod
    def demarrer(self):
        """Commence à écouter les capteurs."""

    @abstractmethod
    def arreter(self):
        """Arrête l'écoute."""
