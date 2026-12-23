import sys, os
import os
import sys
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

# Tambahkan root project ke sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.mqtt import mqtt_client


@pytest.fixture
def app_mock():
    class AppContextMock:
        def __enter__(self):
            pass

        def __exit__(self, *args):
            pass

    class AppMock:
        def app_context(self):
            return AppContextMock()

    return AppMock()


# ============================================================
# 1️⃣ TEST: start_mqtt harus membuat client dengan benar
# ============================================================
def test_start_mqtt_creates_client(app_mock):
    with patch("app.mqtt.mqtt_client.mqtt.Client") as MockClient:
        client_instance = MagicMock()
        MockClient.return_value = client_instance

        mqtt_client.start_mqtt(app_mock)

        # memastikan client dibuat
        MockClient.assert_called_once()


# ============================================================
# 2️⃣ TEST: on_connect memanggil subscribe dengan benar
# ============================================================
def test_on_connect(app_mock):
    with patch("app.mqtt.mqtt_client.mqtt.Client") as MockClient:

        client_instance = MagicMock()
        MockClient.return_value = client_instance

        mqtt_client.start_mqtt(app_mock)

        # ambil handler on_connect yg diregister
        on_connect = client_instance.on_connect

        # panggil handler
        on_connect(client_instance, None, None, 0)

        client_instance.subscribe.assert_called_with(
            mqtt_client.MQTT_TOPIC_QR, qos=1
        )


# ============================================================
# 3️⃣ TEST: payload bukan QR → publish INVALID
# ============================================================
def test_invalid_payload_publishes_invalid(app_mock):
    with (
        patch("app.mqtt.mqtt_client.mqtt.Client") as MockClient,
        patch("app.mqtt.mqtt_client.socketio.emit") as socket_emit_mock,
    ):
        client_instance = MagicMock()
        MockClient.return_value = client_instance

        mqtt_client.start_mqtt(app_mock)

        on_message = client_instance.on_message

        msg = MagicMock()
        msg.payload.decode.return_value = "INVALID_DATA"

        on_message(client_instance, None, msg)

        client_instance.publish.assert_called_with(
            mqtt_client.MQTT_TOPIC_RESPON, "INVALID", qos=1
        )


# ============================================================
# 4️⃣ TEST: payload format QR salah → INVALID
# ============================================================
def test_wrong_format_qr(app_mock):
    with (
        patch("app.mqtt.mqtt_client.mqtt.Client") as MockClient,
        patch("app.mqtt.mqtt_client.socketio.emit") as socket_emit_mock,
    ):
        client_instance = MagicMock()
        MockClient.return_value = client_instance

        mqtt_client.start_mqtt(app_mock)
        on_message = client_instance.on_message

        msg = MagicMock()
        msg.payload.decode.return_value = "QR:INVALIDFORMAT"

        on_message(client_instance, None, msg)

        client_instance.publish.assert_called_with(
            mqtt_client.MQTT_TOPIC_RESPON, "INVALID", qos=1
        )


# ============================================================
# 5️⃣ TEST: user tidak valid → INVALID
# ============================================================
def test_invalid_user(app_mock):
    with (
        patch("app.mqtt.mqtt_client.mqtt.Client") as MockClient,
        patch(
            "app.mqtt.mqtt_client.ParkirModel.validate_user_detail",
            return_value=(False, "NOT_FOUND", "not_found"),
        ),
        patch("app.mqtt.mqtt_client.socketio.emit") as socket_emit_mock,
    ):
        client_instance = MagicMock()
        MockClient.return_value = client_instance

        mqtt_client.start_mqtt(app_mock)
        on_message = client_instance.on_message

        msg = MagicMock()
        msg.payload.decode.return_value = "QR:{1|123|User}"

        on_message(client_instance, None, msg)

        client_instance.publish.assert_called_with(
            mqtt_client.MQTT_TOPIC_RESPON, "INVALID", qos=1
        )


