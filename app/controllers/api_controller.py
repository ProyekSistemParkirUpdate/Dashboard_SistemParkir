from flask import Blueprint, jsonify, session, request, Response, current_app, send_file
import csv
import io
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

from calendar import monthrange
from xml.sax.saxutils import escape

from functools import wraps
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from mongoengine.queryset.visitor import Q


from app.models.parkir_model import ParkirModel
from app.models.db_models import (
    Jurusan,
    ParkirLog,
    format_label_jurusan,
    get_jurusan_map,
    normalisasi_kode_jurusan,
    tanggal_wib_ke_utc,
    utc_ke_wib,
)

api_bp = Blueprint("api", __name__, url_prefix="/api/v1")


# Zona waktu aplikasi (alias kompatibilitas; helper bersama ada di db_models)
ZONA_WIB = ZoneInfo("Asia/Jakarta")
KAPASITAS_PARKIR = 250

# Batas aman baris PDF bulanan agar dokumen tidak dibuat dari seluruh koleksi.
MAKS_BARIS_PDF = 5000


def _agregasi_harian(field_waktu, start_datetime, end_datetime):
    """Hitung jumlah per tanggal WIB via pipeline agregasi MongoDB.

    $dateToString dengan timezone +07:00 mengelompokkan tanggal di server,
    sehingga Python tidak lagi memuat seluruh log untuk di-bucket manual.
    """
    pipeline = [
        {
            "$match": {
                field_waktu: {
                    "$gte": start_datetime,
                    "$lt": end_datetime,
                }
            }
        },
        {
            "$group": {
                "_id": {
                    "$dateToString": {
                        "format": "%Y-%m-%d",
                        "date": f"${field_waktu}",
                        "timezone": "+07:00",
                    }
                },
                "jumlah": {"$sum": 1},
            }
        },
    ]
    collection = ParkirLog._get_collection()
    return {row["_id"]: row["jumlah"] for row in collection.aggregate(pipeline)}


def _agregasi_per_jam(field_waktu, start_datetime, end_datetime):
    """Hitung jumlah per jam WIB (0-23) via pipeline agregasi MongoDB."""
    pipeline = [
        {
            "$match": {
                field_waktu: {
                    "$gte": start_datetime,
                    "$lt": end_datetime,
                }
            }
        },
        {
            "$group": {
                "_id": {
                    "$hour": {
                        "date": f"${field_waktu}",
                        "timezone": "+07:00",
                    }
                },
                "jumlah": {"$sum": 1},
            }
        },
    ]
    collection = ParkirLog._get_collection()
    hasil = [0] * 24
    for row in collection.aggregate(pipeline):
        jam = row["_id"]
        if isinstance(jam, int) and 0 <= jam < 24:
            hasil[jam] = row["jumlah"]
    return hasil


def _kapasitas_parkir():
    """Kapasitas dari current_app.config (fallback konstanta modul)."""
    try:
        value = current_app.config.get("TOTAL_SLOT")
    except Exception:
        value = None
    return int(value) if value is not None else KAPASITAS_PARKIR


def _parse_tanggal_ketat(param):
    """Parse YYYY-MM-DD secara ketat; None bila tidak persis format itu.

    datetime.strptime menerima '2026-1-5', jadi wajibkan hasil isoformat()
    sama persis dengan parameter asli.
    """
    if param is None:
        return None
    param = str(param).strip()
    if not param:
        return None
    try:
        tanggal = datetime.strptime(param, "%Y-%m-%d").date()
    except ValueError:
        return None
    return tanggal if tanggal.isoformat() == param else None


