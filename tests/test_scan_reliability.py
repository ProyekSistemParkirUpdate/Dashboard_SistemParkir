"""Regresi audit/fix scanning QR: klasifikasi error, idempotensi scan_id,
toggle MASUK/KELUAR single-gate, dan respons terminal untuk firmware.
"""

from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest

from app.models.db_models import Mahasiswa, tanggal_wib_ke_utc, utc_ke_wib, utc_now_naive
from app.models.parkir_model import ParkirModel
from app.mqtt import mqtt_client


@pytest.fixture(autouse=True)
def bersihkan_state_mqtt():
    mqtt_client.last_qr.clear()
    mqtt_client._scan_results.clear()
    yield
    mqtt_client.last_qr.clear()
    mqtt_client._scan_results.clear()


@pytest.fixture
def app_mock():
    class AppContextMock:
        def __enter__(self):
            pass

        def __exit__(self, *args):
            pass

    class AppMock:
        config = {"SCAN_COOLDOWN": 5}

        def app_context(self):
            return AppContextMock()

    return AppMock()


# ============================================================
# validate_user_detail: bedakan error DB vs penolakan bisnis
# ============================================================
@pytest.mark.parametrize(
    "npm,qr_nama,db_doc,expected_code",
    [
        ("abc", "Budi", None, ParkirModel.VALID_INVALID_INPUT),
        ("12345", "Budi", None, ParkirModel.VALID_INVALID_INPUT),
        ("714240001", "Budi", None, ParkirModel.VALID_NOT_FOUND),
        ("714240001", "Budi", {"nama": "Budi", "aktif": False}, ParkirModel.VALID_INACTIVE),
        ("714240001", "Salah", {"nama": "Budi", "aktif": True}, ParkirModel.VALID_NAME_MISMATCH),
        ("714240001", "budi ", {"nama": "Budi", "aktif": True}, ParkirModel.VALID_OK),
    ],
)
def test_validate_user_detail_kode(npm, qr_nama, db_doc, expected_code):
    doc = None
    if db_doc is not None:
        doc = MagicMock()
        doc.nama = db_doc["nama"]
        doc.aktif = db_doc["aktif"]
    with patch("app.models.parkir_model.Mahasiswa.objects") as mock_objects:
        mock_objects.return_value.first.return_value = doc
        ok, code, _detail = ParkirModel.validate_user_detail(npm, qr_nama)
    assert code == expected_code
    assert ok is (code == ParkirModel.VALID_OK)


def test_validate_user_detail_db_error_bukan_invalid():
    with patch("app.models.parkir_model.Mahasiswa.objects") as mock_objects:
        mock_objects.return_value.first.side_effect = RuntimeError("mongo down")
        ok, code, _detail = ParkirModel.validate_user_detail("714240001", "Budi")
    assert (ok, code) == (False, ParkirModel.VALID_DB_ERROR)
    assert ParkirModel.validate_user("714240001", "Budi") is False


def test_mahasiswa_toleran_field_aditif():
    assert Mahasiswa._meta.get("strict") is False


# ============================================================
# process_scan: DB error & toggle MASUK/KELUAR
# ============================================================
def test_process_scan_db_error_menghasilkan_server_error():
    with patch("app.models.parkir_model.ParkirLog.objects") as mock_objects:
        mock_objects.return_value.order_by.return_value.first.side_effect = RuntimeError(
            "mongo down"
        )
        ok, aksi, _result = ParkirModel.process_scan("041104", "714240001", "Budi")
    assert (ok, aksi) == (False, ParkirModel.STATUS_SERVER_ERROR)


def test_process_scan_dengan_scan_id_bisa_keluar_setelah_masuk():
    wib_sekarang = utc_ke_wib(utc_now_naive())
    masuk_wib_lama = tanggal_wib_ke_utc(wib_sekarang.date()) + timedelta(hours=1)
    log_aktif = MagicMock()
    log_aktif.waktu_masuk = masuk_wib_lama
    log_aktif.waktu_keluar = None
    log_aktif.status = "masuk"

    with (
        patch("app.models.parkir_model.ParkirLog") as MockLog,
        patch("app.models.parkir_model.ParkirModel.get_dashboard_stats", return_value={"sedang_di_dalam": 1}),
    ):
        MockLog.objects.return_value.order_by.return_value.first.return_value = log_aktif
        ok, aksi, result = ParkirModel.process_scan(
            "041104", "714240001", "Budi", scan_id="scan-2"
        )
    assert (ok, aksi) == (True, "KELUAR")
    assert result["durasi_detik"] >= 0
    assert log_aktif.status == "keluar"


