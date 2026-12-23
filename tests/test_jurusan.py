"""Unit test fondasi master jurusan (tanpa DB nyata)."""

from datetime import datetime, timezone

import pytest
from flask import Flask


class _DummyQuery:
    def __init__(self, items):
        self._items = list(items)

    def filter(self, **kwargs):
        items = self._items
        for key, value in kwargs.items():
            if key == "is_active":
                items = [i for i in items if bool(getattr(i, "is_active", False)) == bool(value)]
            elif key == "kode_jurusan__in":
                allowed = set(value)
                items = [i for i in items if getattr(i, "kode_jurusan", None) in allowed]
            else:
                raise AssertionError(f"Filter tidak didukung di dummy test: {key}")
        return _DummyQuery(items)

    def only(self, *_fields):
        return self

    def __iter__(self):
        return iter(self._items)


class _DummyJurusan:
    def __init__(self, kode_jurusan, nama_jurusan, is_active=True):
        self.kode_jurusan = kode_jurusan
        self.nama_jurusan = nama_jurusan
        self.is_active = is_active


def test_normalisasi_kode_jurusan_mempertahankan_leading_zero():
    from app.models.db_models import normalisasi_kode_jurusan

    assert normalisasi_kode_jurusan(" 041104 ") == "041104"
    assert normalisasi_kode_jurusan("041104") == "041104"
    assert normalisasi_kode_jurusan(41104) == "41104"  # tidak dipakai untuk input normal, tapi aman sebagai string
    assert normalisasi_kode_jurusan(None) == ""
    assert normalisasi_kode_jurusan("  ") == ""


def test_resolve_nama_jurusan_kode_terdaftar_dan_tidak_terdaftar():
    from app.models.db_models import resolve_nama_jurusan

    mapping = {"041104": "D4 Teknik Informatika"}
    assert resolve_nama_jurusan("041104", mapping) == "D4 Teknik Informatika"
    assert resolve_nama_jurusan(" 041104 ", mapping) == "D4 Teknik Informatika"
    assert resolve_nama_jurusan("999999", mapping) == "Belum Terdaftar (999999)"
    assert resolve_nama_jurusan("", mapping) == "-"
    assert resolve_nama_jurusan(None, mapping) == "-"


def test_get_jurusan_map_mencegah_n_plus_one_dan_filter_kode(monkeypatch):
    from app.models import db_models

    items = [
        _DummyJurusan("041104", "D4 Teknik Informatika", True),
        _DummyJurusan("099999", "Nonaktif", False),
    ]
    monkeypatch.setattr(db_models.Jurusan, "objects", _DummyQuery(items))

    mapping = db_models.get_jurusan_map(["041104", "041104", " 041104 ", "", None])
    assert mapping == {"041104": "D4 Teknik Informatika"}

    mapping_aktif = db_models.get_jurusan_map(aktif_saja=True)
    assert mapping_aktif == {"041104": "D4 Teknik Informatika"}


def test_process_scan_menyimpan_kode_jurusan_sebagai_string_terstrip(monkeypatch):
    from app.models.parkir_model import ParkirModel

    captured = {}

    class FakeMahasiswa:
        nama = "Budi"
        aktif = True

    class FakeMahasiswaQuery:
        def first(self):
            return FakeMahasiswa()

    class FakeExistingQuery:
        def order_by(self, *_args, **_kwargs):
            return self

        def first(self):
            return None

    class FakeParkirLog:
        objects = staticmethod(lambda **_kw: FakeExistingQuery())

        def __init__(self, **kwargs):
            captured.update(kwargs)
            self.waktu_masuk = datetime(2026, 1, 2, 8, 0, tzinfo=timezone.utc)

        def save(self):
            captured["saved"] = True

    monkeypatch.setattr("app.models.parkir_model.Mahasiswa.objects", lambda **kw: FakeMahasiswaQuery())
    monkeypatch.setattr("app.models.parkir_model.ParkirLog", FakeParkirLog)
    monkeypatch.setattr(
        ParkirModel,
        "get_dashboard_stats",
        staticmethod(lambda: {"total_scan_hari_ini": 1, "sedang_di_dalam": 0}),
    )

    ok, aksi, result = ParkirModel.process_scan(" 041104 ", "714240001", "Budi")

    assert ok is True
    assert aksi == "MASUK"
    assert captured["nomor"] == "041104"  # leading zero dipertahankan
    assert captured["npm"] == "714240001"
    assert captured["nama"] == "Budi"
    assert captured["saved"] is True
    assert result["total_scan_hari_ini"] == 1


