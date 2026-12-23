# app/models/parkir_model.py

import logging
import re
import threading
from datetime import datetime, timedelta, timezone

from flask import current_app
from werkzeug.security import check_password_hash
from bson import ObjectId
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

from mongoengine.queryset.visitor import Q

from app.config import Config
from app.models.db_models import (
    User,
    ParkirLog,
    Mahasiswa,
    utc_now_naive,
    utc_ke_wib,
    normalisasi_kode_jurusan,
    tanggal_wib_ke_utc,
)


class ParkirModel:

    TOTAL_SLOT = 250
    SCAN_COOLDOWN = 5  # detik

    # Hasil validasi terstruktur agar caller bisa membedakan error DB vs QR invalid.
    VALID_OK = "OK"
    VALID_NOT_FOUND = "NOT_FOUND"
    VALID_INACTIVE = "INACTIVE"
    VALID_NAME_MISMATCH = "NAME_MISMATCH"
    VALID_DB_ERROR = "DB_ERROR"
    VALID_INVALID_INPUT = "INVALID_INPUT"

    # Status respons/aksi yang dipakai MQTT/firmware.
    STATUS_SERVER_ERROR = "SERVER_ERROR"
    STATUS_DUPLICATE_QR = "DUPLICATE_QR"
    STATUS_SCAN_TOO_FAST = "SCAN_TOO_FAST"
    STATUS_PARKIR_PENUH = "PARKIR_PENUH"
    STATUS_INVALID = "INVALID"
    STATUS_VALID = "VALID"

    # Lock per NPM: panggilan process_scan() konkuren untuk NPM yang sama
    # diserialkan agar tidak tercipta dua log status="masuk".
    _npm_locks = {}
    _npm_locks_guard = threading.Lock()

    @classmethod
    def _lock_untuk_npm(cls, npm):
        with cls._npm_locks_guard:
            lock = cls._npm_locks.get(npm)
            if lock is None:
                lock = threading.Lock()
                cls._npm_locks[npm] = lock
            return lock

    @staticmethod
    def _total_slot():
        try:
            value = current_app.config.get("TOTAL_SLOT")
        except Exception:
            value = None
        return int(value) if value is not None else int(Config.TOTAL_SLOT)

    @staticmethod
    def _scan_cooldown():
        try:
            value = current_app.config.get("SCAN_COOLDOWN")
        except Exception:
            value = None
        return int(value) if value is not None else int(Config.SCAN_COOLDOWN)

    @staticmethod
    def _batas_hari_wib_utc(tanggal):
        """Konversi satu tanggal WIB menjadi rentang UTC-naive [awal, akhir)."""
        start_today = tanggal_wib_ke_utc(tanggal)
        end_today = tanggal_wib_ke_utc(tanggal + timedelta(days=1))
        return (start_today, end_today)

    @staticmethod
    def _tanggal_wib_dari_utc_naive(waktu_utc):
        """Ambil tanggal WIB dari datetime UTC-naive yang disimpan MongoDB."""
        waktu_wib = utc_ke_wib(waktu_utc)
        return waktu_wib.date() if waktu_wib else None

    @staticmethod
    def _tutup_sesi_lintas_hari(last_log, now):
        """Tutup sesi `masuk` lama bila waktu masuknya bukan hari WIB saat ini.

        Sesi lama ditandai keluar tepat pada batas akhir hari WIB saat sesi
        tersebut dimulai. Dengan begitu scan berikutnya membuka sesi MASUK baru
        dan tidak salah tercatat sebagai KELUAR dengan durasi lintas hari.
        """
        if not last_log or last_log.status != "masuk":
            return False

        tanggal_masuk_wib = ParkirModel._tanggal_wib_dari_utc_naive(last_log.waktu_masuk)
        tanggal_sekarang_wib = ParkirModel._tanggal_wib_dari_utc_naive(now)
        if not tanggal_masuk_wib or tanggal_masuk_wib == tanggal_sekarang_wib:
            return False

        _, akhir_hari_masuk = ParkirModel._batas_hari_wib_utc(tanggal_masuk_wib)
        last_log.waktu_keluar = akhir_hari_masuk
        last_log.status = "keluar"
        last_log.save()
        return True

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
    def validate_user_detail(npm: str, nama: str):
        """Validasi QR. Return (ok, code, detail).

        - OK: valid
        - NOT_FOUND/INACTIVE/NAME_MISMATCH/INVALID_INPUT: ditolak bisnis (INVALID)
        - DB_ERROR: error database/infrastruktur (SERVER_ERROR, bukan INVALID)
        """
        npm = (npm or "").strip()
        nama = (nama or "").strip()

        if not npm or not re.fullmatch(r"\d{6,}", npm):
            logger.warning("[VALIDASI] NPM tidak valid: %r", npm)
            return False, ParkirModel.VALID_INVALID_INPUT, "invalid_npm"

        try:
            mhs = Mahasiswa.objects(npm=npm).first()
        except Exception:
            logger.exception("[VALIDASI] Error query DB untuk NPM %s", npm)
            return False, ParkirModel.VALID_DB_ERROR, "db_error"

        if not mhs:
            logger.warning("[VALIDASI] NPM %s tidak terdaftar", npm)
            return False, ParkirModel.VALID_NOT_FOUND, "not_found"

        if hasattr(mhs, "aktif") and not mhs.aktif:
            logger.warning("[VALIDASI] NPM %s tidak aktif", npm)
            return False, ParkirModel.VALID_INACTIVE, "inactive"

        nama_db = (getattr(mhs, "nama", "") or "").strip().lower()
        if nama_db != nama.lower():
            logger.warning(
                "[VALIDASI] Nama tidak cocok untuk NPM %s (DB=%r QR=%r)",
                npm,
                nama_db,
                nama.lower(),
            )
            return False, ParkirModel.VALID_NAME_MISMATCH, "name_mismatch"

        logger.info("[VALIDASI] User VALID: %s (%s)", nama, npm)
        return True, ParkirModel.VALID_OK, "ok"

    @staticmethod
    def validate_user(npm: str, nama: str) -> bool:
        """Kompatibilitas lama: True hanya bila validasi bisnis OK."""
        ok, _code, _detail = ParkirModel.validate_user_detail(npm, nama)
        return ok

    # ==================================================
    # LOGIKA SCAN QR DARI ESP32
    # ==================================================
    @staticmethod
    def process_scan(nomor: str, npm: str, nama: str, *, scan_id: str | None = None):
        npm = (npm or "").strip()
        nomor = normalisasi_kode_jurusan(nomor)
        nama = (nama or "-").strip()

        if not npm:
            return False, "INVALID", None

        # Serialkan scan untuk NPM yang sama agar panggilan konkuren
        # tidak membuat dua log aktif "masuk".
        with ParkirModel._lock_untuk_npm(npm):
            try:
                return ParkirModel._process_scan_locked(
                    nomor, npm, nama, scan_id=scan_id
                )
            except Exception:
                logger.exception("[PARKIR] DB error saat proses scan npm=%s", npm)
                return False, ParkirModel.STATUS_SERVER_ERROR, None

    @staticmethod
    def _process_scan_locked(nomor: str, npm: str, nama: str, *, scan_id: str | None = None):
        now = utc_now_naive()

        last_log = ParkirLog.objects(npm=npm).order_by("-waktu_masuk").first()

        # Sesi masuk dari hari WIB sebelumnya otomatis ditutup lebih dulu,
        # sehingga scan hari ini membuka sesi MASUK baru, bukan KELUAR.
        sesi_lama_ditutup = ParkirModel._tutup_sesi_lintas_hari(last_log, now)
        if sesi_lama_ditutup:
            last_log = ParkirLog.objects(npm=npm).order_by("-waktu_masuk").first()

        # Anti double scan untuk payload/scan legacy TANPA scan_id.
        # Jika scan_id ada, event sudah di-dedup oleh layer MQTT (idempotensi
        # event) sehingga scan baru yang sah (mis. keluar setelah masuk) tetap
        # diproses walau payload QR sama.
        if last_log and not scan_id:
            last_time = last_log.waktu_keluar or last_log.waktu_masuk
            if last_time:
                delta = (now - last_time).total_seconds()
                if delta < ParkirModel._scan_cooldown():
                    return (
                        False,
                        ParkirModel.STATUS_SCAN_TOO_FAST,
                        ParkirModel.get_dashboard_stats(),
                    )

        # Scan pertama -> MASUK (hanya bila kapasitas belum penuh)
        if not last_log or last_log.status == "keluar":
            stats = ParkirModel.get_dashboard_stats()
            if stats["sedang_di_dalam"] >= ParkirModel._total_slot():
                return (False, ParkirModel.STATUS_PARKIR_PENUH, stats)

            ParkirLog(
                nomor=nomor,
                npm=npm,
                nama=nama,
                waktu_masuk=now,
                status="masuk",
            ).save()

            stats = ParkirModel.get_dashboard_stats()
            return (True, "MASUK", {**stats, "durasi": "-"})

        # Scan kedua -> KELUAR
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

        start_today = tanggal_wib_ke_utc(tanggal_sekarang)
        end_today = tanggal_wib_ke_utc(tanggal_sekarang + timedelta(days=1))

        # Sesi aktif hanya yang dimulai pada hari WIB berjalan dan belum keluar.
        # Query mencakup dokumen tanpa field waktu_keluar maupun bernilai None.
        sedang_di_dalam = ParkirLog.objects(
            Q(status="masuk")
            & (Q(waktu_keluar__exists=False) | Q(waktu_keluar=None))
            & Q(waktu_masuk__gte=start_today, waktu_masuk__lt=end_today)
        ).count()

        total_scan_hari_ini = ParkirLog.objects(
            waktu_masuk__gte=start_today, waktu_masuk__lt=end_today
        ).count()

        masuk_hari_ini = ParkirLog.objects(
            status="masuk",
            waktu_masuk__gte=start_today,
            waktu_masuk__lt=end_today,
        ).count()

        keluar_hari_ini = ParkirLog.objects(
            status="keluar",
            waktu_keluar__gte=start_today,
            waktu_keluar__lt=end_today,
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
            "masuk_hari_ini": masuk_hari_ini,
            "keluar_hari_ini": keluar_hari_ini,
            "rata_rata_str": rata_rata_str,
            "avg_detik": avg_detik,
        }
