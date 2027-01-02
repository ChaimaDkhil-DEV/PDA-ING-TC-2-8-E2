"""Tests de la US4 : connexion par identifiant et mot de passe, et droits d'accès."""
from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from .acces import GROUPE_GESTIONNAIRE

MOT_DE_PASSE = 'Parking-2027!'


class AuthentificationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User.objects.create_superuser('admin', password=MOT_DE_PASSE)
        gestionnaire = User.objects.create_user('gestionnaire', password=MOT_DE_PASSE)
        # Le groupe est créé par les migrations.
        gestionnaire.groups.add(Group.objects.get(name=GROUPE_GESTIONNAIRE))
        User.objects.create_user('sans_role', password=MOT_DE_PASSE)
        User.objects.create_user('inactif', password=MOT_DE_PASSE, is_active=False)

    def connecter(self, identifiant, mot_de_passe=MOT_DE_PASSE, **champs):
        return self.client.post(
            reverse('parking:connexion'),
            {'username': identifiant, 'password': mot_de_passe, **champs},
        )

    def est_connecte(self):
        return '_auth_user_id' in self.client.session

    def codes(self):
        """Code HTTP de chaque page de gestion pour l'utilisateur courant."""
        return {
            'importer': self.client.get(reverse('parking:importer_plan')).status_code,
            'importer (envoi)': self.client.post(reverse('parking:importer_plan')).status_code,
            'console': self.client.get(reverse('parking:console')).status_code,
            'console_etat': self.client.get(reverse('parking:console_etat')).status_code,
            'commande': self.client.post(reverse('parking:console_commande')).status_code,
        }

    def test_chaque_role_arrive_sur_sa_page(self):
        for identifiant, page in [
            ('gestionnaire', 'importer_plan'), ('admin', 'console'), ('sans_role', 'plan'),
        ]:
            with self.subTest(identifiant):
                self.assertRedirects(
                    self.connecter(identifiant), reverse(f'parking:{page}'),
                )
                self.client.logout()

    def test_connexion_refusee(self):
        for identifiant, mot_de_passe in [
            ('gestionnaire', 'faux'), ('inconnu', MOT_DE_PASSE),
            ('inactif', MOT_DE_PASSE), ('', ''),
        ]:
            with self.subTest(identifiant):
                reponse = self.connecter(identifiant, mot_de_passe)
                self.assertEqual(reponse.status_code, 200)
                self.assertTrue(reponse.context['form'].errors)
                self.assertFalse(self.est_connecte())

    def test_visiteur_renvoye_vers_la_connexion_puis_vers_la_page_demandee(self):
        self.assertEqual(set(self.codes().values()), {302})
        page = reverse('parking:importer_plan')
        connexion = f"{reverse('parking:connexion')}?next={page}"
        self.assertRedirects(self.client.get(page), connexion)
        self.assertContains(self.client.get(connexion), f'name="next" value="{page}"')
        self.assertRedirects(self.connecter('gestionnaire', next=page), page)

    def test_pas_de_redirection_vers_un_autre_site(self):
        reponse = self.connecter('gestionnaire', next='https://exemple.com/')
        self.assertRedirects(reponse, reverse('parking:importer_plan'))

    def test_droits_du_gestionnaire(self):
        self.connecter('gestionnaire')
        self.assertEqual(self.codes(), {
            'importer': 200, 'importer (envoi)': 302,
            'console': 403, 'console_etat': 403, 'commande': 403,
        })
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 302)

    def test_droits_de_l_administrateur(self):
        self.connecter('admin')
        # Aucun parking en base : la console répond, son API renvoie 404.
        self.assertEqual(self.codes(), {
            'importer': 200, 'importer (envoi)': 302,
            'console': 200, 'console_etat': 404, 'commande': 404,
        })

    def test_compte_sans_role(self):
        self.connecter('sans_role')
        self.assertEqual(set(self.codes().values()), {403})

    def test_page_de_refus_permet_de_se_deconnecter(self):
        self.connecter('gestionnaire')
        reponse = self.client.get(reverse('parking:console'))
        self.assertContains(reponse, reverse('parking:deconnexion'), status_code=403)

    def test_deconnexion(self):
        for identifiant in ('gestionnaire', 'admin'):
            with self.subTest(identifiant):
                self.connecter(identifiant)
                self.assertTrue(self.est_connecte())
                self.assertRedirects(
                    self.client.post(reverse('parking:deconnexion')), reverse('parking:plan')
                )
                self.assertFalse(self.est_connecte())
                self.assertEqual(set(self.codes().values()), {302})

    def test_liens_du_plan_selon_le_role(self):
        importer, console = reverse('parking:importer_plan'), reverse('parking:console')
        for identifiant, attendus in [
            (None, (False, False)), ('sans_role', (False, False)),
            ('gestionnaire', (True, False)), ('admin', (True, True)),
        ]:
            with self.subTest(identifiant):
                if identifiant:
                    self.connecter(identifiant)
                page = self.client.get(reverse('parking:plan')).content.decode()
                self.assertEqual(
                    (f'href="{importer}"' in page, f'href="{console}"' in page), attendus
                )
                self.client.logout()
