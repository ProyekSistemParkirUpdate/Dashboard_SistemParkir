import sys, os
import pytest
from unittest.mock import MagicMock, patch

# Tambahkan root project ke sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.mqtt import mqtt_client
from datetime import datetime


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

        client_instance.subscribe.assert_called_with(mqtt_client.MQTT_TOPIC_QR)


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
            mqtt_client.MQTT_TOPIC_RESPON, "INVALID"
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
            mqtt_client.MQTT_TOPIC_RESPON, "INVALID"
        )


# ============================================================
# 5️⃣ TEST: user tidak valid → INVALID
# ============================================================
def test_invalid_user(app_mock):
    with (
        patch("app.mqtt.mqtt_client.mqtt.Client") as MockClient,
        patch("app.mqtt.mqtt_client.ParkirModel.validate_user", return_value=False),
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
            mqtt_client.MQTT_TOPIC_RESPON, "INVALID"
        )


# ============================================================
# 6️⃣ TEST: user valid → publish VALID
# ============================================================
def test_valid_user(app_mock):
    with (
        patch("app.mqtt.mqtt_client.mqtt.Client") as MockClient,
        patch("app.mqtt.mqtt_client.ParkirModel.validate_user", return_value=True),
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
            mqtt_client.MQTT_TOPIC_RESPON, "VALID"
        )
