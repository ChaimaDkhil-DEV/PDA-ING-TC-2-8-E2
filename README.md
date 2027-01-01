# Parking intelligent

Application Django du projet PDA (ING TC-2-8, équipe E2).
Contenu actuel :

- **US1**, import du plan (niveaux, places, allées, entrées, sens de circulation) sous forme de graphe ;
- **US3**, plan en temps réel avec l'état de chaque place (écran E1) ;
- **US2**, simulateur de capteurs : arrivées et départs (écran E5).

## Installation (Windows, PowerShell)

    python -m venv .venv
    .\.venv\Scripts\python -m pip install -r requirements.txt
    .\.venv\Scripts\python manage.py migrate
    .\.venv\Scripts\python manage.py charger_plan_demo
    .\.venv\Scripts\python manage.py createsuperuser

Pour la US2, installer aussi le broker MQTT Mosquitto : https://mosquitto.org/download/

## Démonstration de la US1

1. Ouvrir http://127.0.0.1:8000/importer/ avec le compte créé par `createsuperuser`.
2. Importer `exemples/plan_exemple.json` : il est vérifié, puis remplace le plan actif.
3. Ouvrir http://127.0.0.1:8000/ : le nouveau plan est affiché, places en « État inconnu »
   jusqu'au premier signal des capteurs.

Le graphe est orienté : un arc `source` -> `cible` donne le sens de circulation. Une allée à
double sens s'écrit avec deux arcs opposés. Un arc relie deux nœuds du même niveau.

## Démonstration de la US3

Terminal 1, puis ouvrir http://127.0.0.1:8000/ :

    .\.venv\Scripts\python manage.py runserver

Terminal 2, pendant que la page est ouverte :

    .\.venv\Scripts\python manage.py changer_etat 001 OCCUPEE
    .\.venv\Scripts\python manage.py changer_etat --auto

## Démonstration de la US2

Trois terminaux, à laisser ouverts :

    .\.venv\Scripts\python manage.py runserver
    .\.venv\Scripts\python manage.py recevoir_mqtt
    .\.venv\Scripts\python manage.py simuler_capteurs

1. Ouvrir http://127.0.0.1:8000/simulateur/ avec le compte créé par `createsuperuser`.
2. Attendre le statut « À l'arrêt », puis cliquer sur **Démarrer**.
3. Ouvrir http://127.0.0.1:8000/ dans un autre onglet : le plan suit le simulateur.

Ne pas utiliser `changer_etat --auto` en même temps : les deux modifient les mêmes places.
Après un nouveau plan, relancer `simuler_capteurs`, qui lit la liste des places au démarrage.

| Critère de la US2 | Tests |
|---|---|
| 1. Démarrer, arrêter, réinitialiser | `Critere1PilotageTest` |
| 2. Créer des arrivées et des départs | `Critere2ArriveesDepartsTest` |
| 3. L'état des places change | `Critere3EtatDesPlacesTest` |

| Topic MQTT | Message |
|---|---|
| `parking/DEMO/places/001/etat` | `{"carte": "SIM-01", "etat": "OCCUPEE"}` |
| `parking/DEMO/simulateur/commande` | `{"action": "DEMARRER", "debit_arrivees": 30, "debit_departs": 15}` |
| `parking/DEMO/simulateur/statut` | `{"en_marche": true, "nb_arrivees": 12, ...}` |

## Tests

    .\.venv\Scripts\python manage.py test

## Raccordement aux autres stories

- **US1 (import)** : faite. Une place mesure 52 x 80 dans l'unité de `x`, `y` : les centres
  de deux places sont espacés d'au moins 60 en `x` ou 80 en `y`.
- **US2 (capteurs)** : faite. Une vraie carte publie sur `parking/<code>/places/<place>/etat`,
  et le champ `carte` de la place doit contenir son nom. Le code d'une place doit être
  unique dans tout le parking, pas seulement dans son niveau.
- **Statistiques (US6, US9)** : lire la table `stationnement` (`debut`, `fin`).
- **API** : `GET /api/niveaux/<id>/places/` renvoie
  `{"niveau": 0, "places": [{"id": 1, "code": "001", "etat": "LIBRE"}]}`.
  États : `LIBRE`, `OCCUPEE`, `INCONNU`, `HORS_SERVICE`.
- **Délai** : `PLAN_INTERVALLE_MS` dans `config/settings.py` (1 s). Le dossier de conception
  indique 2 s, mais le critère d'acceptation exige un changement visible en moins de 2 s.
