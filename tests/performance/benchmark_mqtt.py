"""Benchmark MQTT: latency publish->respon & throughput (CHK-033).

Mengirim pesan QR sekuensial ke topik QR dan mengukur waktu sampai
balasan pada topik respon diterima (time.perf_counter_ns), pada laju
target tertentu. Butuh: broker aktif (Config.MQTT_*), backend Flask
berjalan ATAU start_mqtt aktif, dan data mahasiswa seed (seed_data.py).

Contoh:
    python tests/performance/benchmark_mqtt.py --count 100 --rate 10
    python tests/performance/benchmark_mqtt.py --count 50 --rate 50 --repetitions 3
"""

import argparse
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import paho.mqtt.client as mqtt  # noqa: E402

from app.config import Config  # noqa: E402
from bench_lib import summarize, tulis_hasil  # noqa: E402


def jalankan_sesi(count, rate):
    latencies = []
    errors = 0
    lock = threading.Lock()
    pending_since = {}

    client = mqtt.Client(client_id=f"bench-mqtt-{int(time.time())}")

    def on_message(_client, _userdata, msg):
        with lock:
            started = pending_since.pop("last", None)
        if started is not None:
            latencies.append((time.perf_counter_ns() - started) / 1e6)

    client.on_message = on_message
    client.username_pw_set(Config.MQTT_USERNAME, Config.MQTT_PASSWORD) \
        if Config.MQTT_USERNAME else None
    client.connect(Config.MQTT_BROKER, Config.MQTT_PORT, 60)
    client.subscribe(Config.MQTT_TOPIC_RESPON, qos=1)
    client.loop_start()

    interval = 1.0 / rate if rate else 0
    started_all = time.perf_counter_ns()
    try:
        for i in range(count):
            npm = f"888{i % 100000:07d}"
            with lock:
                pending_since["last"] = time.perf_counter_ns()
            client.publish(
                Config.MQTT_TOPIC_QR, f"QR:{{B{i:05d}|{npm}|Mahasiswa Bench}}", qos=1
            )
            time.sleep(interval)
        # Beri waktu balasan terakhir tiba.
        deadline = time.time() + 5
        while time.time() < deadline and len(latencies) < count:
            time.sleep(0.05)
    finally:
        elapsed_s = (time.perf_counter_ns() - started_all) / 1e9
        client.loop_stop()
        client.disconnect()

    errors = max(0, count - len(latencies))
    return {
        "target_rate_msg_s": rate,
        "requested": count,
        "latency": summarize(latencies),
        "throughput_msg_s": (len(latencies) / elapsed_s) if elapsed_s else None,
        "success_rate_pct": (len(latencies) / count * 100) if count else None,
        "error_rate_pct": (errors / count * 100) if count else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--rate", type=float, default=10, help="pesan/detik")
    parser.add_argument("--repetitions", type=int, default=1)
    args = parser.parse_args()

    hasil = {
        "broker": Config.MQTT_BROKER,
        "port": Config.MQTT_PORT,
        "runs": [jalankan_sesi(args.count, args.rate) for _ in range(args.repetitions)],
    }
    tulis_hasil("mqtt_metrics.json", hasil)
    print(hasil["runs"])


if __name__ == "__main__":
    main()