def test_serialisasi_log_menyertakan_kode_dan_nama_jurusan(monkeypatch):
    # Import lokal agar monkeypatch aman.
    from app.controllers import api_controller

    class DummyLog:
        id = "abc123"
        nomor = " 041104 "
        npm = "714240001"
        nama = "Budi"
        waktu_masuk = datetime(2026, 1, 2, 1, 0, tzinfo=timezone.utc)
        waktu_keluar = None
        status = "masuk"

    monkeypatch.setattr(api_controller, "get_jurusan_map", lambda kode_list=None, aktif_saja=False: {"041104": "D4 Teknik Informatika"})

    data = api_controller.serialisasi_log(DummyLog())

    assert data["kode_jurusan"] == "041104"
    assert data["nama_jurusan"] == "D4 Teknik Informatika"
    # kompatibilitas lama: field nomor masih ada dan berisi kode
    assert data["nomor"] == "041104"


def test_serialisasi_log_fallback_belum_terdaftar(monkeypatch):
    from app.controllers import api_controller

    class DummyLog:
        id = "abc124"
        nomor = "999999"
        npm = "714240002"
        nama = "Sari"
        waktu_masuk = None
        waktu_keluar = None
        status = "masuk"

    monkeypatch.setattr(api_controller, "get_jurusan_map", lambda kode_list=None, aktif_saja=False: {})

    data = api_controller.serialisasi_log(DummyLog())
    assert data["kode_jurusan"] == "999999"
    assert data["nama_jurusan"] == "Belum Terdaftar (999999)"

def _make_dashboard_test_client(monkeypatch):
    from pathlib import Path
    from flask import Flask
    from flask_wtf.csrf import CSRFProtect
    from app.controllers.dashboard_controller import dashboard_bp

    app = Flask(
        __name__,
        template_folder=Path(__file__).resolve().parents[1] / "app" / "views" / "templates",
    )
    app.config["SECRET_KEY"] = "test-secret"
    app.config["WTF_CSRF_ENABLED"] = False
    CSRFProtect(app)
    app.register_blueprint(dashboard_bp)
    return app.test_client()


def test_tambah_jurusan_menyimpan_kode_string_leading_zero(monkeypatch):
    from app.controllers import dashboard_controller

    saved = {}

    class FakeJurusanObjects:
        def first(self):
            return None

    class FakeJurusanDoc:
        objects = staticmethod(lambda **kwargs: FakeJurusanObjects())

        def __init__(self, **kwargs):
            saved.update(kwargs)

        def save(self):
            saved["saved"] = True

    monkeypatch.setattr(dashboard_controller, "Jurusan", FakeJurusanDoc)

    client = _make_dashboard_test_client(monkeypatch)
    with client.session_transaction() as sess:
        sess["user_id"] = "admin1"
        sess["username"] = "admin"
        sess["role"] = "admin"

    resp = client.post(
        "/admin/jurusan/tambah",
        data={"kode_jurusan": " 041104 ", "nama_jurusan": "D4 Teknik Informatika", "jenjang": "D4"},
        follow_redirects=False,
    )

    assert resp.status_code == 302
    assert saved["kode_jurusan"] == "041104"
    assert saved["nama_jurusan"] == "D4 Teknik Informatika"
    assert saved["jenjang"] == "D4"
    assert saved["is_active"] is True
    assert saved["saved"] is True


def test_tambah_jurusan_menolak_duplikat(monkeypatch):
    from app.controllers import dashboard_controller

    class Existing:
        pass

    class FakeJurusanObjects:
        def first(self):
            return Existing()

    class FakeJurusanDoc:
        called = False
        objects = staticmethod(lambda **kwargs: FakeJurusanObjects())

        def __init__(self, **kwargs):
            FakeJurusanDoc.called = True

        def save(self):
            FakeJurusanDoc.called = True

    monkeypatch.setattr(dashboard_controller, "Jurusan", FakeJurusanDoc)

    client = _make_dashboard_test_client(monkeypatch)
    with client.session_transaction() as sess:
        sess["user_id"] = "admin1"
        sess["username"] = "admin"
        sess["role"] = "admin"

    resp = client.post(
        "/admin/jurusan/tambah",
        data={"kode_jurusan": "041104", "nama_jurusan": "D4 Teknik Informatika"},
        follow_redirects=False,
    )

    assert resp.status_code == 302
    assert FakeJurusanDoc.called is False


def _make_api_test_client(app):
    app.config["TESTING"] = True
    return app.test_client()


