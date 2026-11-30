# app/models/parkir_model.py

from datetime import datetime, timedelta, timezone
from werkzeug.security import check_password_hash
from bson import ObjectId
from zoneinfo import ZoneInfo

from app.models.db_models import User, ParkirLog, Mahasiswa


class ParkirModel:

    TOTAL_SLOT = 250
    SCAN_COOLDOWN = 5  # detik

    # ============================
    # LOGIN
    # ============================
    @staticmethod
    def validate_login(username: str, password: str):
        if not username or not password:
            return None

        user = User.objects(username=username).first()
        if not user:
            return None

        if check_password_hash(user.password, password):
            return user

        return None

    # ============================
    # USER HELPERS
    # ============================
    @staticmethod
    def get_user_by_id(user_id: str):
        if not user_id:
            return None
        try:
            return User.objects(id=ObjectId(user_id)).first()
        except Exception:
            return None

    @staticmethod
    def get_all_users():
        return User.objects().order_by("username")

    @staticmethod
    def get_petugas():
        return User.objects(role="petugas").order_by("username")

    # ==================================================
    # VALIDASI QR (UNTUK MQTT)
    # ==================================================
    @staticmethod
    def validate_user(npm: str, nama: str) -> bool:
        """
        Validasi QR:
        - Cek NPM ke koleksi 'mahasiswa'
        - Cocokkan nama
        """
        npm = (npm or "").strip()
        nama = (nama or "").strip()

        if not npm or not npm.isdigit():
            print(f"[VALIDASI] ❌ NPM tidak valid: '{npm}'")
            return False

        try:
            mhs = Mahasiswa.objects(npm=npm).first()
        except Exception as e:
            print(f"[VALIDASI] ⚠️ Error query DB: {e}")
            return False

        if not mhs:
            print(f"[VALIDASI] ❌ NPM {npm} tidak terdaftar di mahasiswa")
            return False

        if hasattr(mhs, "aktif") and not mhs.aktif:
            print(f"[VALIDASI] ❌ NPM {npm} tidak aktif")
            return False

        nama_db = (getattr(mhs, "nama", "") or "").strip().lower()
        if nama_db != nama.lower():
            print(f"[VALIDASI] ❌ Nama tidak cocok")
            print(f"   DB : '{nama_db}'")
            print(f"   QR : '{nama.lower()}'")
            return False

        print(f"[VALIDASI] ✅ User VALID: {nama} ({npm})")
        return True

    # ==================================================
    # LOGIKA SCAN QR DARI ESP32
    # ==================================================
    @staticmethod
    def process_scan(nomor: str, npm: str, nama: str):
        npm = (npm or "").strip()
        nama = (nama or "-").strip()

        if not npm:
            return False, "NPM kosong", None

        now = datetime.utcnow()

        last_log = ParkirLog.objects(npm=npm).order_by("-waktu_masuk").first()

        # Anti double scan
        if last_log:
            last_time = last_log.waktu_keluar or last_log.waktu_masuk
            if last_time:
                delta = (now - last_time).total_seconds()
                if delta < ParkirModel.SCAN_COOLDOWN:
                    return (
                        False,
                        "SCAN_TOO_FAST",
                        ParkirModel.get_dashboard_stats(),
                    )

        # Scan pertama → MASUK
        if not last_log or last_log.status == "keluar":
            ParkirLog(
                nomor=nomor,
                npm=npm,
                nama=nama,
                waktu_masuk=now,
                status="masuk",
            ).save()

            stats = ParkirModel.get_dashboard_stats()
            return (True, "MASUK", {**stats, "durasi": "—"})

        # Scan kedua → KELUAR
        last_log.waktu_keluar = now
        last_log.status = "keluar"
        last_log.save()

        durasi_detik = int((now - last_log.waktu_masuk).total_seconds())
        jam = durasi_detik // 3600
        menit = (durasi_detik % 3600) // 60
        durasi_str = f"{jam}j {menit}m" if jam else f"{menit}m"

        stats = ParkirModel.get_dashboard_stats()

        return (
            True,
            "KELUAR",
            {
                **stats,
                "durasi": durasi_str,
                "durasi_detik": durasi_detik,
            },
        )

    # ==================================================
    # STATISTIK DASHBOARD
    # ==================================================
    @staticmethod
    def get_dashboard_stats():
        zona_wib = ZoneInfo("Asia/Jakarta")
        tanggal_sekarang = datetime.now(zona_wib).date()

        start_wib = datetime.combine(
            tanggal_sekarang, datetime.min.time(), tzinfo=zona_wib
        )
        end_wib = start_wib + timedelta(days=1)

        start_today = start_wib.astimezone(timezone.utc).replace(tzinfo=None)
        end_today = end_wib.astimezone(timezone.utc).replace(tzinfo=None)

        sedang_di_dalam = ParkirLog.objects(
            status="masuk", waktu_keluar__exists=False
        ).count()

        total_scan_hari_ini = ParkirLog.objects(
            waktu_masuk__gte=start_today, waktu_masuk__lt=end_today
        ).count()

        logs_today = ParkirLog.objects(
            waktu_keluar__gte=start_today, waktu_keluar__lt=end_today
        )

        total_detik = 0
        n = 0

        for log in logs_today:
            if log.waktu_masuk and log.waktu_keluar:
                delta = log.waktu_keluar - log.waktu_masuk
                durasi_detik = int(delta.total_seconds())
                if durasi_detik >= 0:
                    total_detik += durasi_detik
                    n += 1

        avg_detik = total_detik // n if n else 0
        jam = avg_detik // 3600
        menit = (avg_detik % 3600) // 60
        rata_rata_str = f"{jam}j {menit}m" if n else "—"

        return {
            "sedang_di_dalam": sedang_di_dalam,
            "total_scan_hari_ini": total_scan_hari_ini,
            "rata_rata_str": rata_rata_str,
            "avg_detik": avg_detik,
        }


# ==================================================
# OPSIONAL: SIMPAN RAW DATA QR (AUDIT / DEBUG)
# ==================================================
class ParkirQR:
    def __init__(self, db):
        self.collection = db.parkir_qr

    def simpan(self, data: dict):
        data["waktu"] = datetime.now()
        self.collection.insert_one(data)