# ============================================================
# 6️⃣ TEST: user valid → publish VALID
# ============================================================
def test_valid_user(app_mock):
    with (
        patch("app.mqtt.mqtt_client.mqtt.Client") as MockClient,
        patch(
            "app.mqtt.mqtt_client.ParkirModel.validate_user_detail",
            return_value=(True, "OK", "ok"),
        ),
        patch(
            "app.mqtt.mqtt_client.ParkirModel.process_scan",
            return_value=(True, "MASUK", {"durasi": "10m"}),
        ),
        patch("app.mqtt.mqtt_client.socketio.emit") as socket_emit_mock,
    ):
        client_instance = MagicMock()
        MockClient.return_value = client_instance

        mqtt_client.start_mqtt(app_mock)
        on_message = client_instance.on_message

        msg = MagicMock()
        msg.payload.decode.return_value = "QR:{1|123|User}"

        on_message(client_instance, None, msg)

        client_instance.publish.assert_called_with(
            mqtt_client.MQTT_TOPIC_RESPON, "VALID", qos=1
        )


# ============================================================
# 7️⃣ TEST: payload korup non-UTF8 tidak crash
# ============================================================
def test_corrupt_payload_does_not_crash(app_mock):
    with patch("app.mqtt.mqtt_client.mqtt.Client") as MockClient:
        client_instance = MagicMock()
        MockClient.return_value = client_instance
        mqtt_client.start_mqtt(app_mock)

        msg = MagicMock()
        msg.payload = b"\xff\xfe\xfd"
        client_instance.on_message(client_instance, None, msg)  # tidak raise

        client_instance.publish.assert_not_called()


# ============================================================
# 8️⃣ TEST: exception proses tidak crash
# ============================================================
def test_process_exception_does_not_crash(app_mock):
    with (
        patch("app.mqtt.mqtt_client.mqtt.Client") as MockClient,
        patch(
            "app.mqtt.mqtt_client.ParkirModel.validate_user_detail",
            return_value=(True, "OK", "ok"),
        ),
        patch(
            "app.mqtt.mqtt_client.ParkirModel.process_scan",
            side_effect=RuntimeError("db down"),
        ),
        patch("app.mqtt.mqtt_client.socketio.emit"),
    ):
        client_instance = MagicMock()
        MockClient.return_value = client_instance
        mqtt_client.start_mqtt(app_mock)

        msg = MagicMock()
        msg.payload.decode.return_value = "QR:{1|714240001|User}"
        client_instance.on_message(client_instance, None, msg)  # tidak raise


# ============================================================
# 9️⃣ TEST: SCAN_TOO_FAST / PARKIR_PENUH diteruskan apa adanya
# ============================================================
@pytest.mark.parametrize("aksi", ["SCAN_TOO_FAST", "PARKIR_PENUH"])
def test_specific_rejection_status_forwarded(app_mock, aksi):
    mqtt_client.last_qr.clear()
    with (
        patch("app.mqtt.mqtt_client.mqtt.Client") as MockClient,
        patch(
            "app.mqtt.mqtt_client.ParkirModel.validate_user_detail",
            return_value=(True, "OK", "ok"),
        ),
        patch(
            "app.mqtt.mqtt_client.ParkirModel.process_scan",
            return_value=(False, aksi, {}),
        ),
        patch("app.mqtt.mqtt_client.socketio.emit") as emit_mock,
    ):
        client_instance = MagicMock()
        MockClient.return_value = client_instance
        mqtt_client.start_mqtt(app_mock)

        msg = MagicMock()
        msg.payload.decode.return_value = "QR:{1|714240001|User}"
        client_instance.on_message(client_instance, None, msg)

        client_instance.publish.assert_called_with(
            mqtt_client.MQTT_TOPIC_RESPON, aksi, qos=1
        )
        statuses = [c.args[1].get("status") for c in emit_mock.call_args_list]
        assert aksi in statuses


# ============================================================
# 🔟 TEST: on_disconnect terdaftar
# ============================================================
def test_on_disconnect_registered(app_mock):
    with patch("app.mqtt.mqtt_client.mqtt.Client") as MockClient:
        client_instance = MagicMock()
        MockClient.return_value = client_instance
        mqtt_client.start_mqtt(app_mock)

        assert callable(client_instance.on_disconnect)
        client_instance.on_disconnect(client_instance, None, 1)  # tidak raise
        client_instance.reconnect_delay_set.assert_called()
