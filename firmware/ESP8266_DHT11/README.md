# Sketch ESP8266_DHT11

Sketch Arduino pour ESP8266 NodeMCU avec capteur DHT11.

## Fichiers

- `ESP8266_DHT11.ino` : acquisition DHT11 et envoi HTTP POST JSON toutes les 20 minutes.
- `secrets.example.h` : modèle à copier vers `secrets.h`.
- `secrets.h` : configuration locale Wi-Fi et URL serveur (ignorée par Git).

## Utilisation

1. Copier `secrets.example.h` en `secrets.h` et renseigner le Wi-Fi et `SERVER_URL`.
2. Ouvrir `ESP8266_DHT11.ino` dans Arduino IDE.
3. Sélectionner la carte NodeMCU 1.0 (ESP-12E Module) et le port série.
4. Installer la bibliothèque DHT sensor library d'Adafruit.
5. Compiler et téléverser.
6. Ouvrir le moniteur série à 115200 bauds pour suivre les mesures et les réponses HTTP.

## Configuration

- Broche de données : `D2`.
- Type de capteur : `DHT11`.
- Période d'envoi : 20 minutes.
- Endpoint : `POST /api/post` (pas de slash final), JSON
  `{"temperature": ..., "humidity": ...}`.

En production : `#define SERVER_URL "https://charafazizi.pythonanywhere.com/api/post"`.

Voir aussi [`../README.md`](../README.md).
