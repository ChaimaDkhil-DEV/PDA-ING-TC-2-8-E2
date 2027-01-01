"""Simulateur de capteurs : arrivées et départs de voitures (US2).

Cette classe ne connaît ni MQTT ni la base de données. Elle reçoit une fonction
`publier(code, etat)`, ce qui permet de la tester seule.
"""

import random


class SimulateurCapteurs:
    LIBRE = 'LIBRE'
    OCCUPEE = 'OCCUPEE'

    def __init__(self, etats, publier, hasard=None):
        """etats : dictionnaire {code de la place: "LIBRE" ou "OCCUPEE"}."""
        self._etats = dict(etats)
        self._publier = publier
        self._hasard = hasard or random.Random()
        self.en_marche = False
        self.debit_arrivees = 0  # voitures par minute
        self.debit_departs = 0
        self.nb_arrivees = 0
        self.nb_departs = 0

    # --- Critère 1 : démarrer, arrêter, réinitialiser ---

    def demarrer(self, debit_arrivees, debit_departs):
        if debit_arrivees < 0 or debit_departs < 0:
            raise ValueError('Un débit ne peut pas être négatif.')
        self.debit_arrivees = debit_arrivees
        self.debit_departs = debit_departs
        self.en_marche = True

    def arreter(self):
        """Plus d'arrivée ni de départ. Les voitures garées restent en place."""
        self.en_marche = False

    def reinitialiser(self):
        """Arrête la simulation, vide le parking et remet les compteurs à zéro."""
        self.arreter()
        self.nb_arrivees = self.nb_departs = 0
        for code in self._etats:
            self._etats[code] = self.LIBRE
        self.signaler_tout()

    # --- Critère 2 : créer des arrivées et des départs ---

    def avancer(self, secondes):
        """Fait avancer la simulation du nombre de secondes écoulées."""
        if not self.en_marche:
            return
        for _ in range(self._tirer(self.debit_departs, secondes)):
            self.nb_departs += self._changer_une_place(self.OCCUPEE, self.LIBRE)
        for _ in range(self._tirer(self.debit_arrivees, secondes)):
            self.nb_arrivees += self._changer_une_place(self.LIBRE, self.OCCUPEE)

    def _tirer(self, debit, secondes):
        """Nombre de voitures pendant cette durée, au hasard, avec le bon débit moyen.

        Exemple : 30 voitures/min pendant 1 s = 0,5 voiture, soit une chance sur deux.
        """
        attendu = debit * secondes / 60
        entier = int(attendu)
        return entier + (self._hasard.random() < attendu - entier)

    def _changer_une_place(self, avant, apres):
        """Choisit une place au hasard et change son état. Renvoie 0 si aucune ne convient."""
        candidates = [code for code, etat in self._etats.items() if etat == avant]
        if not candidates:
            return 0  # parking plein (arrivée) ou vide (départ)
        code = self._hasard.choice(candidates)
        self._etats[code] = apres
        self._publier(code, apres)
        return 1

    # --- Signe de vie et statut ---

    def signaler_tout(self):
        """Renvoie l'état de toutes les places, comme le signe de vie d'un vrai capteur."""
        for code, etat in self._etats.items():
            self._publier(code, etat)

    def statut(self):
        return {
            'en_marche': self.en_marche,
            'debit_arrivees': self.debit_arrivees,
            'debit_departs': self.debit_departs,
            'nb_arrivees': self.nb_arrivees,
            'nb_departs': self.nb_departs,
        }
