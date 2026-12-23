import sys, os
from datetime import timedelta
from unittest.mock import MagicMock, patch

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from werkzeug.security import generate_password_hash

from app.models.db_models import tanggal_wib_ke_utc, utc_ke_wib, utc_now_naive
from app.models.parkir_model import ParkirModel


# ============================================================
# validate_login
# ============================================================
def test_validate_login_success():
    user = MagicMock()
    user.password = generate_password_hash("rahasia123")

    with patch("app.models.parkir_model.User.objects") as mock_objects:
        mock_objects.return_value.first.return_value = user
        assert ParkirModel.validate_login("andi", "rahasia123") is user


def test_validate_login_wrong_password():
    user = MagicMock()
    user.password = generate_password_hash("rahasia123")

    with patch("app.models.parkir_model.User.objects") as mock_objects:
        mock_objects.return_value.first.return_value = user
        assert ParkirModel.validate_login("andi", "salah") is None


def test_validate_login_no_user():
    with patch("app.models.parkir_model.User.objects") as mock_objects:
        mock_objects.return_value.first.return_value = None
        assert ParkirModel.validate_login("ghost", "apapun") is None


# ============================================================
# validate_user
# ============================================================
def test_validate_user_rejects_short_npm():
    mhs = MagicMock()
    mhs.aktif = True
    mhs.nama = "Budi"

    with patch("app.models.parkir_model.Mahasiswa.objects") as mock_objects:
        mock_objects.return_value.first.return_value = mhs
        assert ParkirModel.validate_user("12345", "Budi") is False


def test_validate_user_accepts_matching_user():
    mhs = MagicMock()
    mhs.aktif = True
    mhs.nama = "Budi Santoso"

    with patch("app.models.parkir_model.Mahasiswa.objects") as mock_objects:
        mock_objects.return_value.first.return_value = mhs
        assert ParkirModel.validate_user("714240001", "budi santoso") is True


def test_validate_user_rejects_name_mismatch():
    mhs = MagicMock()
    mhs.aktif = True
    mhs.nama = "Budi Santoso"

    with patch("app.models.parkir_model.Mahasiswa.objects") as mock_objects:
        mock_objects.return_value.first.return_value = mhs
        assert ParkirModel.validate_user("714240001", "Orang Lain") is False


# ============================================================
# process_scan: kapasitas penuh
# ============================================================
def test_process_scan_full_capacity():
    stats = {
        "sedang_di_dalam": 250,
        "total_scan_hari_ini": 250,
        "masuk_hari_ini": 250,
        "keluar_hari_ini": 0,
        "rata_rata_str": "—",
        "avg_detik": 0,
    }

    with patch("app.models.parkir_model.ParkirLog") as MockLog, patch.object(
        ParkirModel, "get_dashboard_stats", return_value=dict(stats)
    ), patch.object(ParkirModel, "_total_slot", return_value=250):
        MockLog.objects.return_value.order_by.return_value.first.return_value = None

        ok, aksi, result = ParkirModel.process_scan(" B123 ", "714240001", "Uji")

    assert ok is False
    assert aksi == "PARKIR_PENUH"
    assert result["sedang_di_dalam"] == 250
    MockLog.assert_not_called() or MockLog.return_value.save.assert_not_called()


# ============================================================
# process_scan: sesi lintas hari membuka MASUK baru
# ============================================================
def test_process_scan_cross_day_opens_new_entry():
    # Tanggal WIB kemarin (tidak bergantung jam berapa test dijalankan).
    wib_sekarang = utc_ke_wib(utc_now_naive())
    kemarin = tanggal_wib_ke_utc(wib_sekarang.date() - timedelta(days=1)) + timedelta(
        hours=10
    )

    log_lama = MagicMock()
    log_lama.waktu_masuk = kemarin
    log_lama.waktu_keluar = None
    log_lama.status = "masuk"

    stats = {
        "sedang_di_dalam": 0,
        "total_scan_hari_ini": 1,
        "masuk_hari_ini": 1,
        "keluar_hari_ini": 0,
        "rata_rata_str": "—",
        "avg_detik": 0,
    }

    with patch("app.models.parkir_model.ParkirLog") as MockLog, patch.object(
        ParkirModel, "get_dashboard_stats", return_value=dict(stats)
    ):
        MockLog.objects.return_value.order_by.return_value.first.return_value = log_lama

        ok, aksi, _result = ParkirModel.process_scan(
            "B123", "714240001", "Uji Lintas Hari"
        )

    assert ok is True
    assert aksi == "MASUK"
    assert log_lama.status == "keluar"
    assert log_lama.waktu_keluar is not None


# ============================================================
# get_dashboard_stats: struktur dict
# ============================================================
def test_get_dashboard_stats_structure():
    with patch("app.models.parkir_model.ParkirLog.objects") as mock_objects:
        qs = mock_objects.return_value
        qs.count.return_value = 0
        qs.__iter__.return_value = iter([])

        stats = ParkirModel.get_dashboard_stats()

    for key in (
        "sedang_di_dalam",
        "total_scan_hari_ini",
        "masuk_hari_ini",
        "keluar_hari_ini",
        "rata_rata_str",
        "avg_detik",
    ):
        assert key in stats
