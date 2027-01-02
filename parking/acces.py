"""Rôles et droits d'accès (US4).

- Administrateur : compte « superutilisateur » de Django. Il accède à tout.
- Gestionnaire : compte membre du groupe « Gestionnaire ». Il importe le plan.
- Conducteur : consulte le plan sans compte.
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

GROUPE_GESTIONNAIRE = 'Gestionnaire'  # créé par la migration 0003


def est_administrateur(utilisateur):
    return utilisateur.is_superuser


def est_gestionnaire(utilisateur):
    """Vrai aussi pour l'administrateur, qui a tous les droits."""
    return (
        est_administrateur(utilisateur)
        or utilisateur.groups.filter(name=GROUPE_GESTIONNAIRE).exists()
    )


def _role_requis(controle, message):
    """Décorateur : connexion obligatoire (302), puis rôle obligatoire (403)."""

    def decorateur(vue):
        @wraps(vue)
        @login_required
        def protegee(request, *args, **kwargs):
            if not controle(request.user):
                raise PermissionDenied(message)
            return vue(request, *args, **kwargs)

        return protegee

    return decorateur


administrateur_requis = _role_requis(
    est_administrateur, "Cette page est réservée à l'administrateur."
)
gestionnaire_requis = _role_requis(
    est_gestionnaire, 'Cette page est réservée au gestionnaire du parking.'
)


def droits(request):
    """Processeur de contexte : liens à afficher selon le rôle."""
    return {
        'peut_importer': est_gestionnaire(request.user),
        'peut_simuler': est_administrateur(request.user),
    }