def _rentang_tanggal_utc(start_param, end_param, maks_hari=31):
    """Validasi rentang tanggal; kembalikan pesan error atau (None, rentang)."""
    if not start_param or not end_param:
        return "Tanggal mulai dan tanggal akhir harus diisi.", None
    start_date = _parse_tanggal_ketat(start_param)
    end_date = _parse_tanggal_ketat(end_param)
    if start_date is None or end_date is None:
        return "Format tanggal harus YYYY-MM-DD.", None
    if start_date > end_date:
        return "Tanggal mulai tidak boleh melebihi tanggal akhir.", None
    if (end_date - start_date).days + 1 > maks_hari:
        return "Rentang tanggal maksimal 31 hari.", None
    return None, (
        start_date,
        end_date,
        tanggal_wib_ke_utc(start_date),
        tanggal_wib_ke_utc(end_date + timedelta(days=1)),
    )


def format_durasi(log):
    """Format durasi seragam untuk JSON, CSV, dan PDF."""
    if not (log.waktu_masuk and log.waktu_keluar):
        return "-"
    total_detik = max(0, int((log.waktu_keluar - log.waktu_masuk).total_seconds()))
    jam = total_detik // 3600
    menit = (total_detik % 3600) // 60
    return f"{jam}j {menit}m" if jam else f"{menit}m"


def serialisasi_log(log, jurusan_map=None):
    """Serialisasi satu ParkirLog secara seragam untuk semua endpoint JSON.

    Field `nomor` dipertahankan untuk kompatibilitas (berisi kode jurusan mentah
    yang sudah dinormalisasi string). Field utama baru: `kode_jurusan` dan
    `nama_jurusan` (fallback aman bila kode belum terdaftar).
    """
    kode_jurusan = normalisasi_kode_jurusan(getattr(log, "nomor", ""))
    if jurusan_map is None:
        jurusan_map = get_jurusan_map([kode_jurusan]) if kode_jurusan else {}
    nama_jurusan = format_label_jurusan(kode_jurusan, (jurusan_map or {}).get(kode_jurusan))

    return {
        "id": str(log.id),
        "nomor": kode_jurusan,
        "kode_jurusan": kode_jurusan,
        "nama_jurusan": nama_jurusan,
        "npm": log.npm,
        "nama": log.nama,
        "waktu_masuk": utc_ke_wib(log.waktu_masuk).isoformat()
        if log.waktu_masuk
        else None,
        "waktu_keluar": utc_ke_wib(log.waktu_keluar).isoformat()
        if log.waktu_keluar
        else None,
        "status": log.status,
        "durasi": format_durasi(log),
    }


KODE_BELUM_TERDAFTAR = "__unregistered__"


def _opsi_jurusan_api():
    """Opsi dropdown jurusan aktif + opsi 'Belum Terdaftar'."""
    daftar = []
    for j in Jurusan.objects(is_active=True).order_by("kode_jurusan"):
        kode = normalisasi_kode_jurusan(j.kode_jurusan)
        if kode:
            daftar.append(
                {
                    "kode_jurusan": kode,
                    "nama_jurusan": (j.nama_jurusan or "").strip(),
                    "jenjang": (j.jenjang or "").strip(),
                }
            )
    daftar.append(
        {
            "kode_jurusan": KODE_BELUM_TERDAFTAR,
            "nama_jurusan": "Belum Terdaftar",
            "jenjang": "",
        }
    )
    return daftar


def _kode_terdaftar_set():
    return {
        normalisasi_kode_jurusan(j.kode_jurusan)
        for j in Jurusan.objects().only("kode_jurusan")
        if normalisasi_kode_jurusan(j.kode_jurusan)
    }


def _filter_kode_jurusan(query, kode_param, nomor_legacy=None):
    """Terapkan filter kode jurusan (termasuk sentinel 'Belum Terdaftar')."""
    kode = normalisasi_kode_jurusan(kode_param or nomor_legacy or "")
    if not kode:
        return query, ""
    if kode == KODE_BELUM_TERDAFTAR:
        terdaftar = _kode_terdaftar_set()
        if terdaftar:
            query &= ~Q(nomor__in=sorted(terdaftar))
        return query, kode
    query &= Q(nomor=kode)
    return query, kode


def api_login_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return (
                jsonify(
                    {"success": False, "message": "Silakan login terlebih dahulu."}
                ),
                401,
            )

        return func(*args, **kwargs)

    return wrapper


