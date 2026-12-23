"""Integration test CHK-030: Flask + MongoDB nyata + MQTT + Socket.IO.

Test di file ini TIDAK memakai mock database. Fixture `mongo_required`
dan `broker_required` di tests/conftest.py akan melakukan skip bila
infrastruktur uji (MongoDB/Broker) tidak tersedia di lingkungan berjalan,
sehingga suite unit lain tetap hijau di mesin tanpa Mongo/Mosquitto.
"""

import os
import time
import uuid
from datetime import timedelta

import pytest


def _npm_uji():
    return "999" + f"{uuid.uuid4().int % 10_000_000:07d}"


@pytest.fixture()
def seeded_mahasiswa(app, mongo_required):
    """Buat satu Mahasiswa uji di DB nyata; selalu dibersihkan setelah test."""
    from app.models.db_models import Mahasiswa, ParkirLog

    npm = _npm_uji()
    Mahasiswa(npm=npm, nama="Mahasiswa Integrasi", nomor="", aktif=True).save()
    try:
        yield npm
    finally:
        ParkirLog.objects(npm=npm).delete()
        Mahasiswa.objects(npm=npm).delete()


def test_mongo_indexes_created(app, mongo_required):
    from app.models.db_models import ParkirLog

    ParkirLog.ensure_indexes()
    indexes = ParkirLog._get_collection().index_information()
    nama_indeks = " ".join(indexes.keys())
    # Indeks komposit CHK-011 harus terbentuk di MongoDB uji.
    assert "npm" in nama_indeks
    assert len(indexes) >= 4


def test_api_endpoints_real_db(app, mongo_required):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["user_id"] = "integration-test"
        sess["role"] = "admin"

    for url in [
        "/api/v1/dashboard/summary",
        "/api/v1/dashboard/latest?limit=5",
        "/api/v1/dashboard/chart?days=7",
        "/api/v1/dashboard/hourly",
        "/api/v1/riwayat?page=1&per_page=5",
    ]:
        response = client.get(url)
        assert response.status_code == 200, url
        assert response.get_json()["success"] is True

    # Ekspor tanpa tanggal wajib ditolak (CHK-018).
    assert client.get("/api/v1/riwayat/export").status_code == 400


def test_process_scan_cross_day_real_db(app, mongo_required, seeded_mahasiswa):
    from app.models.db_models import (
        ParkirLog,
        tanggal_wib_ke_utc,
        utc_ke_wib,
        utc_now_naive,
    )
    from app.models.parkir_model import ParkirModel

    # Tanggal WIB kemarin (tidak bergantung jam berapa test dijalankan).
    wib_sekarang = utc_ke_wib(utc_now_naive())
    kemarin = tanggal_wib_ke_utc(wib_sekarang.date() - timedelta(days=1)) + timedelta(
        hours=10
    )
    ParkirLog(
        nomor="B001",
        npm=seeded_mahasiswa,
        nama="Mahasiswa Integrasi",
        waktu_masuk=kemarin,
        status="masuk",
    ).save()

    ok, aksi, _stats = ParkirModel.process_scan(
        "B001", seeded_mahasiswa, "Mahasiswa Integrasi"
    )

    assert (ok, aksi) == (True, "MASUK")
    aktif = ParkirLog.objects(npm=seeded_mahasiswa, status="masuk").count()
    assert aktif == 1


def test_socketio_auth_real_db(app, mongo_required):
    from werkzeug.security import generate_password_hash

    from app.controllers.socket_controller import socketio
    from app.models.db_models import User

    suffix = uuid.uuid4().hex[:8]
    user = User(
        username=f"integ_{suffix}",
        email=f"integ_{suffix}@example.test",
        password=generate_password_hash("rahasia123"),
        role="petugas",
    )
    user.save()
    try:
        client = app.test_client()
        with client.session_transaction() as sess:
            sess["user_id"] = str(user.id)
            sess["role"] = "petugas"

        socket_client = socketio.test_client(app, flask_test_client=client)
        assert socket_client.is_connected()
    finally:
        user.delete()


@pytest.mark.skipif(
    os.getenv("INTEGRATION_MQTT") != "1",
    reason="Set INTEGRATION_MQTT=1 dengan broker uji aktif untuk alur MQTT nyata",
)
def test_mqtt_e2e_real_broker(app, mongo_required, broker_required, seeded_mahasiswa):
    import paho.mqtt.client as mqtt

    from app.config import Config
    from app.models.db_models import ParkirLog
    from app.mqtt.mqtt_client import start_mqtt

    start_mqtt(app)

    publisher = mqtt.Client(client_id=f"integration-publisher-{uuid.uuid4().hex[:6]}")
    publisher.connect(Config.MQTT_BROKER, Config.MQTT_PORT, 10)
    publisher.loop_start()
    try:
        payload = f"QR:{{B001|{seeded_mahasiswa}|Mahasiswa Integrasi}}"
        publisher.publish(Config.MQTT_TOPIC_QR, payload, qos=1)

        deadline = time.time() + 10
        ditemukan = False
        while time.time() < deadline:
            ditemukan = ParkirLog.objects(npm=seeded_mahasiswa).count() > 0
            if ditemukan:
                break
            time.sleep(0.25)
        assert ditemukan, "Log parkir dari alur MQTT nyata tidak muncul di MongoDB"
    finally:
        publisher.loop_stop()
        publisher.disconnect()
