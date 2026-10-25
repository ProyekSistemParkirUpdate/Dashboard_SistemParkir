from pathlib import Path

import pytest
from flask import Flask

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

    flash_calls = []
    monkeypatch.setattr(
        dashboard_controller,
        "flash",
        lambda message, category: flash_calls.append((message, category)),
    )

    response = client.post("/register", data=form_data)

    assert response.status_code == 200
    assert flash_calls == [(expected_message, "error")]