def role_required(*roles):
    """
    Membatasi akses endpoint hanya untuk role tertentu.
    Membaca session["role"] yang harus di-set saat login.
    """

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Silakan login terlebih dahulu.",
                        }
                    ),
                    401,
                )
            user_role = session.get("role")
            if user_role not in roles:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Akses ditolak. Role Anda tidak memiliki izin.",
                        }
                    ),
                    403,
                )
            return func(*args, **kwargs)

        return wrapper

    return decorator


@api_bp.route("/dashboard/summary", methods=["GET"])
@api_login_required
def dashboard_summary():
    try:
        stats = ParkirModel.get_dashboard_stats()

        sedang_di_dalam = int(stats.get("sedang_di_dalam", 0))
        kapasitas = _kapasitas_parkir()
        slot_tersisa = max(0, kapasitas - sedang_di_dalam)

        return (
            jsonify(
                {
                    "success": True,
                    "data": {
                        "sedang_di_dalam": sedang_di_dalam,
                        "kapasitas": kapasitas,
                        "slot_tersisa": slot_tersisa,
                        "total_scan_hari_ini": stats["total_scan_hari_ini"],
                        "rata_rata_str": stats["rata_rata_str"],
                        "avg_detik": stats["avg_detik"],
                    },
                }
            ),
            200,
        )

    except Exception:
        current_app.logger.exception("Gagal mengambil ringkasan dashboard")
        return (
            jsonify(
                {"success": False, "message": "Gagal mengambil ringkasan dashboard."}
            ),
            500,
        )


@api_bp.route("/dashboard/latest", methods=["GET"])
@api_login_required
def dashboard_latest():
    try:
        limit_param = request.args.get("limit", "10")

        try:
            limit = int(limit_param)
        except (TypeError, ValueError):
            return (
                jsonify(
                    {"success": False, "message": "Parameter limit harus berupa angka."}
                ),
                400,
            )

        if limit < 1 or limit > 100:
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "Parameter limit harus antara 1 dan 100.",
                    }
                ),
                400,
            )

        logs = list(ParkirLog.objects.order_by("-waktu_masuk").limit(limit))
        jurusan_map = get_jurusan_map([getattr(log, "nomor", "") for log in logs])

        data = [serialisasi_log(log, jurusan_map) for log in logs]

        return jsonify({"success": True, "count": len(data), "data": data}), 200

    except Exception:
        current_app.logger.exception("Gagal mengambil data parkir terbaru")
        return (
            jsonify(
                {"success": False, "message": "Gagal mengambil data parkir terbaru."}
            ),
            500,
        )


