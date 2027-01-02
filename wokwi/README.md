# Carte ESP32 dans Wokwi (complément de la US2)

Trois capteurs à ultrasons pilotent les places 001, 002 et 003 du plan, par MQTT :

    Wokwi (ESP32) -> broker.hivemq.com -> recevoir_mqtt -> base de données -> plan (US3)

Le simulateur Python de la US2 reste indépendant et peut piloter les autres places.

## Préparer Wokwi

1. Créer un projet **ESP32** sur https://wokwi.com/projects/new/esp32
2. Remplacer le contenu de `sketch.ino` et de `diagram.json` par les fichiers de ce dossier.
3. Ajouter un fichier `libraries.txt` avec le contenu de ce dossier.

## Lancer la démonstration (PowerShell, à la racine du projet)

Associer les trois places à la carte (à refaire après `charger_plan_demo` ou un import) :

    .\.venv\Scripts\python manage.py shell -c "from parking.models import Place; print(Place.objects.filter(noeud__niveau__parking__actif=True, noeud__code__in=['001','002','003']).update(carte='ESP32-01'))"

La commande doit afficher `3`. Ensuite, terminal 1 :

    .\.venv\Scripts\python manage.py runserver

Terminal 2 :

    $env:MQTT_HOTE = 'broker.hivemq.com'
    .\.venv\Scripts\python manage.py recevoir_mqtt

Lancer la simulation Wokwi, ouvrir http://127.0.0.1:8000/, cliquer sur un capteur et régler
sa distance : moins de 100 cm = occupée, 100 cm ou plus = libre.

## À savoir

- `PARKING` dans `sketch.ino` doit être le code du parking actif : `DEMO` ou `EXEMPLE`.
- Pour utiliser aussi le simulateur Python, définir `MQTT_HOTE` dans tous les terminaux
  (`runserver` et `simuler_capteurs` compris), et lancer `simuler_capteurs` après l'association.
- Le broker est public : n'importe qui peut lire ou envoyer des messages. Démonstration seulement.
- Sur un vrai ESP32, la sortie ECHO du HC-SR04 (5 V) doit passer par un pont diviseur (3,3 V).

Circuit inspiré de « Smart Parking System » de Priyadharshini H (GitHub : itzpriya, 2023).