def test_api_jurusan_options_mengembalikan_master_dan_belum_terdaftar(monkeypatch):
    from app import create_app
    from app.controllers import api_controller

    class DummyJ:
        def __init__(self, kode, nama, jenjang="D4"):
            self.kode_jurusan = kode
            self.nama_jurusan = nama
            self.jenjang = jenjang

    class DummyQuery:
        def order_by(self, *_a, **_kw):
            return self

        def __iter__(self):
            return iter([DummyJ("041104", "D4 Teknik Informatika")])

    monkeypatch.setattr(api_controller.Jurusan, "objects", lambda **kw: DummyQuery())

    client = _make_api_test_client(create_app())
    with client.session_transaction() as sess:
        sess["user_id"] = "u1"

    resp = client.get("/api/v1/jurusan/options")
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data[0] == {"kode_jurusan": "041104", "nama_jurusan": "D4 Teknik Informatika", "jenjang": "D4"}
    assert data[-1]["kode_jurusan"] == "__unregistered__"


def test_api_riwayat_menampilkan_nama_jurusan_dan_filter_kode(monkeypatch):
    from datetime import datetime, timezone
    from app import create_app
    from app.controllers import api_controller

    class DummyLog:
        def __init__(self, kode, npm, nama):
            self.id = "x"
            self.nomor = kode
            self.npm = npm
            self.nama = nama
            self.waktu_masuk = datetime(2026, 1, 2, 1, 0, tzinfo=timezone.utc)
            self.waktu_keluar = None
            self.status = "masuk"

    log_terdaftar = DummyLog("041104", "714240001", "Budi")
    log_belum = DummyLog("999999", "714240002", "Sari")

    class DummyQuery:
        def __init__(self, items):
            self.items = items
            self.filters = []

        def __and__(self, other):
            return DummyQuery(self.items)

        def __invert__(self):
            return DummyQuery(self.items)

        def order_by(self, *_a, **_kw):
            return self

        def count(self):
            return len(self.items)

        def skip(self, *_a, **_kw):
            return self

        def limit(self, *_a, **_kw):
            return self

        def __iter__(self):
            return iter(self.items)

    monkeypatch.setattr(api_controller, "get_jurusan_map", lambda kode_list=None, aktif_saja=False: {"041104": "D4 Teknik Informatika"})
    monkeypatch.setattr(api_controller, "_kode_terdaftar_set", lambda: {"041104"})
    monkeypatch.setattr(api_controller.ParkirLog, "objects", lambda *a, **kw: DummyQuery([log_terdaftar]))

    client = _make_api_test_client(create_app())
    with client.session_transaction() as sess:
        sess["user_id"] = "u1"

    resp = client.get("/api/v1/riwayat?kode_jurusan=041104")
    assert resp.status_code == 200
    row = resp.get_json()["data"][0]
    assert row["kode_jurusan"] == "041104"
    assert row["nama_jurusan"] == "D4 Teknik Informatika"
    assert row["nomor"] == "041104"


def test_export_csv_memuat_kode_dan_nama_jurusan(monkeypatch):
    from datetime import datetime, timezone
    from app import create_app
    from app.controllers import api_controller

    class DummyLog:
        nomor = "041104"
        npm = "714240001"
        nama = "Budi"
        waktu_masuk = datetime(2026, 1, 2, 1, 0, tzinfo=timezone.utc)
        waktu_keluar = None
        status = "masuk"

    class DummyQuery:
        def __and__(self, other):
            return self

        def order_by(self, *_a, **_kw):
            return self

        def __iter__(self):
            return iter([DummyLog()])

    monkeypatch.setattr(api_controller, "get_jurusan_map", lambda kode_list=None, aktif_saja=False: {"041104": "D4 Teknik Informatika"})
    monkeypatch.setattr(api_controller.ParkirLog, "objects", lambda *a, **kw: DummyQuery())

    client = _make_api_test_client(create_app())
    with client.session_transaction() as sess:
        sess["user_id"] = "u1"
        sess["role"] = "admin"

    resp = client.get("/api/v1/riwayat/export?start_date=2026-01-01&end_date=2026-01-07")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Kode Jurusan" in body
    assert "Nama Jurusan" in body
    assert "D4 Teknik Informatika" in body
    assert "041104" in body