@api_bp.route("/dashboard/chart", methods=["GET"])
@api_login_required
def dashboard_chart():
    try:
        # Ambil parameter tanggal
        start_param = request.args.get("start_date")
        end_param = request.args.get("end_date")

        # Jika tanggal tidak dipilih, gunakan N hari terakhir berdasarkan tanggal WIB
        if not start_param and not end_param:
            days_param = request.args.get("days", "7")

            try:
                days = int(days_param)
            except (TypeError, ValueError):
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Parameter days harus berupa angka.",
                        }
                    ),
                    400,
                )

            if days < 1 or days > 31:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Parameter days harus antara 1 dan 31.",
                        }
                    ),
                    400,
                )

            # ✅ Tanggal "hari ini" berdasarkan WIB, bukan UTC
            end_date = datetime.now(ZONA_WIB).date()
            start_date = end_date - timedelta(days=days - 1)

        # Jika tanggal dipilih pengguna
        elif start_param and end_param:
            error, rentang = _rentang_tanggal_utc(start_param, end_param)
            if error:
                return jsonify({"success": False, "message": error}), 400

            start_date, end_date = rentang[0], rentang[1]
            days = (end_date - start_date).days + 1

        else:
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "Tanggal mulai dan tanggal akhir harus diisi.",
                    }
                ),
                400,
            )

        # ✅ Konversi batas WIB → UTC naive (konsisten dengan hourly & export)
        start_datetime = tanggal_wib_ke_utc(start_date)
        end_datetime = tanggal_wib_ke_utc(end_date + timedelta(days=1))

        # Siapkan data harian
        daily_stats = {}

        for i in range(days):
            date = start_date + timedelta(days=i)
            daily_stats[date.isoformat()] = {
                "tanggal": date.isoformat(),
                "masuk": 0,
                "keluar": 0,
            }

        # Agregasi di MongoDB: bucket tanggal WIB (+07:00) dihitung server.
        for tanggal, jumlah in _agregasi_harian(
            "waktu_masuk", start_datetime, end_datetime
        ).items():
            if tanggal in daily_stats:
                daily_stats[tanggal]["masuk"] = jumlah

        for tanggal, jumlah in _agregasi_harian(
            "waktu_keluar", start_datetime, end_datetime
        ).items():
            if tanggal in daily_stats:
                daily_stats[tanggal]["keluar"] = jumlah

        return (
            jsonify(
                {
                    "success": True,
                    "days": days,
                    "start_date": start_date.isoformat(),
                    "end_date": end_date.isoformat(),
                    "timezone": "Asia/Jakarta",
                    "data": list(daily_stats.values()),
                }
            ),
            200,
        )

    except Exception:
        current_app.logger.exception("Gagal mengambil statistik grafik parkir")
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Gagal mengambil statistik grafik parkir.",
                }
            ),
            500,
        )


@api_bp.route("/jurusan/options", methods=["GET"])
@api_login_required
def jurusan_options():
    """Daftar jurusan aktif + opsi 'Belum Terdaftar' untuk dropdown filter."""
    return jsonify({"success": True, "data": _opsi_jurusan_api()}), 200


