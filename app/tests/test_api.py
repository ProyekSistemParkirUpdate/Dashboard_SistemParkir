from app import create_app
from unittest.mock import patch, MagicMock


def test_dashboard_summary_requires_login():
    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        response = client.get("/api/v1/dashboard/summary")

        assert response.status_code == 401

        data = response.get_json()
        assert data["success"] is False
        assert "login" in data["message"].lower()


def test_dashboard_summary_success():
    app = create_app()
    app.config["TESTING"] = True

    mock_stats = {
        "sedang_di_dalam": 4,
        "total_scan_hari_ini": 12,
        "rata_rata_str": "1j 30m",
        "avg_detik": 5400,
    }

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"

        with patch(
            "app.controllers.api_controller.ParkirModel.get_dashboard_stats",
            return_value=mock_stats,
        ):
            response = client.get("/api/v1/dashboard/summary")

    assert response.status_code == 200

    data = response.get_json()

    assert data["success"] is True
    assert data["data"]["sedang_di_dalam"] == 4
    assert data["data"]["total_scan_hari_ini"] == 12
    assert data["data"]["rata_rata_str"] == "1j 30m"
    assert data["data"]["avg_detik"] == 5400


def test_dashboard_latest_requires_login():
    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        response = client.get("/api/v1/dashboard/latest")

    assert response.status_code == 401

    data = response.get_json()
    assert data["success"] is False


def test_dashboard_latest_default_limit():
    app = create_app()
    app.config["TESTING"] = True

    mock_logs = []

    for i in range(10):
        log = MagicMock()
        log.id = f"test-{i}"
        log.nomor = f"{i:06d}"
        log.npm = f"7142400{i:02d}"
        log.nama = f"Pengguna {i}"
        log.waktu_masuk = None
        log.waktu_keluar = None
        log.status = "masuk"

        mock_logs.append(log)

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"

        with patch("app.controllers.api_controller.ParkirLog.objects") as mock_objects:
            mock_objects.order_by.return_value.limit.return_value = mock_logs

            response = client.get("/api/v1/dashboard/latest")

    assert response.status_code == 200

    result = response.get_json()

    assert result["success"] is True
    assert result["count"] == 10
    assert len(result["data"]) == 10
    assert result["data"][0]["status"] == "masuk"


def test_dashboard_latest_rejects_invalid_limit():
    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"

        response = client.get("/api/v1/dashboard/latest?limit=abc")

    assert response.status_code == 400


def test_dashboard_latest_rejects_limit_over_100():
    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"

        response = client.get("/api/v1/dashboard/latest?limit=101")

    assert response.status_code == 400


def test_dashboard_chart_requires_login():
    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        response = client.get("/api/v1/dashboard/chart")

    assert response.status_code == 401
    assert response.get_json()["success"] is False


def test_dashboard_chart_rejects_invalid_days():
    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"

        response = client.get("/api/v1/dashboard/chart?days=abc")

    assert response.status_code == 400


def test_dashboard_chart_rejects_days_over_31():
    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"

        response = client.get("/api/v1/dashboard/chart?days=32")

    assert response.status_code == 400


def test_dashboard_chart_success():
    from datetime import datetime
    from unittest.mock import MagicMock, patch

    app = create_app()
    app.config["TESTING"] = True

    log_masuk = MagicMock()
    log_masuk.waktu_masuk = datetime.utcnow().replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    log_masuk.waktu_keluar = None

    log_keluar = MagicMock()
    log_keluar.waktu_masuk = datetime.utcnow().replace(
        hour=8, minute=0, second=0, microsecond=0
    )
    log_keluar.waktu_keluar = datetime.utcnow().replace(
        hour=9, minute=0, second=0, microsecond=0
    )

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"

        with patch("app.controllers.api_controller.ParkirLog.objects") as mock_objects:
            mock_objects.side_effect = [
                [log_masuk, log_keluar],
                [log_keluar],
            ]

            response = client.get("/api/v1/dashboard/chart?days=7")

    assert response.status_code == 200

    result = response.get_json()

    assert result["success"] is True
    assert result["days"] == 7
    assert len(result["data"]) == 7

    for item in result["data"]:
        assert "tanggal" in item
        assert "masuk" in item
        assert "keluar" in item
