import sys
import os
import pytest

# 👉 Tambahkan ROOT project ke PYTHONPATH
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app.mqtt import mqtt_client


@pytest.fixture(autouse=True)
def reset_last_qr():
    mqtt_client.last_qr.clear()