@api_bp.route("/riwayat", methods=["GET"])
@api_login_required
def riwayat_parkir():
    try:
        # ================= PARAMETER PAGINATION =================
        page_param = request.args.get("page", "1")
        per_page_param = request.args.get("per_page", "10")

        try:
            page = int(page_param)
            per_page = int(per_page_param)
        except (TypeError, ValueError):
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "Parameter page dan per_page harus berupa angka.",
                    }
                ),
                400,
            )

        if page < 1:
            return (
                jsonify({"success": False, "message": "Parameter page minimal 1."}),
                400,
            )

        if per_page < 1 or per_page > 100:
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "Parameter per_page harus antara 1 dan 100.",
                    }
                ),
                400,
            )

        # ================= PARAMETER SORT =================
        sort_param = request.args.get("sort", "waktu_masuk").strip().lower()
        order_param = request.args.get("order", "desc").strip().lower()

        if sort_param not in ["waktu_masuk", "waktu_keluar", "nomor", "kode_jurusan", "npm", "nama"]:
            return (
                jsonify(
                    {
                        "success": False,
                        "message": (
                            "Parameter sort harus salah satu: waktu_masuk, "
                            "waktu_keluar, nomor, kode_jurusan, npm, nama."
                        ),
                    }
                ),
                400,
            )

        if order_param not in ["asc", "desc"]:
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "Parameter order harus asc atau desc.",
                    }
                ),
                400,
            )

        sort_field_db = "nomor" if sort_param == "kode_jurusan" else sort_param
        order_by_field = sort_field_db if order_param == "asc" else f"-{sort_field_db}"

        # ================= PARAMETER FILTER =================
        start_param = request.args.get("start_date")
        end_param = request.args.get("end_date")
        status = request.args.get("status", "").strip().lower()
        npm = request.args.get("npm", "").strip()
        nomor = request.args.get("nomor", "").strip()
        kode_jurusan_param = request.args.get("kode_jurusan", "").strip()

        query = Q()

        # Filter tanggal (input WIB → batas UTC)
        if start_param or end_param:
            if not start_param or not end_param:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Tanggal mulai dan tanggal akhir harus diisi.",
                        }
                    ),
                    400,
                )

            error, rentang = _rentang_tanggal_utc(start_param, end_param)
            if error:
                return jsonify({"success": False, "message": error}), 400

            # Konversi batas WIB ke UTC — konsisten dengan endpoint export
            _, _, start_datetime, end_datetime = rentang

            query &= Q(
                waktu_masuk__gte=start_datetime, waktu_masuk__lt=end_datetime
            ) | Q(waktu_keluar__gte=start_datetime, waktu_keluar__lt=end_datetime)

        # Filter status
        if status:
            if status not in ["masuk", "keluar"]:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Status hanya boleh masuk atau keluar.",
                        }
                    ),
                    400,
                )

            query &= Q(status=status)

        # Filter NPM
        if npm:
            query &= Q(npm=npm)

        # Filter kode jurusan (segmen-1 QR). Mendukung kode spesifik dan
        # sentinel 'Belum Terdaftar'; parameter `nomor` tetap diterima untuk
        # kompatibilitas klien lama.
        query, _kode_filter = _filter_kode_jurusan(query, kode_jurusan_param, nomor)

        # ================= QUERY DATABASE =================
        logs = ParkirLog.objects(query).order_by(order_by_field)

        total_data = logs.count()
        total_pages = max(1, (total_data + per_page - 1) // per_page)

        # ================= PAGINATION =================
        data_logs = list(logs.skip((page - 1) * per_page).limit(per_page))
        jurusan_map = get_jurusan_map([getattr(log, "nomor", "") for log in data_logs])

        data = [serialisasi_log(log, jurusan_map) for log in data_logs]

        # ================= RESPONSE =================
        return (
            jsonify(
                {
                    "success": True,
                    "message": "Data riwayat parkir berhasil diambil.",
                    "pagination": {
                        "page": page,
                        "per_page": per_page,
                        "total_data": total_data,
                        "total_pages": total_pages,
                    },
                    "sort": {
                        "sort": sort_param,
                        "order": order_param,
                    },
                    "filters": {
                        "start_date": start_param,
                        "end_date": end_param,
                        "status": status or None,
                        "npm": npm or None,
                        "nomor": nomor or None,
                        "kode_jurusan": _kode_filter or None,
                    },
                    "data": data,
                }
            ),
            200,
        )

    except Exception:
        current_app.logger.exception("Gagal mengambil data riwayat parkir")
        return (
            jsonify(
                {"success": False, "message": "Gagal mengambil data riwayat parkir."}
            ),
            500,
        )


@api_bp.route("/riwayat/export", methods=["GET"])
@api_login_required
@role_required("admin", "petugas")
def export_riwayat_parkir():
    try:
        # ================= PARAMETER FILTER =================
        start_param = request.args.get("start_date", "").strip()
        end_param = request.args.get("end_date", "").strip()
        status = request.args.get("status", "").strip().lower()
        npm = request.args.get("npm", "").strip()
        nomor_filter = request.args.get("nomor", "").strip()
        kode_jurusan_param = request.args.get("kode_jurusan", "").strip()

        query = Q()

        # ================= FILTER TANGGAL (WAJIB) =================
        # Tanpa rentang tanggal, ekspor ditolak agar tidak memuat seluruh
        # database sekaligus. Rentang dibatasi helper (maksimal 31 hari).
        error, rentang = _rentang_tanggal_utc(start_param, end_param)
        if error:
            return jsonify({"success": False, "message": error}), 400

        _, _, start_datetime, end_datetime = rentang

        query &= Q(
            waktu_masuk__gte=start_datetime, waktu_masuk__lt=end_datetime
        ) | Q(waktu_keluar__gte=start_datetime, waktu_keluar__lt=end_datetime)

        # ================= FILTER STATUS =================
        if status:
            if status not in ["masuk", "keluar"]:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Status hanya boleh masuk atau keluar.",
                        }
                    ),
                    400,
                )

            query &= Q(status=status)

        # ================= FILTER NPM =================
        if npm:
            query &= Q(npm=npm)

        # ================= FILTER KODE JURUSAN =================
        query, _kode_filter = _filter_kode_jurusan(query, kode_jurusan_param, nomor_filter)

        # ================= AMBIL DATA (cursor, bukan list di RAM) =================
        logs = ParkirLog.objects(query).order_by("-waktu_masuk")
        jurusan_map = get_jurusan_map([getattr(log, "nomor", "") for log in logs])

        def aman_csv(value):
            value = "" if value is None else str(value)

            # Mencegah formula injection pada aplikasi spreadsheet
            if value.startswith(("=", "+", "-", "@", "\t", "\r")):
                value = "'" + value

            return value

        def generate_csv():
            # UTF-8 BOM agar karakter Indonesia terbaca di Excel.
            output = io.StringIO()
            writer = csv.writer(output)

            writer.writerow(
                [
                    "No",
                    "Kode Jurusan",
                    "Nama Jurusan",
                    "NPM",
                    "Nama",
                    "Waktu Masuk",
                    "Waktu Keluar",
                    "Status",
                    "Durasi",
                ]
            )
            yield "\ufeff" + output.getvalue()
            output.seek(0)
            output.truncate(0)

            # Variabel loop sengaja diberi nama nomor_urut agar tidak menimpa nomor_filter
            for nomor_urut, log in enumerate(logs, start=1):
                kode = normalisasi_kode_jurusan(getattr(log, "nomor", ""))
                nama_jurusan = format_label_jurusan(kode, jurusan_map.get(kode))
                writer.writerow(
                    [
                        nomor_urut,
                        aman_csv(kode),
                        aman_csv(nama_jurusan),
                        aman_csv(log.npm),
                        aman_csv(log.nama),
                        (
                            utc_ke_wib(log.waktu_masuk).strftime("%Y-%m-%d %H:%M:%S")
                            if log.waktu_masuk
                            else ""
                        ),
                        (
                            utc_ke_wib(log.waktu_keluar).strftime("%Y-%m-%d %H:%M:%S")
                            if log.waktu_keluar
                            else ""
                        ),
                        aman_csv(log.status),
                        format_durasi(log),
                    ]
                )
                yield output.getvalue()
                output.seek(0)
                output.truncate(0)

            output.close()

        # ================= RESPONSE DOWNLOAD (streaming) =================
        return Response(
            generate_csv(),
            mimetype="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": "attachment; filename=laporan_riwayat_parkir.csv"
            },
        )

    except Exception:
        current_app.logger.exception("Gagal mengekspor laporan riwayat parkir")
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Gagal mengekspor laporan riwayat parkir.",
                }
            ),
            500,
        )


