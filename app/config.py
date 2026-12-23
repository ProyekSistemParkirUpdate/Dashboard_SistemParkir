# app/config.py
import os
from datetime import timedelta
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - fallback sebelum python-dotenv terpasang
    load_dotenv = None

BASE_DIR = Path(__file__).resolve().parent.parent
if load_dotenv is not None:
    load_dotenv(BASE_DIR / ".env")

WEAK_SECRET_KEYS = {
    "",
    "ini_secret_key_default_please_change",
    "your-secret-key",
    "ganti-dengan-secret-key-acak-yang-kuat",
    "secret",
    "changeme",
}


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY")
    TESTING = os.getenv("TESTING", "0") == "1"
    DEBUG = os.getenv("FLASK_DEBUG", "0") == "1"

    # Keamanan cookie session & batas ukuran upload
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = os.getenv("SESSION_COOKIE_SAMESITE", "Lax")
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = timedelta(
        hours=int(os.getenv("SESSION_LIFETIME_HOURS", "8"))
    )
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", str(5 * 1024 * 1024)))

    # Kapasitas & cooldown parkir (dibaca ParkirModel dari current_app.config)
    TOTAL_SLOT = int(os.getenv("TOTAL_SLOT", "250"))
    SCAN_COOLDOWN = int(os.getenv("SCAN_COOLDOWN", "5"))

    # Origin yang diizinkan untuk Socket.IO (pisahkan dengan koma).
    # Default hanya origin lokal pengembangan; production wajib mengisi env ini.
    CORS_ALLOWED_ORIGINS = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ALLOWED_ORIGINS",
            "http://127.0.0.1:5000,http://localhost:5000",
        ).split(",")
        if origin.strip()
    ]

    # Konfigurasi MQTT
    MQTT_BROKER = os.getenv("MQTT_BROKER", "broker.hivemq.com")
    MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
    MQTT_KEEPALIVE = int(os.getenv("MQTT_KEEPALIVE", "60"))
    MQTT_TOPIC_QR = os.getenv("MQTT_TOPIC_QR", "ulbiparkir/gate/qr")
    MQTT_TOPIC_RESPON = os.getenv("MQTT_TOPIC_RESPON", "ulbiparkir/gate/respon")
    MQTT_USERNAME = os.getenv("MQTT_USERNAME") or None
    MQTT_PASSWORD = os.getenv("MQTT_PASSWORD") or None
    MQTT_USE_TLS = os.getenv("MQTT_USE_TLS", "0") == "1"

    # Konfigurasi MongoDB
    MONGODB_SETTINGS = {
        "db": os.getenv("MONGO_DB_NAME", "sistem_parkir"),
        "host": os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017/sistem_parkir"),
    }

    @staticmethod
    def validate_secret_key(secret_key, testing=False):
        if testing:
            return
        if not secret_key or str(secret_key).strip() in WEAK_SECRET_KEYS:
            raise RuntimeError(
                "SECRET_KEY wajib diisi dengan nilai acak yang kuat di .env/environment."
            )
