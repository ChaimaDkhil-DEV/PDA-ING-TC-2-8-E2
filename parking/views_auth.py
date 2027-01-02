"""Connexion et déconnexion (US4), avec les comptes et sessions de Django."""
from django.contrib.auth import views as auth_views
from django.urls import reverse

from .acces import est_administrateur, est_gestionnaire


class ConnexionView(auth_views.LoginView):
    template_name = 'parking/connexion.html'

    def get_default_redirect_url(self):
        """Sans page demandée, chacun arrive sur l'écran de son rôle."""
        if est_administrateur(self.request.user):
            return reverse('parking:console')
        if est_gestionnaire(self.request.user):
            return reverse('parking:importer_plan')
        return reverse('parking:plan')


class DeconnexionView(auth_views.LogoutView):
    next_page = 'parking:plan'