@api_bp.route("/dashboard/hourly", methods=["GET"])
@api_login_required
def dashboard_hourly():
    try:
        date_param = request.args.get("date", "").strip()

        if date_param:
            selected_date = _parse_tanggal_ketat(date_param)
            if selected_date is None:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Format tanggal harus YYYY-MM-DD.",
                        }
                    ),
                    400,
                )
        else:
            selected_date = datetime.now(ZONA_WIB).date()

        # Batas hari WIB
        start_wib = datetime.combine(
            selected_date, datetime.min.time(), tzinfo=ZONA_WIB
        )
        end_wib = start_wib + timedelta(days=1)

        # Konversi batas WIB menjadi UTC
        start_utc = start_wib.astimezone(timezone.utc).replace(tzinfo=None)
        end_utc = end_wib.astimezone(timezone.utc).replace(tzinfo=None)

        labels = [f"{jam:02d}:00" for jam in range(24)]

        # Agregasi di MongoDB: bucket jam WIB (+07:00) dihitung server.
        masuk = _agregasi_per_jam("waktu_masuk", start_utc, end_utc)
        keluar = _agregasi_per_jam("waktu_keluar", start_utc, end_utc)

        return (
            jsonify(
                {
                    "success": True,
                    "date": selected_date.isoformat(),
                    "timezone": "Asia/Jakarta",
                    "total_masuk": sum(masuk),
                    "total_keluar": sum(keluar),
                    "labels": labels,
                    "masuk": masuk,
                    "keluar": keluar,
                }
            ),
            200,
        )

    except Exception:
        current_app.logger.exception("Gagal mengambil data parkir per jam")
        return (
            jsonify(
                {"success": False, "message": "Gagal mengambil data parkir per jam."}
            ),
            500,
        )