# ============================================================
# MQTT: respons terminal, idempotensi, klasifikasi error
# ============================================================
def _siapkan_handler(app_mock):
    """Ambil callback on_message yang dipasang start_mqtt()."""
    captured = {}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            captured["client"] = self

        def username_pw_set(self, *args, **kwargs):
            pass

        def tls_set(self, *args, **kwargs):
            pass

        def reconnect_delay_set(self, *args, **kwargs):
            pass

        def connect(self, *args, **kwargs):
            pass

        def loop_start(self):
            pass

        def subscribe(self, *args, **kwargs):
            pass

        def publish(self, topic, payload, qos=0):
            captured.setdefault("published", []).append((topic, payload, qos))

    with patch("app.mqtt.mqtt_client.mqtt.Client", FakeClient):
        mqtt_client.start_mqtt(app_mock)
    captured.setdefault("published", [])
    assert "client" in captured
    return captured


def test_mqtt_db_error_validasi_mengirim_server_error(app_mock):
    captured = _siapkan_handler(app_mock)
    msg = MagicMock()
    msg.payload = b"QR:{041104|714240001|Budi|sid-err}"

    with (
        patch("app.mqtt.mqtt_client.socketio.emit") as emit_mock,
        patch(
            "app.mqtt.mqtt_client.ParkirModel.validate_user_detail",
            return_value=(False, ParkirModel.VALID_DB_ERROR, "db_error"),
        ),
        patch("app.mqtt.mqtt_client.ParkirModel.process_scan") as mock_process,
    ):
        captured["client"].on_message(captured["client"], None, msg)

    assert captured["published"][-1][1] == ParkirModel.STATUS_SERVER_ERROR
    statuses = [c.args[1]["status"] for c in emit_mock.call_args_list if c.args[0] == "qr_status"]
    assert statuses == [ParkirModel.STATUS_SERVER_ERROR]
    mock_process.assert_not_called()
    # SERVER_ERROR tidak di-cache -> retry dengan scan_id sama tetap diproses.
    assert mqtt_client._get_scan_result("sid-err") is None


@pytest.mark.parametrize(
    "code",
    [
        ParkirModel.VALID_NOT_FOUND,
        ParkirModel.VALID_INACTIVE,
        ParkirModel.VALID_NAME_MISMATCH,
        ParkirModel.VALID_INVALID_INPUT,
    ],
)
def test_mqtt_penolakan_bisnis_mengirim_invalid_dengan_reason(app_mock, code):
    captured = _siapkan_handler(app_mock)
    msg = MagicMock()
    msg.payload = b"QR:{041104|714240001|Budi|sid-inv}"

    with (
        patch("app.mqtt.mqtt_client.socketio.emit") as emit_mock,
        patch(
            "app.mqtt.mqtt_client.ParkirModel.validate_user_detail",
            return_value=(False, code, "detail"),
        ),
        patch("app.mqtt.mqtt_client.ParkirModel.process_scan") as mock_process,
    ):
        captured["client"].on_message(captured["client"], None, msg)

    assert captured["published"][-1][1] == ParkirModel.STATUS_INVALID
    statuses = [c.args[1] for c in emit_mock.call_args_list if c.args[0] == "qr_status"]
    assert statuses[0]["status"] == "INVALID"
    assert statuses[0]["reason"] == code
    assert statuses[0]["kode_jurusan"] == "041104"
    mock_process.assert_not_called()


def test_mqtt_duplikat_scan_id_qos1_tidak_transaksi_ganda(app_mock):
    captured = _siapkan_handler(app_mock)
    payload = b"QR:{041104|714240001|Budi|sid-qos1}"
    msg = MagicMock()
    msg.payload = payload

    with (
        patch("app.mqtt.mqtt_client.socketio.emit") as emit_mock,
        patch(
            "app.mqtt.mqtt_client.ParkirModel.validate_user_detail",
            return_value=(True, "OK", "ok"),
        ),
        patch(
            "app.mqtt.mqtt_client.ParkirModel.process_scan",
            return_value=(True, "MASUK", {"durasi": "-"}),
        ) as mock_process,
    ):
        captured["client"].on_message(captured["client"], None, msg)
        captured["client"].on_message(captured["client"], None, msg)
        captured["client"].on_message(captured["client"], None, msg)

    assert mock_process.call_count == 1
    assert [p[1] for p in captured["published"]] == ["VALID", "DUPLICATE_QR", "DUPLICATE_QR"]
    status_events = [c.args[1]["status"] for c in emit_mock.call_args_list if c.args[0] == "qr_status"]
    assert status_events == ["VALID", "DUPLICATE_QR", "DUPLICATE_QR"]
    update_events = [c for c in emit_mock.call_args_list if c.args[0] == "qr_update"]
    assert len(update_events) == 1


