"""Tests de la US2, rangés par critère d'acceptation du cahier des charges.

Ils n'ont pas besoin de broker MQTT : les messages sont donnés directement au récepteur.
"""

import json
import random
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from parking.exceptions import BrokerIndisponibleException
from parking.management.commands.simuler_capteurs import Command as Programme
from parking.models import Niveau, Noeud, Parking, Place
from parking.mqtt import topics
from parking.mqtt.recepteur import RecepteurMqtt
from parking.services import statut_simulateur
from parking.services.occupation import OccupationService
from parking.simulateur import SimulateurCapteurs

LIBRE, OCCUPEE = 'LIBRE', 'OCCUPEE'
CACHE_TEST = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


def creer_parking():
    parking = Parking.objects.create(code='TEST', nom='Test', actif=True)
    return parking, Niveau.objects.create(parking=parking, numero=0, libelle='Niveau 0')


def creer_place(niveau, code, **champs):
    noeud = Noeud.objects.create(niveau=niveau, code=code, type=Noeud.Type.PLACE, x=0, y=0)
    return Place.objects.create(noeud=noeud, **champs)


def creer_simulateur(etats, publies):
    return SimulateurCapteurs(
        etats, lambda code, etat: publies.append((code, etat)), random.Random(1)
    )


class Critere1PilotageTest(SimpleTestCase):
    """L'administrateur peut démarrer, arrêter et réinitialiser le simulateur."""

    def setUp(self):
        self.publies = []
        self.simulateur = creer_simulateur({'A01': LIBRE, 'A02': OCCUPEE}, self.publies)

    def test_rien_ne_bouge_avant_le_demarrage(self):
        self.simulateur.avancer(600)
        self.assertEqual(self.publies, [])

    def test_demarrer(self):
        self.simulateur.demarrer(60, 0)
        self.simulateur.avancer(1)
        self.assertEqual(self.publies, [('A01', OCCUPEE)])

    def test_arreter_garde_les_voitures(self):
        self.simulateur.demarrer(60, 0)
        self.simulateur.avancer(1)
        self.simulateur.arreter()
        self.publies.clear()
        self.simulateur.avancer(600)
        self.assertEqual(self.publies, [])
        self.simulateur.signaler_tout()
        self.assertEqual(self.publies, [('A01', OCCUPEE), ('A02', OCCUPEE)])

    def test_reinitialiser_vide_le_parking(self):
        self.simulateur.demarrer(60, 0)
        self.simulateur.avancer(1)
        self.publies.clear()
        self.simulateur.reinitialiser()
        self.assertEqual(self.publies, [('A01', LIBRE), ('A02', LIBRE)])
        self.assertFalse(self.simulateur.en_marche)
        self.assertEqual(self.simulateur.nb_arrivees, 0)

    def test_debit_negatif_refuse(self):
        with self.assertRaises(ValueError):
            self.simulateur.demarrer(-1, 0)


class Critere2ArriveesDepartsTest(SimpleTestCase):
    """Le simulateur crée des arrivées et des départs."""

    def test_arrivees_et_departs(self):
        publies = []
        simulateur = creer_simulateur({f'A{i}': LIBRE for i in range(10)}, publies)
        simulateur.demarrer(60, 30)
        for _ in range(60):
            simulateur.avancer(1)
        self.assertGreater(simulateur.nb_arrivees, 0)
        self.assertGreater(simulateur.nb_departs, 0)
        self.assertEqual(len(publies), simulateur.nb_arrivees + simulateur.nb_departs)

    def test_debit_moyen_respecte(self):
        simulateur = creer_simulateur({f'A{i}': LIBRE for i in range(5000)}, [])
        simulateur.demarrer(30, 0)
        for _ in range(100 * 60 * 5):  # 100 minutes, par pas de 0,2 s
            simulateur.avancer(0.2)
        self.assertAlmostEqual(simulateur.nb_arrivees, 3000, delta=200)

    def test_parking_plein_ou_vide(self):
        publies = []
        plein = creer_simulateur({'A01': OCCUPEE}, publies)
        plein.demarrer(120, 0)
        plein.avancer(10)
        vide = creer_simulateur({'A01': LIBRE}, publies)
        vide.demarrer(0, 120)
        vide.avancer(10)
        self.assertEqual(publies, [])