@api_bp.route("/laporan-bulanan/pdf", methods=["GET"])
@api_login_required
@role_required("admin")
def laporan_bulanan_pdf():
    try:
        # ==========================================
        # 1. AMBIL PARAMETER BULAN DAN TAHUN
        # ==========================================
        bulan_param = request.args.get("bulan", "").strip()
        tahun_param = request.args.get("tahun", "").strip()

        try:
            bulan = int(bulan_param)
            tahun = int(tahun_param)
        except (TypeError, ValueError):
            return (
                jsonify(
                    {"success": False, "message": "Bulan dan tahun harus berupa angka."}
                ),
                400,
            )

        if bulan < 1 or bulan > 12:
            return (
                jsonify(
                    {"success": False, "message": "Bulan harus antara 1 sampai 12."}
                ),
                400,
            )

        if tahun < 2020 or tahun > 2100:
            return (
                jsonify({"success": False, "message": "Tahun laporan tidak valid."}),
                400,
            )

        # ==========================================
        # 2. TENTUKAN RENTANG TANGGAL WIB
        # ==========================================
        tanggal_awal = datetime(tahun, bulan, 1).date()
        hari_terakhir = monthrange(tahun, bulan)[1]
        tanggal_akhir = datetime(tahun, bulan, hari_terakhir).date()

        start_datetime = tanggal_wib_ke_utc(tanggal_awal)
        end_datetime = tanggal_wib_ke_utc(tanggal_akhir + timedelta(days=1))

        # ==========================================
        # 3. AMBIL DATA DARI MONGODB
        # ==========================================
        query = Q(waktu_masuk__gte=start_datetime, waktu_masuk__lt=end_datetime) | Q(
            waktu_keluar__gte=start_datetime, waktu_keluar__lt=end_datetime
        )

        # Batas aman: tolak pembuatan PDF bila baris melebihi MAKS_BARIS_PDF.
        total_semua = ParkirLog.objects(query).count()
        if total_semua > MAKS_BARIS_PDF:
            return (
                jsonify(
                    {
                        "success": False,
                        "message": (
                            f"Data periode ini melebihi batas {MAKS_BARIS_PDF} baris. "
                            "Persempit rentang tanggal."
                        ),
                    }
                ),
                400,
            )

        logs = ParkirLog.objects(query).order_by("-waktu_masuk").limit(MAKS_BARIS_PDF)
        data_logs = list(logs)
        jurusan_map = get_jurusan_map([getattr(log, "nomor", "") for log in data_logs])

        total_masuk = sum(
            1
            for log in data_logs
            if log.waktu_masuk and start_datetime <= log.waktu_masuk < end_datetime
        )

        total_keluar = sum(
            1
            for log in data_logs
            if log.waktu_keluar and start_datetime <= log.waktu_keluar < end_datetime
        )

        # ==========================================
        # 4. PERSIAPAN DOKUMEN PDF
        # ==========================================
        buffer = io.BytesIO()

        pdf = SimpleDocTemplate(
            buffer,
            pagesize=landscape(A4),
            rightMargin=15 * mm,
            leftMargin=15 * mm,
            topMargin=15 * mm,
            bottomMargin=15 * mm,
        )

        styles = getSampleStyleSheet()

        judul_style = ParagraphStyle(
            "JudulLaporan",
            parent=styles["Title"],
            fontSize=17,
            leading=22,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#1E3A5F"),
        )

        subjudul_style = ParagraphStyle(
            "SubJudulLaporan",
            parent=styles["Normal"],
            fontSize=10,
            alignment=TA_CENTER,
            textColor=colors.grey,
        )

        isi_style = ParagraphStyle(
            "IsiTabel", parent=styles["Normal"], fontSize=7, leading=9, wordWrap="CJK"
        )

        elements = []

        nama_bulan = [
            "Januari",
            "Februari",
            "Maret",
            "April",
            "Mei",
            "Juni",
            "Juli",
            "Agustus",
            "September",
            "Oktober",
            "November",
            "Desember",
        ]

        # ==========================================
        # 5. JUDUL DAN INFORMASI LAPORAN
        # ==========================================
        elements.append(Paragraph("LAPORAN AKSES PARKIR", judul_style))
        elements.append(Spacer(1, 5))
        elements.append(
            Paragraph(
                f"ULBIParkir - Periode {nama_bulan[bulan - 1]} {tahun}", subjudul_style
            )
        )
        elements.append(Spacer(1, 15))

        # ==========================================
        # 6. RINGKASAN LAPORAN
        # ==========================================
        ringkasan_data = [
            ["Total Kendaraan Masuk", "Total Kendaraan Keluar", "Total Data Riwayat"],
            [str(total_masuk), str(total_keluar), str(len(data_logs))],
        ]

        ringkasan = Table(ringkasan_data, colWidths=[80 * mm, 80 * mm, 80 * mm])

        ringkasan.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A5F")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#EFF6FF")),
                    ("TEXTCOLOR", (0, 1), (-1, 1), colors.HexColor("#1E3A5F")),
                    ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )

        elements.append(ringkasan)
        elements.append(Spacer(1, 18))

        # ==========================================
        # 7. TABEL RIWAYAT PARKIR
        # ==========================================
        header = [
            "No",
            "Kode Jurusan",
            "Nama Jurusan",
            "NPM",
            "Nama",
            "Waktu Masuk (WIB)",
            "Waktu Keluar (WIB)",
            "Status",
            "Durasi",
        ]

        table_data = [header]

        for nomor_urut, log in enumerate(data_logs, start=1):
            waktu_masuk = (
                utc_ke_wib(log.waktu_masuk).strftime("%d-%m-%Y %H:%M:%S")
                if log.waktu_masuk
                else "-"
            )

            waktu_keluar = (
                utc_ke_wib(log.waktu_keluar).strftime("%d-%m-%Y %H:%M:%S")
                if log.waktu_keluar
                else "-"
            )

            durasi = format_durasi(log) if (log.waktu_masuk and log.waktu_keluar) else "-"

            kode = normalisasi_kode_jurusan(getattr(log, "nomor", ""))
            nama_jurusan = format_label_jurusan(kode, jurusan_map.get(kode))
            table_data.append(
                [
                    str(nomor_urut),
                    Paragraph(escape(kode or "-"), isi_style),
                    Paragraph(escape(nama_jurusan), isi_style),
                    Paragraph(escape(str(log.npm or "-")), isi_style),
                    Paragraph(escape(str(log.nama or "-")), isi_style),
                    waktu_masuk,
                    waktu_keluar,
                    str(log.status or "-"),
                    durasi,
                ]
            )

        tabel = Table(
            table_data,
            colWidths=[
                10 * mm,
                20 * mm,
                34 * mm,
                24 * mm,
                40 * mm,
                34 * mm,
                34 * mm,
                18 * mm,
                18 * mm,
            ],
            repeatRows=1,
        )

        tabel.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A5F")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#F1F5F9")],
                    ),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )

        elements.append(tabel)

        # ==========================================
        # 8. GENERATE PDF
        # ==========================================
        pdf.build(elements)
        buffer.seek(0)

        nama_file = f"laporan_parkir_{tahun}_{bulan:02d}.pdf"

        return send_file(
            buffer,
            mimetype="application/pdf",
            as_attachment=True,
            download_name=nama_file,
        )

    except Exception:
        current_app.logger.exception("Gagal membuat laporan PDF")
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Gagal membuat laporan PDF.",
                }
            ),
            500,
        )
