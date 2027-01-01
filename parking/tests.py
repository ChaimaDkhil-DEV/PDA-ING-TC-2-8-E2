from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import Arc, Niveau, Noeud, Parking, Place


class PlanTests(TestCase):
    def setUp(self):
        self.parking = Parking.objects.create(code='P', nom='Parking test', actif=True)
        self.niveau = self.creer_niveau(0)
        self.libre = self.creer_place('P01', Place.Etat.LIBRE, x=10.5)
        self.occupee = self.creer_place('P02', Place.Etat.OCCUPEE)
        self.inconnue = self.creer_place('P03', Place.Etat.INCONNU)
        self.hors_service = self.creer_place('P04', Place.Etat.LIBRE, hors_service=True)
        self.url_etats = reverse('parking:etat_places', args=[self.niveau.pk])

    def creer_niveau(self, numero):
        return Niveau.objects.create(
            parking=self.parking, numero=numero, libelle=f'Niveau {numero}'
        )

    def creer_noeud(self, code, type_, x=0, y=0, niveau=None):
        return Noeud.objects.create(
            niveau=niveau or self.niveau, code=code, type=type_, x=x, y=y
        )

    def creer_place(self, code, etat, x=0, niveau=None, **champs):
        noeud = self.creer_noeud(code, Noeud.Type.PLACE, x=x, niveau=niveau)
        return Place.objects.create(noeud=noeud, etat=etat, **champs)

    def etats(self):
        reponse = self.client.get(self.url_etats)
        self.assertEqual(reponse.status_code, 200)
        return {p['code']: p['etat'] for p in reponse.json()['places']}

    def test_api_donne_l_etat_de_chaque_place(self):
        self.assertEqual(self.etats(), {
            'P01': 'LIBRE', 'P02': 'OCCUPEE', 'P03': 'INCONNU', 'P04': 'HORS_SERVICE',
        })

    def test_changement_d_etat_visible_a_la_demande_suivante(self):
        self.assertEqual(self.etats()['P01'], 'LIBRE')
        self.libre.changer_etat(Place.Etat.OCCUPEE)
        self.assertEqual(self.etats()['P01'], 'OCCUPEE')

    def test_hors_service_l_emporte_sur_le_capteur(self):
        self.hors_service.changer_etat(Place.Etat.OCCUPEE)
        self.assertEqual(self.etats()['P04'], 'HORS_SERVICE')

    def test_changer_etat_refuse_une_valeur_inconnue(self):
        with self.assertRaises(ValueError):
            self.libre.changer_etat('CASSEE')
        self.libre.refresh_from_db()
        self.assertEqual(self.libre.etat, Place.Etat.LIBRE)

    def test_reponse_jamais_mise_en_cache(self):
        self.assertIn('no-store', self.client.get(self.url_etats)['Cache-Control'])

    def test_un_conducteur_ne_peut_pas_modifier_les_etats(self):
        self.assertEqual(self.client.post(self.url_etats, {}).status_code, 405)

    def test_nombre_de_requetes_sql_independant_du_nombre_de_places(self):
        for i in range(50):
            self.creer_place(f'X{i}', Place.Etat.LIBRE)
        with self.assertNumQueries(2):
            self.client.get(self.url_etats)

    def test_page_sans_compte_avec_places_et_legende(self):
        reponse = self.client.get(reverse('parking:plan'))
        for nom in ['P01 : Libre', 'P02 : Occupée', 'P03 : État inconnu', 'P04 : Hors service']:
            self.assertContains(reponse, f'aria-label="Place {nom}"')
        self.assertContains(reponse, 'class="pastille"', count=4)

    def test_coordonnees_svg_avec_un_point_decimal(self):
        # En français, Django écrirait « 10,5 », ce qui casse le dessin SVG.
        self.assertContains(self.client.get(reverse('parking:plan')), 'translate(10.5 0.0)')

    def test_choix_du_niveau(self):
        self.creer_place('P99', Place.Etat.LIBRE, niveau=self.creer_niveau(1))
        reponse = self.client.get(reverse('parking:plan'), {'niveau': 1})
        self.assertContains(reponse, 'Place P99')
        self.assertNotContains(reponse, 'Place P01')
        # Valeur absurde : premier niveau, pas d'erreur.
        reponse = self.client.get(reverse('parking:plan'), {'niveau': 'abc'})
        self.assertContains(reponse, 'Place P01')

    def test_fleche_seulement_pour_les_allees_a_sens_unique(self):
        a, b, c = (self.creer_noeud(f'A{i}', Noeud.Type.ALLEE, x=i) for i in range(3))
        for source, cible in [(a, b), (b, a), (b, c)]:
            Arc.objects.create(source=source, cible=cible, longueur_m=5)
        allees = self.client.get(reverse('parking:plan')).context['allees']
        self.assertEqual(sorted(t['sens_unique'] for t in allees), [False, True])

    def test_ancien_plan(self):
        self.parking.actif = False
        self.parking.save()
        self.assertEqual(self.client.get(self.url_etats).status_code, 404)
        self.assertContains(self.client.get(reverse('parking:plan')), 'Aucun plan de parking')

    def test_plan_de_demonstration(self):
        call_command('charger_plan_demo', verbosity=0)
        call_command('charger_plan_demo', verbosity=0)  # relançable
        self.assertEqual(Parking.objects.get(actif=True).code, 'DEMO')
        self.assertEqual(Place.objects.filter(noeud__niveau__parking__code='DEMO').count(), 48)
        call_command('changer_etat', '001', 'OCCUPEE', verbosity=0)
        self.assertEqual(Place.objects.get(noeud__code='001').etat, 'OCCUPEE')