@override_settings(CACHES=CACHE_TEST)
class Critere3EtatDesPlacesTest(TestCase):
    """L'état des places change en conséquence."""

    def setUp(self):
        self.parking, self.niveau = creer_parking()
        self.place = creer_place(self.niveau, 'A01')
        self.recepteur = RecepteurMqtt()

    def envoyer(self, etat, carte='SIM-01', code='A01'):
        contenu = json.dumps({'carte': carte, 'etat': etat})
        self.recepteur.recevoir(topics.etat(self.parking.code, code), contenu)
        self.place.refresh_from_db()

    def test_arrivee_puis_depart(self):
        self.envoyer(OCCUPEE)
        self.assertEqual(self.place.etat, OCCUPEE)
        sejour = self.place.stationnements.get()
        self.assertIsNone(sejour.fin)

        self.envoyer(LIBRE)
        self.assertEqual(self.place.etat, LIBRE)
        sejour.refresh_from_db()
        self.assertGreaterEqual(sejour.fin, sejour.debut)

    def test_message_repete_sans_effet(self):
        self.envoyer(OCCUPEE)
        premier_signal = self.place.dernier_signal
        self.envoyer(OCCUPEE)
        self.assertEqual(self.place.stationnements.count(), 1)
        self.assertGreater(self.place.dernier_signal, premier_signal)

    def test_retour_apres_etat_inconnu_garde_le_sejour(self):
        self.envoyer(OCCUPEE)
        self.place.changer_etat(Place.Etat.INCONNU)
        self.envoyer(OCCUPEE)
        self.assertEqual(self.place.stationnements.count(), 1)

    def test_messages_invalides_ignores(self):
        with self.assertLogs('parking', 'WARNING') as journal:
            self.envoyer('PLEINE')
            self.envoyer(['OCCUPEE'])
            self.envoyer(OCCUPEE, carte='AUTRE')
            self.envoyer(OCCUPEE, code='Z99')
            for contenu in (b'pas du json', b'\xff', b'[]'):
                self.recepteur.recevoir(topics.etat(self.parking.code, 'A01'), contenu)
            self.recepteur.recevoir('parking/x/autre', b'{}')
        self.assertEqual(len(journal.output), 8)
        self.place.refresh_from_db()
        self.assertEqual(self.place.etat, 'INCONNU')

    def test_place_hors_service_ignoree(self):
        self.place.hors_service = True
        self.place.save()
        with self.assertLogs('parking', 'WARNING'):
            self.envoyer(OCCUPEE)
        self.assertEqual(self.place.etat, 'INCONNU')
        self.assertEqual(Programme._etats_initiaux(self.parking), {})

    def test_meme_code_sur_deux_niveaux_refuse(self):
        autre = Niveau.objects.create(parking=self.parking, numero=1, libelle='Niveau 1')
        creer_place(autre, 'A01')
        with self.assertLogs('parking', 'WARNING'):
            self.envoyer(OCCUPEE)
        self.assertEqual(self.place.etat, 'INCONNU')

    def test_avec_le_plan_de_demonstration_et_la_us3(self):
        """Un message de capteur change la place sur le plan du conducteur."""
        call_command('charger_plan_demo', verbosity=0)
        etats = Programme._etats_initiaux(Parking.objects.get(actif=True))
        self.assertEqual(len(etats), 44)  # 48 places, dont 4 hors service
        self.assertEqual(etats['003'], OCCUPEE)
        self.recepteur.recevoir(topics.etat('DEMO', '003'), b'{"carte": "SIM-01", "etat": "LIBRE"}')
        place = Place.objects.get(noeud__code='003')
        reponse = self.client.get(reverse('parking:etat_places', args=[place.noeud.niveau_id]))
        self.assertIn({'id': place.pk, 'code': '003', 'etat': 'LIBRE'}, reponse.json()['places'])

    def test_simulateur_et_recepteur_ensemble(self):
        for i in range(2, 11):
            creer_place(self.niveau, f'A{i:02d}')
        etats = Programme._etats_initiaux(self.parking)
        simulateur = SimulateurCapteurs(
            etats, lambda code, etat: self.envoyer(etat, code=code), random.Random(2)
        )
        simulateur.signaler_tout()
        simulateur.demarrer(60, 30)
        with self.assertLogs('parking', 'INFO'):
            for _ in range(30):
                simulateur.avancer(1)
        occupees = OccupationService().places(self.parking).filter(etat=OCCUPEE).count()
        self.assertEqual(occupees, simulateur.nb_arrivees - simulateur.nb_departs)
        # Après un redémarrage, le simulateur retrouve la même situation.
        self.assertEqual(Programme._etats_initiaux(self.parking), simulateur._etats)


    def test_changer_etat_garde_les_stationnements_coherents(self):
        for etat in (OCCUPEE, LIBRE, 'INCONNU'):
            call_command('changer_etat', 'A01', etat, stdout=StringIO())
            self.place.refresh_from_db()
            self.assertEqual(self.place.etat, etat)
            sejour = self.place.stationnements.get()  # jamais de second séjour
            self.assertEqual(sejour.fin is None, etat == OCCUPEE)

    def test_cache_verrouille_n_arrete_pas_le_recepteur(self):
        """Sous Windows, un fichier de cache lu par le site ne peut pas être remplacé."""
        with (
            patch.object(statut_simulateur, 'cache') as verrouille,
            patch.object(statut_simulateur, 'sleep'),
            self.assertLogs('parking', 'WARNING'),
        ):
            verrouille.set.side_effect = verrouille.get.side_effect = PermissionError
            self.recepteur.recevoir(topics.statut(self.parking.code), b'{"en_marche": true}')
            self.assertIsNone(statut_simulateur.lire(self.parking.code))

    def test_place_supprimee_pendant_le_traitement(self):
        with (
            patch.object(OccupationService, 'traiter', side_effect=Place.DoesNotExist),
            self.assertLogs('parking', 'WARNING'),
        ):
            self.envoyer(OCCUPEE)


