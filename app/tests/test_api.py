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
    from unittest.mock import MagicMock, patch

    from app.models.db_models import utc_ke_wib, utc_now_naive

    app = create_app()
    app.config["TESTING"] = True

    hari_ini_wib = utc_ke_wib(utc_now_naive()).date().isoformat()

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"

        mock_collection = MagicMock()
        mock_collection.aggregate.side_effect = [
            [{"_id": hari_ini_wib, "jumlah": 2}],
            [{"_id": hari_ini_wib, "jumlah": 1}],
        ]

        with patch(
            "app.controllers.api_controller.ParkirLog._get_collection",
            return_value=mock_collection,
        ):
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


def test_dashboard_hourly_success():
    from unittest.mock import MagicMock, patch

    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"

        mock_collection = MagicMock()
        mock_collection.aggregate.side_effect = [
            [{"_id": 10, "jumlah": 3}],
            [{"_id": 10, "jumlah": 1}],
        ]

        with patch(
            "app.controllers.api_controller.ParkirLog._get_collection",
            return_value=mock_collection,
        ):
            response = client.get("/api/v1/dashboard/hourly?date=2026-01-05")

    assert response.status_code == 200
    data = response.get_json()
    assert data["total_masuk"] == 3
    assert data["total_keluar"] == 1
    assert data["masuk"][10] == 3


def test_dashboard_hourly_rejects_loose_date():
    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"

        response = client.get("/api/v1/dashboard/hourly?date=2026-1-5")

    assert response.status_code == 400


def test_riwayat_empty_pagination_total_pages_one():
    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"

        with patch("app.controllers.api_controller.ParkirLog.objects") as mock_objects:
            qs = mock_objects.return_value.order_by.return_value
            qs.count.return_value = 0
            qs.skip.return_value.limit.return_value = []

            response = client.get("/api/v1/riwayat")

    assert response.status_code == 200
    pagination = response.get_json()["pagination"]
    assert pagination["total_data"] == 0
    assert pagination["total_pages"] == 1


def test_riwayat_rejects_loose_date():
    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"

        response = client.get(
            "/api/v1/riwayat?start_date=2026-1-5&end_date=2026-01-10"
        )

    assert response.status_code == 400


def test_export_requires_date_filter():
    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"
            session["role"] = "petugas"

        response = client.get("/api/v1/riwayat/export")

    assert response.status_code == 400


def test_export_streams_csv():
    from unittest.mock import MagicMock, patch

    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"
            session["role"] = "petugas"

        with patch("app.controllers.api_controller.ParkirLog.objects") as mock_objects:
            mock_objects.return_value.order_by.return_value = []

            response = client.get(
                "/api/v1/riwayat/export?start_date=2026-01-01&end_date=2026-01-07"
            )

    assert response.status_code == 200
    assert "text/csv" in response.content_type
    assert "Kode Jurusan" in response.get_data(as_text=True)


def test_pdf_requires_admin_and_caps_rows():
    app = create_app()
    app.config["TESTING"] = True

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"
            session["role"] = "petugas"

        response = client.get("/api/v1/laporan-bulanan/pdf?bulan=1&tahun=2026")
        assert response.status_code == 403

    with app.test_client() as client:
        with client.session_transaction() as session:
            session["user_id"] = "test-user-id"
            session["role"] = "admin"

        with patch("app.controllers.api_controller.ParkirLog.objects") as mock_objects:
            mock_objects.return_value.count.return_value = 999999
            response = client.get("/api/v1/laporan-bulanan/pdf?bulan=1&tahun=2026")

    assert response.status_code == 400
