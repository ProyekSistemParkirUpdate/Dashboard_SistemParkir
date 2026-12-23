// =====================================================
// ULBIParkir — Firmware Gerbang Parkir ESP32-CAM (AI-Thinker)
// =====================================================
// Alur:
//   ESP32-CAM membaca QR KTM -> publish
//     "QR:{nomor|npm|nama|<scan_id>}" ke topik QR
//   -> backend membalas VALID / INVALID / PARKIR_PENUH / SCAN_TOO_FAST /
//      DUPLICATE_QR / SERVER_ERROR di topik respon
//   -> LED / buzzer / relay memberi isyarat fisik.
//
// Isi QR Code fisik TIDAK diubah (tetap 3 field "nomor|npm|nama").
// <scan_id> adalah metadata transport unik per kejadian pemindaian yang
// ditambahkan firmware pada payload MQTT agar retransmisi QoS1 / retry tidak
// memicu transaksi parkir ganda, sementara scan baru (MASUK lalu KELUAR)
// dengan QR yang sama tetap diproses sebagai event berbeda.
//
// Keamanan task (FreeRTOS):
//   - Callback kamera (task kamera) HANYA menulis ke FreeRTOS Queue.
//   - PubSubClient TIDAK thread-safe: seluruh mqtt.loop()/publish()/subscribe()
//     hanya dipanggil dari task loop utama (Arduino loop()).
//   - Callback MQTT hanya menyimpan string balasan; tidak memanggil MQTT.
//
// Library yang dibutuhkan (Arduino Library Manager):
//   - ESP32QRCodeReader (beserta dependensi quirc di dalamnya)
//   - PubSubClient
// Board target: AI-Thinker ESP32-CAM.
//
// Kredensial dibaca dari "secrets.h" (salinan lokal dari
// "secrets.example.h"). File secrets.h TIDAK boleh di-commit.

#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <PubSubClient.h>
#include <ESP32QRCodeReader.h>

#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

// -----------------------------------------------------
// Pin hardware papan AI-Thinker ESP32-CAM
// -----------------------------------------------------
// LED flash bawaan modul (GPIO 4) menyala terang untuk indikator aksi.
#define FLASH_LED_PIN 4
// LED merah kecil di papan (GPIO 33) untuk indikator status.
#define RED_LED_PIN 33
// Buzzer aktif 3.3V/5V pada GPIO 13 (sesuaikan dengan pemasangan fisik).
#define BUZZER_PIN 13
// Relay penggerak palang/gerbang pada GPIO 14 (mod multipel relay banyak
// yang aktif LOW; ubah RELAY_ACTIVE_LOW menjadi 0 bila relay aktif HIGH).
#define RELAY_PIN 14
#define RELAY_ACTIVE_LOW 1

// -----------------------------------------------------
// Konstanta perilaku
// -----------------------------------------------------
#define SCAN_TIMEOUT_MS 15000UL   // tanpa QR dalam 15 dtk -> SCAN_TIMEOUT
#define RESPONSE_TIMEOUT_MS 10000UL
#define RELAY_OPEN_MS 2500UL
#define MQTT_KEEPALIVE_SEC 60
#define QR_QUEUE_LENGTH 4
#define QR_MAX_LEN 160
#define RESPONSE_MAX_LEN 64

WiFiClientSecure espClient;
PubSubClient mqtt(espClient);
ESP32QRCodeReader qrReader = ESP32QRCodeReader(&Serial);

// Handoff aman dari task kamera ke task loop utama (tanpa String bersama).
static portMUX_TYPE mqttStateMux = portMUX_INITIALIZER_UNLOCKED;
static QueueHandle_t qrQueue = nullptr;
static char responseBuf[RESPONSE_MAX_LEN] = {0};
static volatile bool responseReceived = false;

static unsigned long scanWindowStartMs = 0;
static unsigned long waitResponseStartMs = 0;
static bool waitingResponse = false;
static unsigned long scanSeq = 0;

static void setFlashLed(bool on) {
    digitalWrite(FLASH_LED_PIN, on ? HIGH : LOW);
}

static void setRedLed(bool on) {
    digitalWrite(RED_LED_PIN, on ? HIGH : LOW);
}