def test_mqtt_scan_baru_same_qr_tetap_diproses(app_mock):
    captured = _siapkan_handler(app_mock)

    with (
        patch("app.mqtt.mqtt_client.socketio.emit"),
        patch(
            "app.mqtt.mqtt_client.ParkirModel.validate_user_detail",
            return_value=(True, "OK", "ok"),
        ),
        patch(
            "app.mqtt.mqtt_client.ParkirModel.process_scan",
            side_effect=[
                (True, "MASUK", {"durasi": "-"}),
                (True, "KELUAR", {"durasi": "2m"}),
            ],
        ) as mock_process,
    ):
        for scan_id, aksi_payload in [("sid-1", b"QR:{041104|714240001|Budi|sid-1}"),
                                      ("sid-2", b"QR:{041104|714240001|Budi|sid-2}")]:
            msg = MagicMock()
            msg.payload = aksi_payload
            captured["client"].on_message(captured["client"], None, msg)

    assert mock_process.call_count == 2
    assert [p[1] for p in captured["published"]] == ["VALID", "VALID"]
    assert [c.kwargs["scan_id"] for c in mock_process.call_args_list] == ["sid-1", "sid-2"]


def test_mqtt_server_error_bisa_retry_dengan_scan_id_sama(app_mock):
    captured = _siapkan_handler(app_mock)
    msg = MagicMock()
    msg.payload = b"QR:{041104|714240001|Budi|sid-retry}"

    with (
        patch("app.mqtt.mqtt_client.socketio.emit"),
        patch(
            "app.mqtt.mqtt_client.ParkirModel.validate_user_detail",
            return_value=(True, "OK", "ok"),
        ),
        patch(
            "app.mqtt.mqtt_client.ParkirModel.process_scan",
            side_effect=[
                (False, ParkirModel.STATUS_SERVER_ERROR, None),
                (True, "MASUK", {"durasi": "-"}),
            ],
        ) as mock_process,
    ):
        captured["client"].on_message(captured["client"], None, msg)
        captured["client"].on_message(captured["client"], None, msg)

    assert [p[1] for p in captured["published"]] == ["SERVER_ERROR", "VALID"]
    assert mock_process.call_count == 2


def test_mqtt_exception_tak_terduga_mengirim_server_error(app_mock):
    captured = _siapkan_handler(app_mock)
    msg = MagicMock()
    msg.payload = b"QR:{041104|714240001|Budi|sid-boom}"

    with (
        patch("app.mqtt.mqtt_client.socketio.emit"),
        patch(
            "app.mqtt.mqtt_client.ParkirModel.validate_user_detail",
            side_effect=RuntimeError("crash"),
        ),
    ):
        captured["client"].on_message(captured["client"], None, msg)

    assert captured["published"][-1][1] == ParkirModel.STATUS_SERVER_ERROR


def test_mqtt_timeout_tidak_mengunci_scan_berikutnya(app_mock):
    captured = _siapkan_handler(app_mock)

    with (
        patch("app.mqtt.mqtt_client.socketio.emit") as emit_mock,
        patch(
            "app.mqtt.mqtt_client.ParkirModel.validate_user_detail",
            return_value=(True, "OK", "ok"),
        ),
        patch(
            "app.mqtt.mqtt_client.ParkirModel.process_scan",
            return_value=(True, "MASUK", {"durasi": "-"}),
        ) as mock_process,
    ):
        msg_timeout = MagicMock()
        msg_timeout.payload = b"SCAN_TIMEOUT"
        captured["client"].on_message(captured["client"], None, msg_timeout)

        msg_qr = MagicMock()
        msg_qr.payload = b"QR:{041104|714240001|Budi|sid-after-timeout}"
        captured["client"].on_message(captured["client"], None, msg_qr)

    assert [c.args[1]["status"] for c in emit_mock.call_args_list if c.args[0] == "qr_status"] == [
        "TIMEOUT",
        "VALID",
    ]
    assert mock_process.call_count == 1
    assert captured["published"][-1][1] == "VALID"
