import eventlet

# CATATAN: eventlet versi terpasang tidak menerima argumen dns=False.
# Kegagalan resolusi "localhost" saat monkey-patch dihindari dengan memakai
# IP literal 127.0.0.1 pada fallback MongoDB di app/config.py.
eventlet.monkey_patch()

import logging
import threading

# Tanpa ini, log INFO MQTT (mis. "MQTT CONNECTED") terfilter level default
# WARNING sehingga terlihat seolah MQTT tidak aktif. Aktifkan INFO di sini.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

from app import create_app
from app.controllers.socket_controller import socketio
from app.mqtt.mqtt_client import start_mqtt

app = create_app()


def run_mqtt(app):
    start_mqtt(app)


if __name__ == "__main__":
    threading.Thread(target=run_mqtt, args=(app,), daemon=True).start()
    socketio.run(app, debug=app.config["DEBUG"], use_reloader=False)