def test_halaman_riwayat_memiliki_dropdown_jurusan(monkeypatch):
    from app import create_app
    from app.controllers import dashboard_controller

    class DummyUser:
        role = "admin"

    class DummyJ:
        kode_jurusan = "041104"
        nama_jurusan = "D4 Teknik Informatika"
        jenjang = "D4"

    class DummyQuery:
        def order_by(self, *_a, **_kw):
            return self

        def __iter__(self):
            return iter([DummyJ()])

    monkeypatch.setattr(dashboard_controller.ParkirModel, "get_user_by_id", staticmethod(lambda _id: DummyUser()))
    monkeypatch.setattr(dashboard_controller.Jurusan, "objects", lambda **kw: DummyQuery())

    client = _make_api_test_client(create_app())
    with client.session_transaction() as sess:
        sess["user_id"] = "u1"

    resp = client.get("/riwayat")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="filterKodeJurusan"' in html
    assert '<option value="041104">D4 Teknik Informatika</option>' in html
    assert '>Belum Terdaftar</option>' in html
    assert ">Jurusan</th>" in html


def test_mqtt_qr_update_mengirim_nama_jurusan(monkeypatch):
    from app import create_app
    from app.mqtt import mqtt_client

    emitted = []
    published = []

    instances = []

    class FakeMQTTClient:
        on_connect = None
        on_disconnect = None
        on_message = None

        def __init__(self, *args, **kwargs):
            instances.append(self)

        def username_pw_set(self, *args, **kwargs):
            pass

        def tls_set(self, *args, **kwargs):
            pass

        def reconnect_delay_set(self, *args, **kwargs):
            pass

        def subscribe(self, *args, **kwargs):
            pass

        def connect(self, *args, **kwargs):
            pass

        def loop_start(self, *args, **kwargs):
            pass

        def publish(self, topic, payload, qos=0):
            published.append((topic, payload))

    def fake_emit(event, data):
        emitted.append((event, data))

    class DummyMsg:
        payload = b"QR:{041104|714240001|Budi}"

    monkeypatch.setattr(mqtt_client.mqtt, "Client", FakeMQTTClient)
    monkeypatch.setattr(mqtt_client.socketio, "emit", fake_emit)
    monkeypatch.setattr(
        mqtt_client.ParkirModel,
        "validate_user_detail",
        staticmethod(lambda npm, nama: (True, "OK", "ok")),
    )
    monkeypatch.setattr(
        mqtt_client.ParkirModel,
        "process_scan",
        staticmethod(
            lambda kode, npm, nama, **kwargs: (
                True,
                "MASUK",
                {"total_scan_hari_ini": 1},
            )
        ),
    )
    monkeypatch.setattr(
        mqtt_client,
        "get_jurusan_map",
        lambda kode_list=None: {"041104": "D4 Teknik Informatika"},
    )

    app = create_app()
    with app.app_context():
        mqtt_client.start_mqtt(app)
        assert instances and instances[0].on_message is not None
        instances[0].on_message(instances[0], None, DummyMsg())

    updates = [d for ev, d in emitted if ev == "qr_update"]
    assert len(updates) == 1
    assert updates[0]["kode_jurusan"] == "041104"
    assert updates[0]["nama_jurusan"] == "D4 Teknik Informatika"
    statuses = [d for ev, d in emitted if ev == "qr_status"]
    assert statuses[0]["nama_jurusan"] == "D4 Teknik Informatika"
    assert (mqtt_client.MQTT_TOPIC_RESPON, "VALID") in published


def test_backfill_kode_jurusan_hanya_mengisi_kosong_dan_idempotent(monkeypatch):
    from types import SimpleNamespace
    import scripts.backfill_kode_jurusan_mahasiswa as backfill

    class DummyCtx:
        def __enter__(self):
            return None

        def __exit__(self, *args):
            return False

    class DummyApp:
        def app_context(self):
            return DummyCtx()

    class DummyDoc:
        def __init__(self, doc_id, kode=""):
            self.id = doc_id
            self.kode_jurusan = kode

    docs = [DummyDoc("m1"), DummyDoc("m2"), DummyDoc("m3", "041104")]
    diperbarui = []

    class DummyQuery:
        def __init__(self, items, doc=None):
            self.items = items
            self.doc = doc

        def only(self, *_a):
            return self

        def first(self):
            return self.items[0] if self.items else None

        def update_one(self, **kw):
            self.doc.kode_jurusan = kw["set__kode_jurusan"]
            diperbarui.append(self.doc.id)
            return 1

        def __iter__(self):
            return iter(self.items)

    def fake_mahasiswa_objects(*args, **kwargs):
        if "id" in kwargs:
            doc = next(d for d in docs if d.id == kwargs["id"])
            return DummyQuery([doc], doc=doc)
        if args:
            return DummyQuery([d for d in docs if not (d.kode_jurusan or "").strip()])
        return DummyQuery(docs)

    master = SimpleNamespace(nama_jurusan="D4 Teknik Informatika")
    monkeypatch.setattr(backfill, "create_app", lambda: DummyApp())
    monkeypatch.setattr(
        backfill.Jurusan, "objects", staticmethod(lambda *a, **kw: DummyQuery([master]))
    )
    monkeypatch.setattr(backfill.Mahasiswa, "objects", staticmethod(fake_mahasiswa_objects))

    assert backfill.jalankan(apply=False) == 0
    assert diperbarui == []

    assert backfill.jalankan(apply=True) == 0
    assert diperbarui == ["m1", "m2"]
    assert all(d.kode_jurusan == "041104" for d in docs)

    # Idempoten: jalankan ulang tidak mengubah apa pun.
    assert backfill.jalankan(apply=True) == 0
    assert diperbarui == ["m1", "m2"]


