# ULBIParkir — Sistem Informasi Parkir Kampus Berbasis IoT

Sistem pencatatan keluar‑masuk kendaraan mahasiswa berbasis pemindaian QR KTM:
ESP32-CAM membaca QR, meneruskan payload `QR:{nomor|npm|nama}` via MQTT ke
backend Flask, lalu data disimpan di MongoDB dan ditampilkan secara real-time
ke dashboard web (Socket.IO + REST API).

```text
ESP32-CAM ──MQTT──► Broker ──► Flask ──► MongoDB
                              │            │
                              └─ Socket.IO / REST ──► Dashboard Web
```

## Teknologi

Python 3.12 · Flask 2.3 · MongoEngine/MongoDB Atlas · Flask-SocketIO (eventlet)
· Paho MQTT · ReportLab (PDF) · Pillow/pytesseract (OCR) · Chart.js/Boxicons

## Prasyarat

- Python 3.12 dan MongoDB (lokal atau Atlas) yang dapat dijangkau dari mesin ini.
- (Opsional) Broker MQTT — untuk broker publik contoh memakai nilai di `.env.example`.
- (Opsional, firmware) Arduino IDE/`arduino-cli` + library `ESP32QRCodeReader` & `PubSubClient`, board AI-Thinker ESP32-CAM.

## Instalasi

```powershell
cd Dashboard_SistemParkir
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Konfigurasi

Salin `.env.example` menjadi `.env`, lalu isi nilainya (file `.env` berisi
kredensial — **jangan pernah di-commit**):

| Variabel | Keterangan |
|---|---|
| `SECRET_KEY` | Kunci sesi Flask acak yang kuat (wajib; aplikasi menolak startup bila lemah/kosong di luar testing) |
| `MONGO_URI` / `MONGO_DB_NAME` | URI & nama database MongoDB |
| `FLASK_DEBUG` | `1` untuk mode debug |
| `MQTT_BROKER`, `MQTT_PORT`, `MQTT_KEEPALIVE` | Broker MQTT |
| `MQTT_TOPIC_QR`, `MQTT_TOPIC_RESPON` | Topik scan & respon |
| `MQTT_USERNAME`, `MQTT_PASSWORD`, `MQTT_USE_TLS` | Auth/TLS broker (opsional) |
| `CORS_ALLOWED_ORIGINS` | Origin Socket.IO (pisahkan koma; jangan pakai `*` di production) |
| `TOTAL_SLOT`, `SCAN_COOLDOWN` | Kapasitas parkir (default 250) & cooldown scan (default 5 dtk) |
| `APP_TIMEZONE` | Zona waktu aplikasi (`Asia/Jakarta`) |
| `TESSERACT_CMD` | Path executable Tesseract untuk OCR (opsional; default dari `PATH`) |

## Menjalankan

```powershell
python app.py
```

Server berjalan di `http://127.0.0.1:5000`. Login dengan akun yang sudah ada
di koleksi `user` (role `admin`/`petugas`); registrasi akun baru hanya dapat
dilakukan admin yang sudah login.

## Simulasi QR Tanpa Hardware

```powershell
mosquitto_pub -h <broker> -p <port> -t "ulbiparkir/gate/qr" -m "READY"
mosquitto_pub -h <broker> -p <port> -t "ulbiparkir/gate/qr" -m "QR:{B001|714240001|Nama Uji}"
mosquitto_sub -h <broker> -p <port> -t "ulbiparkir/gate/respon" -v
```

## API Ringkas (`/api/v1`)

`GET /dashboard/summary` · `GET /dashboard/latest` · `GET /dashboard/chart`
· `GET /dashboard/hourly` · `GET /riwayat` · `GET /riwayat/export` (CSV,
tanggal wajib) · `GET /laporan-bulanan/pdf` (admin)

Semua endpoint tanggal menolak format selain `YYYY-MM-DD` (ketat) dan seluruh
waktu laporan konsisten dalam WIB.

## Struktur Proyek

| Path | Isi |
|---|---|
| `app.py` | Entry point (eventlet monkey-patch, thread MQTT, Socket.IO) |
| `app/` | Factory aplikasi, `config.py`, controllers, models, MQTT, views |
| `firmware/` | Sketch ESP32-CAM + `secrets.example.h` (salin menjadi `secrets.h`) |
| `tests/` | Unit test + `tests/integration/` (DB/MQTT nyata, ter-gate) |
| `tests/performance/` | Skrip seed & benchmark kinerja |
| `docs/bab3/`, `docs/bab4/` | Dokumentasi perancangan & hasil pengujian |
| `docs/testing/` | Matriks black-box BB-001–BB-036 |
| `CHECKLIST_PROYEK.md` | Roadmap teknis CHK-001–CHK-036 beserta statusnya |
| `CLAUDE.md` | Memori proyek & protokol eksekusi checklist |

## Pengujian

```powershell
python -m pytest -q                                            # unit + sebagian integrasi
python -W error::DeprecationWarning -m pytest -q             # tanpa warning proyek
$env:INTEGRATION_MQTT = "1"; python -m pytest tests/integration -q  # alur MQTT nyata (broker uji)
```

Hasil terakhir: **51 passed, 1 skipped** (skip = alur MQTT integrasi yang
digerbang env). Rencana black-box: `docs/testing/blackbox_test_plan.md`.
Benchmark: `tests/performance/README.md`.

## Firmware ESP32-CAM

```powershell
Copy-Item firmware\secrets.example.h firmware\secrets.h   # isi kredensial lokal; jangan commit
arduino-cli compile --fqbn esp32:esp32:esp32cam firmware
```

## Keamanan

- Jangan baca/tampilkan/commit isi `.env`, `SECRET_KEY`, URI MongoDB, kredensial MQTT, atau `firmware/secrets.h`.
- Semua form POST dilindungi CSRF; endpoint Ajax mengembalikan JSON 401/403.
- Socket.IO hanya menerima koneksi sesi login yang valid di database.

Dokumentasi lengkap: [`docs/bab3/README.md`](docs/bab3/README.md) (perancangan)
dan [`docs/bab4/README.md`](docs/bab4/README.md) (implementasi & hasil pengujian).
