// secrets.example.h — TEMPLATE konfigurasi firmware ESP32-CAM.
// Salin file ini menjadi "secrets.h" di folder yang sama, lalu isi nilai asli.
// File "secrets.h" berisi kredensial dan WAJIB tidak di-commit ke repository
// (pastikan sudah terdaftar di .gitignore). Jangan tulis kredensial asli di sini.

#pragma once

// Wi-Fi lokasi gerbang parkir
#define WIFI_SSID "GANTI_DENGAN_SSID_WIFI"
#define WIFI_PASSWORD "GANTI_DENGAN_PASSWORD_WIFI"

// Broker MQTT (backend Flask berlangganan topik QR dan menerbitkan respon)
#define MQTT_BROKER "GANTI_DENGAN_HOST_BROKER_MQTT"
#define MQTT_PORT 8883
#define MQTT_USE_TLS 1

// Kredensial broker (kosongkan string bila broker mengizinkan anonim lokal)
#define MQTT_USERNAME "GANTI_DENGAN_USERNAME_MQTT"
#define MQTT_PASSWORD "GANTI_DENGAN_PASSWORD_MQTT"

// Topik yang dipakai backend (app/config.py: MQTT_TOPIC_QR / MQTT_TOPIC_RESPON)
#define MQTT_TOPIC_QR "ulbiparkir/gate/qr"
#define MQTT_TOPIC_RESPON "ulbiparkir/gate/respon"
