import sys
import os
import pytest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app.mqtt import mqtt_client
from app import create_app

@pytest.fixture
def app():
    app = create_app()

    app.config.update(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,  
            "SECRET_KEY": "test-secret-key",
        }
    )

    # Setup context aplikasi
    with app.app_context():
        yield app


@pytest.fixture
def client(app):
    """Fixture untuk membuat test client Flask"""
    return app.test_client()

@pytest.fixture(autouse=True)
def reset_last_qr():
    mqtt_client.last_qr.clear()


# ============================================================
# Fixture integration test (CHK-030)
# ============================================================
@pytest.fixture(scope="session")
def mongo_required():
    """Lewati (skip) test integrasi bila MongoDB uji tidak reachable."""
    try:
        # Inisialisasi koneksi MongoEngine lebih dulu (fixture session-scope
        # dapat berjalan sebelum fixture `app` function-scope dibuat).
        from app import create_app

        create_app()

        from app.models.db_models import ParkirLog

        ParkirLog._get_collection().database.command("ping")
    except Exception as exc:  # koneksi gagal/timeout
        pytest.skip(f"MongoDB uji tidak tersedia: {exc}")


@pytest.fixture(scope="session")
def broker_required():
    """Lewati test MQTT integrasi bila broker tidak reachable."""
    import socket

    from app.config import Config

    try:
        with socket.create_connection(
            (Config.MQTT_BROKER, Config.MQTT_PORT), timeout=2
        ):
            pass
    except Exception as exc:
        pytest.skip(f"Broker MQTT tidak tersedia: {exc}")