class SuiviDuPlanTest(TestCase):
    """Le simulateur suit le plan actif, sans qu'il faille le relancer après un import."""

    def setUp(self):
        self.publies = []
        self.programme = Programme()
        self.programme.publieur = self

    def publier(self, topic, message):
        self.publies.append((topic, message['etat']))

    def suivre(self):
        with self.assertLogs('parking'):
            self.programme.suivre_plan_actif()

    def test_attend_un_plan_puis_le_simule(self):
        with self.assertNoLogs('parking'):
            self.programme.suivre_plan_actif()
        self.assertIsNone(self.programme.simulateur)
        _, niveau = creer_parking()
        creer_place(niveau, 'A01')
        self.suivre()
        self.assertEqual(self.publies, [(topics.etat('TEST', 'A01'), LIBRE)])

    def test_change_de_plan(self):
        ancien, niveau = creer_parking()
        creer_place(niveau, 'A01')
        self.suivre()
        premier = self.programme.simulateur
        premier.demarrer(60, 0)
        with self.assertNoLogs('parking'):
            self.programme.suivre_plan_actif()  # même plan : la simulation continue
        self.assertIs(self.programme.simulateur, premier)

        ancien.actif = False
        ancien.save()
        nouveau = Parking.objects.create(code='NEUF', nom='Neuf', actif=True)
        creer_place(Niveau.objects.create(parking=nouveau, numero=0, libelle='RDC'), 'B01')
        self.publies.clear()
        self.suivre()
        self.assertEqual(self.publies, [(topics.etat('NEUF', 'B01'), LIBRE)])
        self.assertFalse(self.programme.simulateur.en_marche)

    def test_seules_les_commandes_du_plan_actif_sont_executees(self):
        _, niveau = creer_parking()
        creer_place(niveau, 'A01')
        self.suivre()
        demarrer = b'{"action": "DEMARRER", "debit_arrivees": 1, "debit_departs": 1}'
        self.programme.commandes.put((topics.commande('ANCIEN'), demarrer))
        self.assertFalse(self.programme.executer_commandes())
        self.assertFalse(self.programme.simulateur.en_marche)
        self.programme.commandes.put((topics.commande('TEST'), demarrer))
        with self.assertLogs('parking'):
            self.assertTrue(self.programme.executer_commandes())
        self.assertTrue(self.programme.simulateur.en_marche)


