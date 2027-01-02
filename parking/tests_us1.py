"""Tests de la US1 : import du plan sous forme de graphe, et affichage par la US3."""
import json

from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import Arc, Niveau, Noeud, Parking, Place
from .services.import_plan import importer_plan

EXEMPLE = settings.BASE_DIR / 'exemples' / 'plan_exemple.json'


class ImportPlanTests(TestCase):
    def setUp(self):
        self.data = json.loads(EXEMPLE.read_text(encoding='utf-8'))
        self.zone = self.data['niveaux'][0]['zones'][0]
        self.url = reverse('parking:importer_plan')

    def envoyer(self, contenu, nom='plan.json'):
        return self.client.post(
            self.url, {'fichier_plan': SimpleUploadedFile(nom, contenu)}, follow=True
        )

    def connecter(self):
        self.client.force_login(User.objects.create_superuser('admin'))

    def test_le_plan_devient_un_graphe_oriente(self):
        parking = importer_plan(self.data)
        self.assertTrue(parking.actif)
        self.assertEqual(Niveau.objects.count(), 2)
        self.assertEqual(Place.objects.count(), 24)
        self.assertEqual(Noeud.objects.filter(type='ENTREE').count(), 2)
        self.assertEqual(Noeud.objects.filter(type='ALLEE').count(), 32)
        sens = Arc.objects.filter(source__niveau__numero=0)
        self.assertTrue(sens.filter(source__code='A1', cible__code='A2').exists())
        self.assertFalse(sens.filter(source__code='A2', cible__code='A1').exists())

    def test_le_plan_importe_est_affiche_par_la_us3(self):
        importer_plan(self.data)
        reponse = self.client.get(reverse('parking:plan'))
        self.assertContains(reponse, 'Parking exemple')
        self.assertContains(reponse, 'class="place"', count=12)
        self.assertContains(reponse, 'class="entree"', count=1)
        self.assertIn(True, [a['sens_unique'] for a in reponse.context['allees']])

    def test_le_plan_de_demonstration_client_est_importable(self):
        self.connecter()
        fichier = EXEMPLE.with_name('plan_demo_client.json')
        self.assertContains(self.envoyer(fichier.read_bytes()), 'importé et activé')
        self.assertEqual(Parking.objects.get(actif=True).nom, 'Parking Centre-Ville')
        self.assertEqual(Place.objects.count(), 126)
        self.assertEqual(Place.objects.filter(type_place='PMR').count(), 9)
        self.assertEqual(Place.objects.filter(type_place='ELECTRIQUE').count(), 7)

    def test_le_nouveau_plan_remplace_l_ancien(self):
        call_command('charger_plan_demo', verbosity=0)
        importer_plan(self.data)
        self.assertEqual(Parking.objects.get(actif=True).code, 'EXEMPLE')

    def test_plans_invalides_refuses_sans_rien_enregistrer(self):
        def zone(data):
            return data['niveaux'][0]['zones'][0]

        cas = {
            'niveau absent': lambda d: d.update(niveaux=[]),
            'niveau en double': lambda d: d['niveaux'][1].update(numero=0),
            'sans entrée': lambda d: zone(d)['noeuds'][0].update(type='ALLEE'),
            'type de nœud': lambda d: zone(d)['noeuds'][1].update(type='RAMPE'),
            'places superposées': lambda d: zone(d)['places'][1].update(x=100),
            'code en double': lambda d: zone(d)['places'][1].update(code='001'),
            'coordonnée': lambda d: zone(d)['places'][1].update(x='abc'),
            'arc vers inconnu': lambda d: zone(d)['arcs'][0].update(cible='Z9'),
            'arc en double': lambda d: zone(d)['arcs'].append(zone(d)['arcs'][0]),
            'longueur nulle': lambda d: zone(d)['arcs'][0].update(longueur_m=0),
            'zone mal formée': lambda d: d['niveaux'][0].update(zones=['A']),
            'code du parking non textuel': lambda d: d.update(code=['A']),
            'code du parking trop long': lambda d: d.update(code='A' * 31),
            'code du parking interdit en MQTT': lambda d: d.update(code='A/B'),
            'code de place interdit en MQTT': lambda d: (
                zone(d)['places'][0].update(code='P#1'), zone(d)['arcs'][18].update(cible='P#1')),
            'nom du parking non textuel': lambda d: d.update(nom={'a': 1}),
            'caractère illisible': lambda d: d.update(nom='\ud800'),
            'libellé nul': lambda d: d['niveaux'][0].update(libelle=None),
            'numéro de niveau démesuré': lambda d: d['niveaux'][0].update(numero=10 ** 30),
            'coordonnée démesurée': lambda d: zone(d)['places'][0].update(x=10 ** 400),
            'carte nulle': lambda d: zone(d)['places'][0].update(carte=None),
            'aucune place': lambda d: [
                z.update(places=[], arcs=[]) for n in d['niveaux'] for z in n['zones']],
            'place sans accès': lambda d: zone(d).update(
                arcs=[a for a in zone(d)['arcs'] if a['cible'] != '001']),
            'place inaccessible depuis l\'entrée': lambda d: zone(d).update(
                arcs=[a for a in zone(d)['arcs'] if a['source'] != 'E1']),
        }
        for nom, casser in cas.items():
            with self.subTest(nom):
                data = json.loads(json.dumps(self.data))
                casser(data)
                with self.assertRaises(ValidationError):
                    importer_plan(data)
                self.assertEqual(Parking.objects.count(), 0)

    def test_page_reservee_aux_personnes_autorisees(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.envoyer(EXEMPLE.read_bytes())
        self.assertEqual(Parking.objects.count(), 0)
        self.client.force_login(User.objects.create_user('conducteur'))
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_envoi_du_fichier(self):
        self.connecter()
        self.assertContains(self.envoyer(EXEMPLE.read_bytes()), 'importé et activé')
        self.assertContains(self.envoyer(EXEMPLE.read_bytes()), 'existe déjà')
        self.assertContains(self.envoyer(b'{pas du json'), 'JSON est invalide')
        self.assertContains(self.envoyer(b'1' * 5000), 'JSON est invalide')
        self.assertContains(self.envoyer(b'x', 'plan.txt'), 'Format accepté')
