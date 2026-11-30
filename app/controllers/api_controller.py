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
from app.models.db_models import ParkirLog

api_bp = Blueprint("api", __name__, url_prefix="/api/v1")


# Zona waktu aplikasi
ZONA_WIB = ZoneInfo("Asia/Jakarta")
KAPASITAS_PARKIR = 250

def utc_ke_wib(waktu):
    """
    Mengubah datetime UTC naive dari MongoDB menjadi WIB.
    """
    if not waktu:
        return None

    return waktu.replace(tzinfo=timezone.utc).astimezone(ZONA_WIB)


def tanggal_wib_ke_utc(tanggal):
    """
    Mengubah tanggal lokal WIB menjadi batas UTC naive.
    """
    awal_wib = datetime.combine(tanggal, datetime.min.time(), tzinfo=ZONA_WIB)

    return awal_wib.astimezone(timezone.utc).replace(tzinfo=None)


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
        kapasitas = KAPASITAS_PARKIR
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

        logs = ParkirLog.objects.order_by("-waktu_masuk").limit(limit)

        data = []

        for log in logs:
            durasi = "—"

            if log.waktu_masuk and log.waktu_keluar:
                total_detik = max(
                    0, int((log.waktu_keluar - log.waktu_masuk).total_seconds())
                )
                jam = total_detik // 3600
                menit = (total_detik % 3600) // 60

                if jam:
                    durasi = f"{jam}j {menit}m"
                else:
                    durasi = f"{menit}m"

            data.append(
                {
                    "id": str(log.id),
                    "nomor": log.nomor,
                    "npm": log.npm,
                    "nama": log.nama,
                    "waktu_masuk": (
                        utc_ke_wib(log.waktu_masuk).isoformat()
                        if log.waktu_masuk
                        else None
                    ),
                    "waktu_keluar": (
                        utc_ke_wib(log.waktu_keluar).isoformat()
                        if log.waktu_keluar
                        else None
                    ),
                    "status": log.status,
                    "durasi": durasi,
                }
            )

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
            try:
                start_date = datetime.strptime(start_param, "%Y-%m-%d").date()
                end_date = datetime.strptime(end_param, "%Y-%m-%d").date()
            except ValueError:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Format tanggal harus YYYY-MM-DD.",
                        }
                    ),
                    400,
                )

            if start_date > end_date:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Tanggal mulai tidak boleh melebihi tanggal akhir.",
                        }
                    ),
                    400,
                )

            days = (end_date - start_date).days + 1

            if days > 31:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Rentang tanggal maksimal 31 hari.",
                        }
                    ),
                    400,
                )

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

        # Ambil data kendaraan masuk
        logs_masuk = ParkirLog.objects(
            waktu_masuk__gte=start_datetime, waktu_masuk__lt=end_datetime
        )

        for log in logs_masuk:
            if log.waktu_masuk:
                # ✅ Bucket berdasarkan tanggal WIB, bukan UTC
                tanggal = utc_ke_wib(log.waktu_masuk).date().isoformat()
                if tanggal in daily_stats:
                    daily_stats[tanggal]["masuk"] += 1

        # Ambil data kendaraan keluar
        logs_keluar = ParkirLog.objects(
            waktu_keluar__gte=start_datetime, waktu_keluar__lt=end_datetime
        )

        for log in logs_keluar:
            if log.waktu_keluar:
                # ✅ Bucket berdasarkan tanggal WIB
                tanggal = utc_ke_wib(log.waktu_keluar).date().isoformat()
                if tanggal in daily_stats:
                    daily_stats[tanggal]["keluar"] += 1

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

        if sort_param not in ["waktu_masuk", "waktu_keluar", "nomor", "npm", "nama"]:
            return (
                jsonify(
                    {
                        "success": False,
                        "message": (
                            "Parameter sort harus salah satu: waktu_masuk, "
                            "waktu_keluar, nomor, npm, nama."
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

        order_by_field = sort_param if order_param == "asc" else f"-{sort_param}"

        # ================= PARAMETER FILTER =================
        start_param = request.args.get("start_date")
        end_param = request.args.get("end_date")
        status = request.args.get("status", "").strip().lower()
        npm = request.args.get("npm", "").strip()
        nomor = request.args.get("nomor", "").strip()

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

            try:
                start_date = datetime.strptime(start_param, "%Y-%m-%d").date()
                end_date = datetime.strptime(end_param, "%Y-%m-%d").date()
            except ValueError:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Format tanggal harus YYYY-MM-DD.",
                        }
                    ),
                    400,
                )

            if start_date > end_date:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Tanggal mulai tidak boleh melebihi tanggal akhir.",
                        }
                    ),
                    400,
                )

            if (end_date - start_date).days + 1 > 31:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Rentang tanggal maksimal 31 hari.",
                        }
                    ),
                    400,
                )

            # Konversi batas WIB ke UTC — konsisten dengan endpoint export
            start_datetime = tanggal_wib_ke_utc(start_date)
            end_datetime = tanggal_wib_ke_utc(end_date + timedelta(days=1))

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

        # Filter nomor polisi (case-insensitive contains)
        if nomor:
            query &= Q(nomor__icontains=nomor)

        # ================= QUERY DATABASE =================
        logs = ParkirLog.objects(query).order_by(order_by_field)

        total_data = logs.count()
        total_pages = (total_data + per_page - 1) // per_page

        # ================= PAGINATION =================
        data_logs = logs.skip((page - 1) * per_page).limit(per_page)

        data = []

        for log in data_logs:
            durasi = "—"

            if log.waktu_masuk and log.waktu_keluar:
                total_detik = max(
                    0, int((log.waktu_keluar - log.waktu_masuk).total_seconds())
                )

                jam = total_detik // 3600
                menit = (total_detik % 3600) // 60

                if jam:
                    durasi = f"{jam}j {menit}m"
                else:
                    durasi = f"{menit}m"

            data.append(
                {
                    "id": str(log.id),
                    "nomor": log.nomor,
                    "npm": log.npm,
                    "nama": log.nama,
                    "waktu_masuk": (
                        utc_ke_wib(log.waktu_masuk).isoformat()
                        if log.waktu_masuk
                        else None
                    ),
                    "waktu_keluar": (
                        utc_ke_wib(log.waktu_keluar).isoformat()
                        if log.waktu_keluar
                        else None
                    ),
                    "status": log.status,
                    "durasi": durasi,
                }
            )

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

        query = Q()

        # ================= FILTER TANGGAL =================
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

            try:
                start_date = datetime.strptime(start_param, "%Y-%m-%d").date()
                end_date = datetime.strptime(end_param, "%Y-%m-%d").date()

                if (
                    start_date.isoformat() != start_param
                    or end_date.isoformat() != end_param
                ):
                    raise ValueError
            except ValueError:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Format tanggal harus YYYY-MM-DD.",
                        }
                    ),
                    400,
                )

            if start_date > end_date:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Tanggal mulai tidak boleh melebihi tanggal akhir.",
                        }
                    ),
                    400,
                )

            if (end_date - start_date).days + 1 > 31:
                return (
                    jsonify(
                        {
                            "success": False,
                            "message": "Rentang tanggal maksimal 31 hari.",
                        }
                    ),
                    400,
                )

            # Konversi batas tanggal WIB ke UTC — HANYA dijalankan jika tanggal ada
            start_datetime = tanggal_wib_ke_utc(start_date)
            end_datetime = tanggal_wib_ke_utc(end_date + timedelta(days=1))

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

        # ================= FILTER NOMOR =================
        if nomor_filter:
            query &= Q(nomor__icontains=nomor_filter)

        # ================= AMBIL DATA =================
        logs = ParkirLog.objects(query).order_by("-waktu_masuk")

        # ================= MEMBUAT FILE CSV =================
        output = io.StringIO()
        writer = csv.writer(output)

        writer.writerow(
            [
                "No",
                "Nomor",
                "NPM",
                "Nama",
                "Waktu Masuk",
                "Waktu Keluar",
                "Status",
                "Durasi",
            ]
        )

        def aman_csv(value):
            value = "" if value is None else str(value)

            # Mencegah formula injection pada aplikasi spreadsheet
            if value.startswith(("=", "+", "-", "@", "\t", "\r")):
                value = "'" + value

            return value

        # Variabel loop sengaja diberi nama nomor_urut agar tidak menimpa nomor_filter
        for nomor_urut, log in enumerate(logs, start=1):
            durasi = "—"

            if log.waktu_masuk and log.waktu_keluar:
                total_detik = max(
                    0, int((log.waktu_keluar - log.waktu_masuk).total_seconds())
                )

                jam = total_detik // 3600
                menit = (total_detik % 3600) // 60

                if jam:
                    durasi = f"{jam}j {menit}m"
                else:
                    durasi = f"{menit}m"

            writer.writerow(
                [
                    nomor_urut,
                    aman_csv(log.nomor),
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
                    durasi,
                ]
            )

        # UTF-8 BOM agar karakter Indonesia terbaca di Excel
        csv_content = "\ufeff" + output.getvalue()
        output.close()

        # ================= RESPONSE DOWNLOAD =================
        return Response(
            csv_content,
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
            try:
                selected_date = datetime.strptime(date_param, "%Y-%m-%d").date()

                if selected_date.isoformat() != date_param:
                    raise ValueError("Format tanggal tidak valid.")
            except ValueError:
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

        masuk = [0] * 24
        keluar = [0] * 24

        # Data kendaraan masuk
        logs_masuk = ParkirLog.objects(
            waktu_masuk__gte=start_utc, waktu_masuk__lt=end_utc
        )

        for log in logs_masuk:
            if log.waktu_masuk:
                waktu_wib = log.waktu_masuk.replace(tzinfo=timezone.utc).astimezone(
                    ZONA_WIB
                )
                masuk[waktu_wib.hour] += 1

        # Data kendaraan keluar
        logs_keluar = ParkirLog.objects(
            waktu_keluar__gte=start_utc, waktu_keluar__lt=end_utc
        )

        for log in logs_keluar:
            if log.waktu_keluar:
                waktu_wib = log.waktu_keluar.replace(tzinfo=timezone.utc).astimezone(
                    ZONA_WIB
                )
                keluar[waktu_wib.hour] += 1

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

        logs = ParkirLog.objects(query).order_by("-waktu_masuk")
        data_logs = list(logs)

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
            "Nomor",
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

            if log.waktu_masuk and log.waktu_keluar:
                total_detik = max(
                    0, int((log.waktu_keluar - log.waktu_masuk).total_seconds())
                )

                jam = total_detik // 3600
                menit = (total_detik % 3600) // 60
                durasi = f"{jam}j {menit}m"
            else:
                durasi = "-"

            table_data.append(
                [
                    str(nomor_urut),
                    Paragraph(escape(str(log.nomor or "-")), isi_style),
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
                22 * mm,
                25 * mm,
                43 * mm,
                37 * mm,
                37 * mm,
                20 * mm,
                20 * mm,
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
