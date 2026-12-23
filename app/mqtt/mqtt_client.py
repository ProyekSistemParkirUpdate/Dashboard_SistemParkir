import logging
import threading
import time
import uuid

import paho.mqtt.client as mqtt

from app.config import Config
from app.controllers.socket_controller import socketio
from app.models.db_models import (
    format_label_jurusan,
    get_jurusan_map,
    normalisasi_kode_jurusan,
    utc_ke_wib,
    utc_now_naive,
)
from app.models.parkir_model import ParkirModel

logger = logging.getLogger(__name__)

# Diekspor untuk kompatibilitas test/import lama; nilai produksinya
# selalu dibaca dari app.config saat start_mqtt() berjalan.
MQTT_TOPIC_QR = Config.MQTT_TOPIC_QR
MQTT_TOPIC_RESPON = Config.MQTT_TOPIC_RESPON

MQTT_QOS = 1

# Legacy fallback (pesan tanpa scan_id): cegah publish ulang payload sama
# dalam window singkat. TIDAK dipakai untuk pesan yang punya scan_id.
last_qr = {}
_last_qr_lock = threading.Lock()
DUPLICATE_WINDOW = ParkirModel.SCAN_COOLDOWN  # detik (fallback kompatibilitas)
LAST_QR_TTL_SECONDS = 60  # entri last_qr lebih tua dari ini di-prune

# Idempotensi event scan: scan_id -> {status, payload, ts}
_scan_results = {}
_scan_results_lock = threading.Lock()
SCAN_ID_TTL_SECONDS = 120


def _mqtt_config(app):
    """Ambil konfigurasi MQTT dari Flask config dengan fallback aman."""
    cfg = getattr(app, "config", {}) or {}

    def cfg_get(key, default):
        try:
            value = cfg.get(key, default)
        except AttributeError:
            value = default
        return default if value is None else value

    return {
        "broker": cfg_get("MQTT_BROKER", Config.MQTT_BROKER),
        "port": int(cfg_get("MQTT_PORT", Config.MQTT_PORT)),
        "keepalive": int(cfg_get("MQTT_KEEPALIVE", Config.MQTT_KEEPALIVE)),
        "topic_qr": cfg_get("MQTT_TOPIC_QR", Config.MQTT_TOPIC_QR),
        "topic_respon": cfg_get("MQTT_TOPIC_RESPON", Config.MQTT_TOPIC_RESPON),
        "username": cfg_get("MQTT_USERNAME", None),
        "password": cfg_get("MQTT_PASSWORD", None),
        "use_tls": bool(cfg_get("MQTT_USE_TLS", False)),
    }


def _prune_last_qr(now):
    """Buang entri last_qr yang melewati TTL agar dict tidak tumbuh terus."""
    with _last_qr_lock:
        expired = [
            payload
            for payload, seen_at in last_qr.items()
            if (now - seen_at).total_seconds() >= LAST_QR_TTL_SECONDS
        ]
        for payload in expired:
            del last_qr[payload]


def _hapus_last_qr(payload):
    """Hapus penanda legacy agar QR gagal sementara dapat dicoba ulang."""
    with _last_qr_lock:
        last_qr.pop(payload, None)


def _prune_scan_results(now):
    with _scan_results_lock:
        expired = [
            scan_id
            for scan_id, item in _scan_results.items()
            if (now - item.get("ts", now)).total_seconds() >= SCAN_ID_TTL_SECONDS
        ]
        for scan_id in expired:
            del _scan_results[scan_id]


def _get_scan_result(scan_id):
    with _scan_results_lock:
        item = _scan_results.get(scan_id)
        return dict(item) if item else None


def _set_scan_result(scan_id, status, payload=None):
    """Catat hasil terminal per scan_id (kecuali SERVER_ERROR).

    SERVER_ERROR TIDAK di-cache: kegagalan DB bukan transaksi berhasil,
    sehingga retry dengan scan_id yang sama boleh diproses ulang setelah
    database pulih.
    """
    if not scan_id:
        return
    with _scan_results_lock:
        _scan_results.pop(scan_id, None)
        if status == ParkirModel.STATUS_SERVER_ERROR:
            return
        _scan_results[scan_id] = {
            "status": status,
            "payload": payload or {},
            "ts": utc_now_naive(),
        }


def _publish_status(client, topic_respon, status, *, qos=MQTT_QOS):
    client.publish(topic_respon, status, qos=qos)
    return status


def _emit_status(status, **extra):
    data = {"status": status}
    data.update(extra)
    socketio.emit("qr_status", data)
    return data