static void relaySet(bool openGate) {
#if RELAY_ACTIVE_LOW
    digitalWrite(RELAY_PIN, openGate ? LOW : HIGH);
#else
    digitalWrite(RELAY_PIN, openGate ? HIGH : LOW);
#endif
}

// Seluruh pemanggilan mqtt.* terjadi di task loop utama.
static void serviceMqttFor(unsigned long durationMs) {
    unsigned long start = millis();
    while (millis() - start < durationMs) {
        mqtt.loop();
        delay(10);
    }
}

static void beep(unsigned long durationMs) {
    digitalWrite(BUZZER_PIN, HIGH);
    serviceMqttFor(durationMs);
    digitalWrite(BUZZER_PIN, LOW);
}

static void drainQrQueue() {
    char tmp[QR_MAX_LEN];
    while (xQueueReceive(qrQueue, tmp, 0) == pdTRUE) {
        // buang bacaan lama/uskang
    }
}

// -----------------------------------------------------
// Indikator fisik per status balasan backend
// -----------------------------------------------------
static void indikatorValid() {
    setFlashLed(true);
    setRedLed(false);
    beep(120);
    serviceMqttFor(120);
    beep(120);
    relaySet(true);
    serviceMqttFor(RELAY_OPEN_MS);
    relaySet(false);
    setFlashLed(false);
}

static void indikatorInvalid() {
    setRedLed(true);
    beep(600);
    setRedLed(false);
    serviceMqttFor(200);
}

static void indikatorParkirPenuh() {
    // Dua kedipan merah panjang + buzzer dua kali.
    for (int i = 0; i < 2; i++) {
        setRedLed(true);
        beep(350);
        setRedLed(false);
        serviceMqttFor(250);
    }
}

static void indikatorScanTerlaluCepat() {
    // Satu kedip pendek: scan ditolak cooldown, arahkan pengguna menunggu.
    setFlashLed(true);
    beep(150);
    setFlashLed(false);
    serviceMqttFor(300);
}

static void indikatorDuplicate() {
    // Event yang sama sudah diproses backend (retransmisi QoS1/retry):
    // beri umpan balik singkat, JANGAN membuka gerbang kedua kali.
    setFlashLed(true);
    beep(80);
    setFlashLed(false);
    serviceMqttFor(200);
}

static void indikatorServerError() {
    // Error DB/sementara: tiga kedip merah pendek, user boleh scan ulang.
    for (int i = 0; i < 3; i++) {
        setRedLed(true);
        beep(120);
        setRedLed(false);
        serviceMqttFor(120);
    }
}

static void indikatorSiap() {
    setFlashLed(true);
    setRedLed(false);
    beep(100);
    setFlashLed(false);
}

// -----------------------------------------------------
// Wi-Fi & MQTT (hanya dari task loop utama)
// -----------------------------------------------------
static void connectWifi() {
    if (WiFi.status() == WL_CONNECTED) return;

    Serial.print("Menghubungkan Wi-Fi: ");
    Serial.println(WIFI_SSID);
    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

    while (WiFi.status() != WL_CONNECTED) {
        delay(500);
        Serial.print(".");
    }
    Serial.println();
    Serial.print("Wi-Fi terhubung, IP: ");
    Serial.println(WiFi.localIP());
}

// Dipanggil dari mqtt.loop() pada task loop utama.
// Tidak boleh memanggil mqtt.publish()/subscribe() di sini.
static void onMqttMessage(char *topic, byte *payload, unsigned int length) {
    String message;
    message.reserve(length);
    for (unsigned int i = 0; i < length; i++) {
        message += (char)payload[i];
    }
    message.trim();

    Serial.print("MQTT dari topik ");
    Serial.print(topic);
    Serial.print(": ");
    Serial.println(message);

    taskENTER_CRITICAL(&mqttStateMux);
    strncpy(responseBuf, message.c_str(), RESPONSE_MAX_LEN - 1);
    responseBuf[RESPONSE_MAX_LEN - 1] = '\0';
    responseReceived = true;
    taskEXIT_CRITICAL(&mqttStateMux);
}

