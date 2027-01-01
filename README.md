# Parking intelligent

Application Django du projet PDA (ING TC-2-8, équipe E2).
Contenu actuel : **US3**, plan en temps réel avec l'état de chaque place (écran E1).

## Installation (Windows, PowerShell)

    python -m venv .venv
    .\.venv\Scripts\python -m pip install -r requirements.txt
    .\.venv\Scripts\python manage.py migrate
    .\.venv\Scripts\python manage.py charger_plan_demo

## Démonstration

Terminal 1, puis ouvrir http://127.0.0.1:8000/ :

    .\.venv\Scripts\python manage.py runserver

Terminal 2, pendant que la page est ouverte :

    .\.venv\Scripts\python manage.py changer_etat 001 OCCUPEE
    .\.venv\Scripts\python manage.py changer_etat --auto

## Tests

    .\.venv\Scripts\python manage.py test

## Raccordement aux autres stories

- **US1 (import)** : remplir les tables `parking`, `niveau`, `zone`, `noeud`, `arc`, `place`
  et activer le parking. Une place mesure 52 x 80 dans l'unité de `x`, `y` : espacer
  les places voisines d'au moins 60. Remplace `charger_plan_demo`.
- **US2 (capteurs)** : appeler `place.changer_etat('OCCUPEE')`. Le plan suit tout seul.
  Remplace la commande `changer_etat`.
- **API** : `GET /api/niveaux/<id>/places/` renvoie
  `{"niveau": 0, "places": [{"id": 1, "code": "001", "etat": "LIBRE"}]}`.
  États : `LIBRE`, `OCCUPEE`, `INCONNU`, `HORS_SERVICE`.
- **Délai** : `PLAN_INTERVALLE_MS` dans `config/settings.py` (1 s). Le dossier de conception
  indique 2 s, mais le critère d'acceptation exige un changement visible en moins de 2 s.