def start_mqtt(app):
    config = _mqtt_config(app)
    topic_qr = config["topic_qr"]
    topic_respon = config["topic_respon"]

    # client_id dibuat unik agar restart/redeploy tidak saling menendang sesi lama.
    client_id = f"flask-parkir-backend-{uuid.uuid4().hex[:8]}"
    client = mqtt.Client(client_id=client_id)

    # ================= AUTH & TLS =================
    if config["username"] is not None:
        client.username_pw_set(config["username"], config["password"])

    if config["use_tls"]:
        client.tls_set()

    # Reconnect otomatis dengan jeda progresif saat broker restart/putus.
    try:
        client.reconnect_delay_set(min_delay=1, max_delay=30)
    except Exception:
        logger.exception("Gagal mengatur reconnect_delay MQTT")

    # ================= CONNECT / DISCONNECT =================
    def on_connect(client, userdata, flags, rc):
        if rc == 0:
            logger.info("MQTT telah terhubung")
            client.subscribe(topic_qr, qos=MQTT_QOS)
        else:
            logger.warning("MQTT connect gagal, rc=%s", rc)

    def on_disconnect(client, userdata, rc):
        if rc == 0:
            logger.info("MQTT disconnected normal")
        else:
            logger.warning(
                "MQTT terputus (rc=%s); loop_start akan reconnect otomatis", rc
            )

    # ================= MESSAGE =================
    def _handle_payload(client, payload, now):
        # timeout scan
        if payload == "SCAN_TIMEOUT":
            # Tidak ada QR yang terbaca, sehingga tidak ada kode/nama jurusan.
            socketio.emit(
                "qr_status",
                {
                    "status": "TIMEOUT",
                    "message": "QR tidak terdeteksi selama 15 detik",
                    "kode_jurusan": "",
                    "nama_jurusan": format_label_jurusan(""),
                },
            )
            return

        # =================================================
        # STATUS ESP
        # =================================================
        if payload == "READY":
            logger.info("ESP ONLINE & READY")
            socketio.emit("qr_status", {"status": "READY"})
            return

        # =================================================
        # ABAIKAN COMMAND INTERNAL ESP
        # =================================================
        if payload.startswith(("LED", "BUZZER")):
            logger.info("Command ESP diabaikan: %s", payload)
            return

        # =================================================
        # SEMUA SELAIN QR -> INVALID
        # =================================================
        if not payload.startswith("QR:"):
            logger.warning("Payload bukan QR resmi")
            client.publish(topic_respon, ParkirModel.STATUS_INVALID, qos=MQTT_QOS)
            return

        # =================================================
        # PARSING QR
        # FORMAT KOMPATIBEL:
        # - QR:{nomor|npm|nama}          (legacy, 3 field)
        # - QR:{nomor|npm|nama|scan_id}  (baru, 4 field; scan_id dari firmware)
        # Isi QR Code fisik tetap 3 field; scan_id hanya metadata transport MQTT.
        # =================================================
        qr_clean = payload[3:].strip("{}")
        parts = qr_clean.split("|")

        if len(parts) == 3:
            nomor, npm, nama = parts
            scan_id = ""
        elif len(parts) == 4:
            nomor, npm, nama, scan_id = parts
        else:
            logger.warning("Format QR salah")
            client.publish(topic_respon, ParkirModel.STATUS_INVALID, qos=MQTT_QOS)
            socketio.emit(
                "qr_status",
                {
                    "status": "INVALID",
                    "kode_jurusan": "",
                    "nama_jurusan": format_label_jurusan(""),
                },
            )
            return

        nomor = normalisasi_kode_jurusan(nomor)
        npm = (npm or "").strip()
        nama = (nama or "").strip()
        scan_id = (scan_id or "").strip()

        kode_jurusan = nomor
        jurusan_map = get_jurusan_map([kode_jurusan])
        nama_jurusan = format_label_jurusan(kode_jurusan, jurusan_map.get(kode_jurusan))

        # =================================================
        # IDEMPOTENSI EVENT (scan_id)
        # =================================================
        # scan_id unik per event pemindaian. Jika sama (redelivery MQTT QoS1 /
        # retry firmware), balas status terminal terakhir TANPA transaksi baru.
        if scan_id:
            _prune_scan_results(now)
            existing = _get_scan_result(scan_id)
            if existing:
                # Jangan mengulang VALID (dapat membuka palang dua kali) dan
                # jangan mengulang event qr_status (menduplikat riwayat UI).
                logger.info("Duplikat event scan_id diabaikan: %s", scan_id)
                _publish_status(client, topic_respon, ParkirModel.STATUS_DUPLICATE_QR)
                _emit_status(
                    ParkirModel.STATUS_DUPLICATE_QR,
                    npm=npm,
                    nama=nama,
                    kode_jurusan=kode_jurusan,
                    nama_jurusan=nama_jurusan,
                )
                return
        else:
            # Fallback legacy (tanpa scan_id): debounce payload sama window singkat.
            # Ini hanya untuk kompatibilitas firmware lama; firmware baru harus
            # mengirim scan_id agar scan keluar/masuk beruntun tidak tertahan.
            duplicate_window = ParkirModel.SCAN_COOLDOWN
            try:
                duplicate_window = int(app.config.get("SCAN_COOLDOWN", duplicate_window))
            except Exception:
                pass

            _prune_last_qr(now)
            with _last_qr_lock:
                last_seen = last_qr.get(payload)
                is_duplicate = bool(
                    last_seen
                    and (now - last_seen).total_seconds() < duplicate_window
                )
            if is_duplicate:
                logger.info("Duplikat QR legacy diabaikan (tanpa scan_id)")
                _publish_status(client, topic_respon, ParkirModel.STATUS_DUPLICATE_QR)
                _emit_status(
                    ParkirModel.STATUS_DUPLICATE_QR,
                    npm=npm,
                    nama=nama,
                    kode_jurusan=kode_jurusan,
                    nama_jurusan=nama_jurusan,
                )
                return
            # Tandai terlihat; akan dihapus jika hasil SERVER_ERROR agar bisa retry.
            with _last_qr_lock:
                last_qr[payload] = now

        # =================================================
        # VALIDASI USER (beda DB error vs invalid bisnis)
        # =================================================
        ok_user, code_user, _detail = ParkirModel.validate_user_detail(npm, nama)
        if not ok_user:
            if code_user == ParkirModel.VALID_DB_ERROR:
                logger.error("Validasi gagal karena DB error: npm=%s", npm)
                if not scan_id:
                    _hapus_last_qr(payload)
                status = _publish_status(client, topic_respon, ParkirModel.STATUS_SERVER_ERROR)
                emit_payload = _emit_status(
                    status,
                    npm=npm,
                    nama=nama,
                    kode_jurusan=kode_jurusan,
                    nama_jurusan=nama_jurusan,
                )
                _set_scan_result(scan_id, status, emit_payload)
                return

            logger.warning("User tidak valid (%s): npm=%s", code_user, npm)
            status = _publish_status(client, topic_respon, ParkirModel.STATUS_INVALID)
            emit_payload = _emit_status(
                status,
                npm=npm,
                nama=nama,
                kode_jurusan=kode_jurusan,
                nama_jurusan=nama_jurusan,
                reason=code_user,
            )
            _set_scan_result(scan_id, status, emit_payload)
            return

        # =================================================
        # PROSES PARKIR
        # =================================================
        ok, aksi, result = ParkirModel.process_scan(nomor, npm, nama, scan_id=scan_id)
        if not ok:
            status = aksi if aksi in (
                ParkirModel.STATUS_SCAN_TOO_FAST,
                ParkirModel.STATUS_PARKIR_PENUH,
                ParkirModel.STATUS_SERVER_ERROR,
            ) else ParkirModel.STATUS_INVALID
            if status == ParkirModel.STATUS_SERVER_ERROR and not scan_id:
                _hapus_last_qr(payload)
            _publish_status(client, topic_respon, status)
            emit_payload = _emit_status(
                status,
                aksi=status,
                npm=npm,
                nama=nama,
                kode_jurusan=kode_jurusan,
                nama_jurusan=nama_jurusan,
            )
            _set_scan_result(scan_id, status, emit_payload)
            return

        durasi = (result or {}).get("durasi", "-")
        status = ParkirModel.STATUS_VALID
        _publish_status(client, topic_respon, status)

        emit_payload = _emit_status(
            status,
            aksi=aksi,
            npm=npm,
            nama=nama,
            durasi=durasi,
            kode_jurusan=kode_jurusan,
            nama_jurusan=nama_jurusan,
        )

        socketio.emit(
            "qr_update",
            {
                "waktu": utc_ke_wib(now).strftime("%H:%M"),
                "status": aksi,
                "npm": npm,
                "nama": nama,
                "durasi": durasi,
                "kode_jurusan": kode_jurusan,
                "nama_jurusan": nama_jurusan,
            },
        )

        if isinstance(result, dict):
            socketio.emit("parkir_stats", result)

        _set_scan_result(scan_id, status, emit_payload)

    def on_message(client, userdata, msg):
        try:
            payload = msg.payload.decode()
        except UnicodeDecodeError:
            logger.warning("Payload MQTT bukan UTF-8, diabaikan")
            return
        except Exception:
            logger.exception("Gagal decode payload MQTT")
            return

        try:
            with app.app_context():
                payload = payload.strip()
                now = utc_now_naive()
                logger.info("MQTT masuk: %s", payload)
                _handle_payload(client, payload, now)
        except Exception:
            # Kegagalan DB/proses di satu pesan tidak boleh mematikan
            # thread loop MQTT. Kirim SERVER_ERROR agar firmware tidak menunggu.
            logger.exception("Gagal memproses pesan MQTT")
            try:
                client.publish(topic_respon, ParkirModel.STATUS_SERVER_ERROR, qos=MQTT_QOS)
                socketio.emit("qr_status", {"status": ParkirModel.STATUS_SERVER_ERROR})
            except Exception:
                logger.exception("Gagal mengirim SERVER_ERROR MQTT")

    # ================= REGISTER =================
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message

    # Koneksi awal dengan retry terbatas (exception saja). Bila masih gagal,
    # loop_start() akan tetap mencoba reconnect dengan reconnect_delay.
    for attempt in range(1, 6):
        try:
            client.connect(config["broker"], config["port"], config["keepalive"])
            break
        except Exception:
            logger.exception("Percobaan koneksi MQTT ke-%s gagal", attempt)
            if attempt < 5:
                time.sleep(2)

    client.loop_start()