def test_backfill_menolak_jika_master_jurusan_belum_ada(monkeypatch, capsys):
    import scripts.backfill_kode_jurusan_mahasiswa as backfill

    class DummyCtx:
        def __enter__(self):
            return None

        def __exit__(self, *args):
            return False

    class DummyApp:
        def app_context(self):
            return DummyCtx()

    class DummyQuery:
        def first(self):
            return None

    monkeypatch.setattr(backfill, "create_app", lambda: DummyApp())
    monkeypatch.setattr(
        backfill.Jurusan, "objects", staticmethod(lambda *a, **kw: DummyQuery())
    )
    assert backfill.jalankan(apply=True) == 1
    assert "seed_jurusan.py --apply" in capsys.readouterr().out


def test_mqtt_qr_status_penolakan_dan_timeout_membawa_field_jurusan(monkeypatch):
    from app import create_app
    from app.mqtt import mqtt_client

    emitted = []
    instances = []
    aksi_ref = {"value": "PARKIR_PENUH"}

    class FakeMQTTClient:
        on_connect = None
        on_disconnect = None
        on_message = None

        def __init__(self, *args, **kwargs):
            instances.append(self)

        def username_pw_set(self, *args, **kwargs):
            pass

        def tls_set(self, *args, **kwargs):
            pass

        def reconnect_delay_set(self, *args, **kwargs):
            pass

        def subscribe(self, *args, **kwargs):
            pass

        def connect(self, *args, **kwargs):
            pass

        def loop_start(self, *args, **kwargs):
            pass

        def publish(self, *args, **kwargs):
            pass

    class DummyMsg:
        def __init__(self, payload):
            self.payload = payload

    monkeypatch.setattr(mqtt_client.mqtt, "Client", FakeMQTTClient)
    monkeypatch.setattr(
        mqtt_client.socketio, "emit", lambda event, data: emitted.append((event, data))
    )
    monkeypatch.setattr(
        mqtt_client.ParkirModel,
        "validate_user_detail",
        staticmethod(lambda npm, nama: (True, "OK", "ok")),
    )
    monkeypatch.setattr(
        mqtt_client.ParkirModel,
        "process_scan",
        staticmethod(lambda kode, npm, nama, **kwargs: (False, aksi_ref["value"], {})),
    )
    monkeypatch.setattr(
        mqtt_client,
        "get_jurusan_map",
        lambda kode_list=None: {"041104": "D4 Teknik Informatika"},
    )

    app = create_app()
    with app.app_context():
        mqtt_client.start_mqtt(app)
        handler = instances[0].on_message

        # Parkir penuh
        handler(instances[0], None, DummyMsg(b"QR:{041104|714240001|Budi}"))
        statuses = [d for ev, d in emitted if ev == "qr_status"]
        assert statuses[-1]["status"] == "PARKIR_PENUH"
        assert statuses[-1]["kode_jurusan"] == "041104"
        assert statuses[-1]["nama_jurusan"] == "D4 Teknik Informatika"

        # Scan terlalu cepat (payload berbeda agar tidak kena debounce MQTT)
        aksi_ref["value"] = "SCAN_TOO_FAST"
        handler(instances[0], None, DummyMsg(b"QR:{041104|714240002|Sari}"))
        statuses = [d for ev, d in emitted if ev == "qr_status"]
        assert statuses[-1]["status"] == "SCAN_TOO_FAST"
        assert statuses[-1]["kode_jurusan"] == "041104"
        assert statuses[-1]["nama_jurusan"] == "D4 Teknik Informatika"

        # Timeout: tidak ada QR yang terbaca
        handler(instances[0], None, DummyMsg(b"SCAN_TIMEOUT"))
        statuses = [d for ev, d in emitted if ev == "qr_status"]
        assert statuses[-1]["status"] == "TIMEOUT"
        assert statuses[-1]["kode_jurusan"] == ""
        assert statuses[-1]["nama_jurusan"] == "-"