@override_settings(CACHES=CACHE_TEST)
class ConsoleTest(TestCase):
    """Écran E5 : accès, commandes et messages."""

    def setUp(self):
        cache.clear()
        self.parking, self.niveau = creer_parking()
        creer_place(self.niveau, 'A01')
        self.admin = User.objects.create_superuser('admin', password='x')
        self.client.force_login(self.admin)

    def mettre_en_ligne(self):
        statut_simulateur.enregistrer(
            self.parking.code, {'en_marche': False, 'nb_arrivees': 0, 'nb_departs': 0}
        )

    def commander(self, **donnees):
        return self.client.post(reverse('parking:console_commande'), donnees)

    def test_acces_reserve_a_l_administrateur(self):
        self.assertEqual(self.client.get(reverse('parking:console')).status_code, 200)
        self.client.force_login(User.objects.create_user('gest', password='x'))
        for nom in ('console', 'console_etat'):
            self.assertEqual(self.client.get(reverse(f'parking:{nom}')).status_code, 403)
        self.assertEqual(self.commander(action='ARRETER').status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('parking:console')).status_code, 302)

    @patch('parking.views_simulateur.publier_une_fois')
    def test_les_trois_commandes(self, publier):
        self.mettre_en_ligne()
        self.assertEqual(
            self.commander(action='DEMARRER', debit_arrivees=30, debit_departs=10).status_code, 200
        )
        topic, message = publier.call_args.args
        self.assertEqual(topic, f'parking/{self.parking.code}/simulateur/commande')
        self.assertEqual(message, {'action': 'DEMARRER', 'debit_arrivees': 30, 'debit_departs': 10})
        for action in ('ARRETER', 'REINITIALISER'):
            self.assertEqual(self.commander(action=action).status_code, 200)
            self.assertEqual(publier.call_args.args[1]['action'], action)

    @patch('parking.views_simulateur.publier_une_fois')
    def test_commandes_refusees(self, publier):
        self.mettre_en_ligne()
        for donnees in (
            {'action': 'EXPLOSER'},
            {'action': 'DEMARRER'},
            {'action': 'DEMARRER', 'debit_arrivees': -1, 'debit_departs': 5},
            {'action': 'DEMARRER', 'debit_arrivees': 500, 'debit_departs': 5},
        ):
            self.assertEqual(self.commander(**donnees).status_code, 400)
        publier.assert_not_called()

    def test_simulateur_hors_ligne(self):
        reponse = self.commander(action='ARRETER')
        self.assertEqual(reponse.status_code, 503)
        self.assertIn('hors ligne', reponse.json()['erreur'])

    @patch(
        'parking.views_simulateur.publier_une_fois',
        side_effect=BrokerIndisponibleException('Broker injoignable.'),
    )
    def test_broker_indisponible(self, publier):
        self.mettre_en_ligne()
        reponse = self.commander(action='ARRETER')
        self.assertEqual(
            (reponse.status_code, reponse.json()['erreur']), (503, 'Broker injoignable.')
        )

    def test_etat_json(self):
        RecepteurMqtt().recevoir(topics.statut(self.parking.code), b'{"en_marche": true}')
        donnees = self.client.get(reverse('parking:console_etat')).json()
        self.assertTrue(donnees['simulateur']['en_marche'])
        self.assertEqual(donnees['totaux']['INCONNU'], 1)
        self.assertEqual(donnees['places'][0]['code'], 'A01')