static void connectMqtt() {
    while (!mqtt.connected()) {
        String clientId = "ulbiparkir-esp32cam-";
        clientId += String((uint32_t)(esp_random() & 0xFFFF), HEX);

        Serial.print("Menghubungkan broker MQTT ");
        Serial.print(MQTT_BROKER);
        Serial.print(":");
        Serial.print(MQTT_PORT);
        Serial.print(" client_id=");
        Serial.println(clientId);

        bool connected = false;
#if MQTT_USE_TLS
        connected = mqtt.connect(
            clientId.c_str(), MQTT_USERNAME, MQTT_PASSWORD);
#else
        connected = mqtt.connect(clientId.c_str());
#endif

        if (connected) {
            Serial.println("MQTT terhubung.");
            if (mqtt.subscribe(MQTT_TOPIC_RESPON, 1)) {
                Serial.print("Berlangganan topik respon (QoS 1): ");
                Serial.println(MQTT_TOPIC_RESPON);
            }
            // Balasan dari sesi sebelum reconnect tidak lagi relevan.
            waitingResponse = false;
            drainQrQueue();
            // Backend memakai payload READY pada topik QR sebagai heartbeat perangkat.
            mqtt.publish(MQTT_TOPIC_QR, "READY");
            scanWindowStartMs = millis();
            indikatorSiap();
        } else {
            Serial.print("Gagal MQTT, rc=");
            Serial.print(mqtt.state());
            Serial.println(" — coba lagi dalam 2 detik.");
            serviceMqttFor(2000);
        }
    }
}

// -----------------------------------------------------
// QR callback dari ESP32QRCodeReader (dipanggil task kamera)
// DILARANG memanggil PubSubClient / WiFi / delay blocking di sini.
// -----------------------------------------------------
static void onQrDecoded(QRData data) {
    if (!data.valid || data.payload == nullptr) {
        return;
    }

    char buf[QR_MAX_LEN];
    strncpy(buf, (const char *)data.payload, QR_MAX_LEN - 1);
    buf[QR_MAX_LEN - 1] = '\0';

    // Trim sederhana (spasi/CR/LF di ujung).
    size_t len = strlen(buf);
    while (len > 0 && (buf[len - 1] == ' ' || buf[len - 1] == '\r' || buf[len - 1] == '\n')) {
        buf[--len] = '\0';
    }
    if (len == 0) return;

    // Non-blocking: bila queue penuh, bacaan dibuang agar task kamera tidak menunggu.
    xQueueSend(qrQueue, buf, 0);
}

static void formatBackendPayload(const char *decoded, char *out, size_t outLen) {
    const char *content = decoded;
    if (strncmp(content, "QR:", 3) == 0) {
        content += 3;
    }

    // Hitung field untuk menentukan apakah scan_id perlu ditambahkan.
    int fieldCount = 1;
    for (const char *p = content; *p != '\0'; ++p) {
        if (*p == '|') fieldCount++;
    }

    if (fieldCount >= 4) {
        // QR sudah membawa 4 field: kirim apa adanya (kompatibel).
        snprintf(out, outLen, "QR:%s", content);
        return;
    }

    // Format resmi: QR:{nomor|npm|nama|<scan_id>}
    // scan_id unik per event scan; QR fisik tetap 3 field.
    char scanId[32];
    snprintf(scanId, sizeof(scanId), "%lx-%lu",
             (unsigned long)(esp_random() & 0xFFFFFFUL), ++scanSeq);
    snprintf(out, outLen, "QR:%s|%s", content, scanId);
}

static void handleBackendResponse(const char *status) {
    if (strcmp(status, "VALID") == 0) {
        indikatorValid();
    } else if (strcmp(status, "PARKIR_PENUH") == 0) {
        indikatorParkirPenuh();
    } else if (strcmp(status, "SCAN_TOO_FAST") == 0) {
        indikatorScanTerlaluCepat();
    } else if (strcmp(status, "DUPLICATE_QR") == 0) {
        indikatorDuplicate();
    } else if (strcmp(status, "SERVER_ERROR") == 0) {
        indikatorServerError();
    } else {
        // INVALID atau balasan tak dikenal diperlakukan sebagai ditolak.
        indikatorInvalid();
    }
}

