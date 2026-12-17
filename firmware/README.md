# Firmware ESP8266 + DHT11

Le firmware Arduino lit la température et l'humidité du capteur DHT11 et envoie une mesure
au backend Django toutes les **20 minutes** via HTTP POST JSON.

## Contenu

```text
firmware/
└── ESP8266_DHT11/
    ├── ESP8266_DHT11.ino     # Sketch principal
    ├── secrets.example.h     # Modèle de configuration privée
    ├── secrets.h             # Configuration locale (ignorée par Git)
    └── README.md
```

> Le dossier et le sketch portent le même nom (`ESP8266_DHT11`) pour être reconnus par
> Arduino IDE. Le fichier `secrets.h` ne doit jamais être commité.

## Matériel et câblage

- Carte ESP8266 NodeMCU (module Wi-Fi intégré) ;
- Capteur DHT11 ;
- Fil de données DHT11 sur **D2** (`GPIO4`) ;
- Alimentation 3,3 V et masse communes ;
- Résistance de pull-up (souvent intégrée au module DHT11).

## Dépendances Arduino IDE

Installer dans le gestionnaire de bibliothèques :

- **DHT sensor library** (Adafruit) + **Adafruit Unified Sensor** ;
- le support de carte **ESP8266** (Boards Manager).

## Configuration (`secrets.h`)

Copier `secrets.example.h` vers `secrets.h` puis renseigner :

```cpp
#define WIFI_SSID "NOM_DU_WIFI"
#define WIFI_PASSWORD "MOT_DE_PASSE_WIFI"

// Réseau local :
// #define SERVER_URL "http://ADRESSE_IP_PC:8000/api/post"
// Production PythonAnywhere :
#define SERVER_URL "https://charafazizi.pythonanywhere.com/api/post"
```

Sans slash final, conformément à la route Django `/api/post`.

## Fonctionnement

1. Connexion au Wi-Fi au démarrage.
2. Toutes les 20 minutes : lecture de la température et de l'humidité.
3. Si l'une des deux valeurs est `NaN`, la lecture est ignorée et réessayée après 5 s.
4. Envoi d'un JSON au serveur :

```json
{"temperature": 5.0, "humidity": 60.0}
```

5. Affichage du code HTTP et de la réponse serveur sur le moniteur série (115200 bauds).
6. Attente de 20 minutes (`delay(20UL * 60UL * 1000UL)`).

Le backend valide les valeurs : température entre -40 et 80 °C, humidité entre 0 et 100 %.
Une mesure hors des seuils configurés déclenche un incident et les alertes Email/Telegram.
