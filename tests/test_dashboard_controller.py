from pathlib import Path

import pytest
from flask import Flask

# 1. TAMBAHKAN IMPORT INI
from flask_wtf.csrf import CSRFProtect

from app.controllers.dashboard_controller import dashboard_bp


@pytest.fixture
def client():
    app = Flask(
        __name__,
        template_folder=Path(__file__).resolve().parents[1]
        / "app"
        / "views"
        / "templates",
    )
    app.config["SECRET_KEY"] = "test-secret"

    # 2. MATIKAN VALIDASI CSRF AGAR TEST POST BERHASIL
    app.config["WTF_CSRF_ENABLED"] = False

    # 3. INISIALISASI CSRF PROTECT AGAR JINJA MENGENAL csrf_token()
    CSRFProtect(app)

    app.register_blueprint(dashboard_bp)
    return app.test_client()


def test_dashboard_controller_import():
    from app.controllers import dashboard_controller

    assert dashboard_controller is not None


@pytest.mark.parametrize(
    ("form_data", "expected_message"),
    [
        ({}, "Semua field harus diisi."),
        (
            {
                "email": "staff@example.test",
                "username": "staff",
                "password": "secret",
                "confirm_password": "different",
            },
            "Password dan konfirmasi password tidak cocok.",
        ),
    ],
)
def test_register_validation_preserves_flash_message(
    client, monkeypatch, form_data, expected_message
):
    from app.controllers import dashboard_controller

    with client.session_transaction() as sess:
        sess["user_id"] = "dummy_user_id"
        sess["username"] = "admin_test"
        sess["role"] = "admin"

    flash_calls = []
    monkeypatch.setattr(
        dashboard_controller,
        "flash",
        lambda message, category: flash_calls.append((message, category)),
    )

    response = client.post("/register", data=form_data)

    assert response.status_code == 200
    assert flash_calls == [(expected_message, "error")]


def test_register_anonymous_can_access(client):
    # Revisi CHK-004 atas persetujuan pengguna: registrasi publik dibuka
    # kembali — anonim dapat membuka form dan mengirimnya tanpa login.
    # GET menampilkan form register (bukan redirect ke login).
    response = client.get("/register")
    assert response.status_code == 200

    # POST kosong sebagai anonim ditangani validasi form (200),
    # bukan redirect ke login.
    response = client.post("/register", data={})
    assert response.status_code == 200


def test_ajax_admin_endpoints_return_json_401_for_anonymous(client):
    # CHK-019: endpoint Ajax admin mengembalikan JSON 401, bukan redirect HTML.
    for url in [
        "/admin/mahasiswa/ocr",
        "/admin/mahasiswa/ocr/simpan",
        "/admin/mahasiswa/import-csv",
    ]:
        response = client.post(url, json={} if url.endswith("simpan") else None)
        assert response.status_code == 401, url
        assert response.get_json()["success"] is False


def test_ajax_admin_endpoints_return_json_403_for_petugas(client):
    with client.session_transaction() as sess:
        sess["user_id"] = "dummy_user_id"
        sess["username"] = "petugas_test"
        sess["role"] = "petugas"

    response = client.post("/admin/mahasiswa/ocr")
    assert response.status_code == 403
    assert response.get_json()["success"] is False


def test_ocr_error_response_is_sanitized(client, monkeypatch):
    import io as _io

    from PIL import Image

    from app.controllers import dashboard_controller

    with client.session_transaction() as sess:
        sess["user_id"] = "dummy_user_id"
        sess["username"] = "admin_test"
        sess["role"] = "admin"

    buffer = _io.BytesIO()
    Image.new("RGB", (32, 32), color="white").save(buffer, format="PNG")
    buffer.seek(0)
    buffer.name = "uji.png"

    def _boom(_image):
        raise RuntimeError(r"secret path C:\internal\tesseract.exe gagal")

    monkeypatch.setattr(
        dashboard_controller.pytesseract, "image_to_string", _boom
    )

    response = client.post(
        "/admin/mahasiswa/ocr",
        data={"image_file": (buffer, "uji.png")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 500
    body = response.get_data(as_text=True)
    assert "internal" not in body
    assert "tesseract.exe" not in body
    assert response.get_json()["success"] is False


def test_csrf_protect_rejects_post_without_token(client):
    client.application.config["WTF_CSRF_ENABLED"] = True
    try:
        response = client.post("/login", data={"username": "x", "password": "y"})
        assert response.status_code == 400
    finally:
        client.application.config["WTF_CSRF_ENABLED"] = False


def test_update_profile_rejects_invalid_email_without_crash(client, monkeypatch):
    from unittest.mock import MagicMock

    from app.controllers import dashboard_controller

    user = MagicMock()
    user.id = "507f1f77bcf86cd799439011"
    user.username = "lama"
    user.email = "lama@example.test"

    monkeypatch.setattr(
        dashboard_controller.ParkirModel, "get_user_by_id", lambda _id: user
    )

    with client.session_transaction() as sess:
        sess["user_id"] = str(user.id)
        sess["username"] = "lama"
        sess["role"] = "petugas"

    response = client.post(
        "/profile/update",
        data={"username": "baru", "email": "bukan-email", "password": ""},
    )

    assert response.status_code == 302
    user.save.assert_not_called()


def test_grafik_harian_uses_user_id_lookup(client, monkeypatch):
    from unittest.mock import MagicMock

    from app.controllers import dashboard_controller

    user = MagicMock()
    user.username = "nama-baru"
    user.role = "petugas"

    monkeypatch.setattr(
        dashboard_controller.ParkirModel, "get_user_by_id", lambda _id: user
    )

    with client.session_transaction() as sess:
        sess["user_id"] = "507f1f77bcf86cd799439011"
        sess["username"] = "nama-baru"
        sess["role"] = "petugas"

    response = client.get("/grafik-harian")
    assert response.status_code == 200
    assert b"nama-baru" in response.data
