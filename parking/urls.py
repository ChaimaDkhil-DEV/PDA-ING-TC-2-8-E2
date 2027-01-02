from django.urls import path

from . import views, views_auth, views_import, views_simulateur

app_name = 'parking'

urlpatterns = [
    path('', views.plan, name='plan'),
    path('api/niveaux/<int:niveau_id>/places/', views.etat_places, name='etat_places'),
    path('connexion/', views_auth.ConnexionView.as_view(), name='connexion'),
    path('deconnexion/', views_auth.DeconnexionView.as_view(), name='deconnexion'),
    path('importer/', views_import.importer_plan_view, name='importer_plan'),
    path('simulateur/', views_simulateur.console, name='console'),
    path('simulateur/etat/', views_simulateur.etat, name='console_etat'),
    path('simulateur/commande/', views_simulateur.commande, name='console_commande'),
]
