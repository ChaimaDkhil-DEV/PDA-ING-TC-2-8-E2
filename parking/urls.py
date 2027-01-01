from django.urls import path

from . import views

app_name = 'parking'

urlpatterns = [
    path('', views.plan, name='plan'),
    path('api/niveaux/<int:niveau_id>/places/', views.etat_places, name='etat_places'),
]