// -----------------------------------------------------
// Setup
// -----------------------------------------------------
void setup() {
    Serial.begin(115200);

    pinMode(FLASH_LED_PIN, OUTPUT);
    pinMode(RED_LED_PIN, OUTPUT);
    pinMode(BUZZER_PIN, OUTPUT);
    pinMode(RELAY_PIN, OUTPUT);

    setFlashLed(false);
    setRedLed(true);
    digitalWrite(BUZZER_PIN, LOW);
    relaySet(false);

    qrQueue = xQueueCreate(QR_QUEUE_LENGTH, QR_MAX_LEN);

    qrReader.setup();               // setup kamera AI-Thinker (pin internal library)
    qrReader.setDebug(false);
    qrReader.onDecode(onQrDecoded);
    qrReader.begin();

#if MQTT_USE_TLS
    espClient.setInsecure();        // broker memakai sertifikat sendiri/self-signed
#endif

    mqtt.setServer(MQTT_BROKER, MQTT_PORT);
    mqtt.setCallback(onMqttMessage);
    mqtt.setKeepAlive(MQTT_KEEPALIVE_SEC);
    mqtt.setBufferSize(512);

    connectWifi();
    connectMqtt();

    scanWindowStartMs = millis();
    Serial.println("ESP32-CAM siap. Arahkan QR KTM ke kamera.");
}

// -----------------------------------------------------
// Loop utama
// -----------------------------------------------------
void loop() {
    if (WiFi.status() != WL_CONNECTED) {
        connectWifi();
    }
    if (!mqtt.connected()) {
        connectMqtt();
    }
    mqtt.loop();

    unsigned long now = millis();

    // Ambil balasan backend (hanya relevan saat menunggu respons scan).
    bool haveResponse = false;
    char status[RESPONSE_MAX_LEN] = {0};
    taskENTER_CRITICAL(&mqttStateMux);
    if (responseReceived) {
        strncpy(status, responseBuf, RESPONSE_MAX_LEN - 1);
        status[RESPONSE_MAX_LEN - 1] = '\0';
        responseReceived = false;
        haveResponse = true;
    }
    taskEXIT_CRITICAL(&mqttStateMux);

    if (haveResponse) {
        if (waitingResponse) {
            waitingResponse = false;
            scanWindowStartMs = millis();
            drainQrQueue();   // hindari langsung membaca ulang kartu yang sama
            handleBackendResponse(status);
        }
        // Balasan tanpa scan aktif (mis. sisa retransmisi) diabaikan.
        return;
    }

    // QR baru berhasil di-decode: teruskan ke backend dan tunggu balasan.
    if (!waitingResponse && uxQueueMessagesWaiting(qrQueue) > 0) {
        char decoded[QR_MAX_LEN] = {0};
        // Peek dulu: bila publish gagal, pesan tetap di queue untuk dicoba lagi.
        if (xQueuePeek(qrQueue, decoded, 0) == pdTRUE) {
            char payload[QR_MAX_LEN + 40];
            formatBackendPayload(decoded, payload, sizeof(payload));
            Serial.print("QR terdeteksi, publish: ");
            Serial.println(payload);

            // QoS 1, retained=false: hindari pesan QR tersimpan di broker yang
            // akan diputar ulang saat reconnect/subscribe (transaksi ganda).
            if (mqtt.publish(
                    MQTT_TOPIC_QR,
                    (uint8_t *)payload,
                    (unsigned int)strlen(payload),
                    (uint8_t)1,
                    false)) {
                xQueueReceive(qrQueue, decoded, 0);
                drainQrQueue();   // buang bacaan duplikat selama menunggu balasan
                waitingResponse = true;
                waitResponseStartMs = now;
                scanWindowStartMs = now;
            }
            return;
        }
    }

    // Backend tidak membalas tepat waktu: kembali memindai (tidak mengunci perangkat).
    if (waitingResponse && now - waitResponseStartMs >= RESPONSE_TIMEOUT_MS) {
        Serial.println("Timeout menunggu balasan backend.");
        waitingResponse = false;
        drainQrQueue();
        scanWindowStartMs = now;
        indikatorInvalid();
        return;
    }

    // Tidak ada QR dalam jendela pemindaian: beri tahu backend + kedip status.
    if (!waitingResponse && now - scanWindowStartMs >= SCAN_TIMEOUT_MS) {
        mqtt.publish(MQTT_TOPIC_QR, "SCAN_TIMEOUT");
        setRedLed(true);
        serviceMqttFor(250);
        setRedLed(false);
        scanWindowStartMs = millis();
    }
}
