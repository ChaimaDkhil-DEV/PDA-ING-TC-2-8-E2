/*
  Parking intelligent - carte ESP32 simulée dans Wokwi (complément de la US2)

  Trois capteurs à ultrasons surveillent trois places et publient leur état par MQTT :
    topic   : parking/<PARKING>/places/<place>/etat
    message : {"carte": "ESP32-01", "etat": "OCCUPEE"}

  Circuit inspiré de « Smart Parking System » de Priyadharshini H (GitHub : itzpriya, 2023).
*/
#include <ESP32Servo.h>
#include <LiquidCrystal_I2C.h>
#include <PubSubClient.h>
#include <WiFi.h>

// ---------- Réglages ----------
const char *WIFI_NOM = "Wokwi-GUEST";  // réseau simulé par Wokwi, sans mot de passe
const char *WIFI_MDP = "";
const char *MQTT_HOTE = "broker.hivemq.com";  // broker public : démonstration seulement
const int MQTT_PORT = 1883;
const char *PARKING = "EXEMPLE";  // code du parking actif (DEMO pour charger_plan_demo)
const char *CARTE = "ESP32-01";  // doit être égal au champ « carte » des places

const float SEUIL_CM = 100;                 // plus près : une voiture est garée
const int LECTURES_IDENTIQUES = 3;          // évite de réagir à une seule mesure fausse
const unsigned long PERIODE_MESURE = 200;   // ms
const unsigned long PERIODE_SIGNAL = 20000; // répète l'état, même sans changement
const unsigned long PERIODE_CONNEXION = 5000;
const unsigned long DUREE_BARRIERE = 3000;

const int BROCHE_SERVO = 16;
const int BROCHE_ENTREE = 17;  // bouton : une voiture se présente à l'entrée

// ---------- Places ----------
enum Etat { INCONNU, LIBRE, OCCUPEE };

struct Capteur {
  const char *place;
  int trig, echo, ledVerte, ledRouge;
  Etat etat;      // état confirmé
  Etat candidat;  // dernier état mesuré
  int lectures;   // nombre de mesures identiques de suite
  bool aPublier;
};

Capteur capteurs[] = {
  {"001", 5, 18, 13, 14, INCONNU, INCONNU, 0, false},
  {"002", 19, 23, 27, 32, INCONNU, INCONNU, 0, false},
  {"003", 25, 26, 33, 4, INCONNU, INCONNU, 0, false},
};
const int NB_PLACES = sizeof(capteurs) / sizeof(capteurs[0]);

WiFiClient reseau;
PubSubClient mqtt(reseau);
LiquidCrystal_I2C lcd(0x27, 16, 2);
Servo barriere;

unsigned long derniereMesure = 0;
unsigned long dernierSignal = 0;
unsigned long derniereConnexion = 0;
unsigned long ouvertureBarriere = 0;
bool barriereOuverte = false;

// ---------- Capteurs ----------
Etat mesurer(const Capteur &c) {
  digitalWrite(c.trig, LOW);
  delayMicroseconds(2);
  digitalWrite(c.trig, HIGH);
  delayMicroseconds(10);
  digitalWrite(c.trig, LOW);
  unsigned long duree = pulseIn(c.echo, HIGH, 30000);
  if (duree == 0) return INCONNU;  // pas d'écho : on garde l'état précédent
  return duree * 0.01723 < SEUIL_CM ? OCCUPEE : LIBRE;
}

void lireCapteur(Capteur &c) {
  Etat mesure = mesurer(c);
  if (mesure == INCONNU) return;
  c.lectures = mesure == c.candidat ? c.lectures + 1 : 1;
  c.candidat = mesure;
  if (c.lectures < LECTURES_IDENTIQUES || mesure == c.etat) return;

  c.etat = mesure;
  c.aPublier = true;
  digitalWrite(c.ledVerte, mesure == LIBRE);
  digitalWrite(c.ledRouge, mesure == OCCUPEE);
}

int placesLibres() {
  int total = 0;
  for (const Capteur &c : capteurs) total += c.etat == LIBRE;
  return total;
}

// ---------- MQTT ----------
void connecter() {
  if (WiFi.status() != WL_CONNECTED || mqtt.connected()) return;
  if (derniereConnexion != 0 && millis() - derniereConnexion < PERIODE_CONNEXION) return;
  derniereConnexion = millis();

  // Identifiant au hasard : deux cartes avec le même nom se déconnecteraient l'une l'autre.
  char identifiant[32];
  snprintf(identifiant, sizeof(identifiant), "parking-%08lx", (unsigned long)esp_random());
  Serial.printf("Connexion à %s... ", MQTT_HOTE);
  if (mqtt.connect(identifiant)) {
    Serial.println("OK");
    for (Capteur &c : capteurs) c.aPublier = true;
  } else {
    Serial.printf("échec (code %d)\n", mqtt.state());
  }
}

void publier(Capteur &c) {
  if (!c.aPublier || c.etat == INCONNU || !mqtt.connected()) return;
  char topic[80], message[80];
  snprintf(topic, sizeof(topic), "parking/%s/places/%s/etat", PARKING, c.place);
  snprintf(message, sizeof(message), "{\"carte\": \"%s\", \"etat\": \"%s\"}", CARTE,
           c.etat == LIBRE ? "LIBRE" : "OCCUPEE");
  if (mqtt.publish(topic, message)) {
    c.aPublier = false;
    Serial.printf("%s  %s\n", topic, message);
  }
}

// ---------- Barrière et écran ----------
void gererBarriere() {
  if (!barriereOuverte && digitalRead(BROCHE_ENTREE) == LOW && placesLibres() > 0) {
    barriere.write(90);
    barriereOuverte = true;
    ouvertureBarriere = millis();
  } else if (barriereOuverte && millis() - ouvertureBarriere >= DUREE_BARRIERE) {
    barriere.write(0);
    barriereOuverte = false;
  }
}

void afficher() {
  char ligne[17];
  int libres = placesLibres();
  if (libres == 0) snprintf(ligne, sizeof(ligne), "%-16s", "Parking complet");
  else snprintf(ligne, sizeof(ligne), "Libres : %d/%d    ", libres, NB_PLACES);
  lcd.setCursor(0, 0);
  lcd.print(ligne);
  snprintf(ligne, sizeof(ligne), "%-16s", mqtt.connected() ? "MQTT connecte" : "MQTT hors ligne");
  lcd.setCursor(0, 1);
  lcd.print(ligne);
}

// ---------- Programme ----------
void setup() {
  Serial.begin(115200);
  for (const Capteur &c : capteurs) {
    pinMode(c.trig, OUTPUT);
    pinMode(c.echo, INPUT);
    pinMode(c.ledVerte, OUTPUT);
    pinMode(c.ledRouge, OUTPUT);
  }
  pinMode(BROCHE_ENTREE, INPUT_PULLUP);
  barriere.attach(BROCHE_SERVO, 500, 2400);
  barriere.write(0);
  lcd.init();
  lcd.backlight();
  lcd.print("Connexion...");

  WiFi.begin(WIFI_NOM, WIFI_MDP, 6);  // canal 6 : connexion plus rapide dans Wokwi
  mqtt.setServer(MQTT_HOTE, MQTT_PORT);
  mqtt.setKeepAlive(60);  // la simulation peut être plus lente que le temps réel
}

void loop() {
  connecter();
  mqtt.loop();
  gererBarriere();

  if (millis() - derniereMesure >= PERIODE_MESURE) {
    derniereMesure = millis();
    for (Capteur &c : capteurs) lireCapteur(c);
    afficher();
  }
  if (millis() - dernierSignal >= PERIODE_SIGNAL) {
    dernierSignal = millis();
    for (Capteur &c : capteurs) c.aPublier = true;
  }
  for (Capteur &c : capteurs) publier(c);
  delay(10);
}
