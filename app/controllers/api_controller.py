from flask import Blueprint, jsonify, session
from functools import wraps
from flask import Blueprint, jsonify, session, request
from functools import wraps
from app.models.parkir_model import ParkirModel, ParkirLog
from app.models.parkir_model import ParkirModel

api_bp = Blueprint("api", __name__, url_prefix="/api/v1")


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


@api_bp.route("/dashboard/summary", methods=["GET"])
@api_login_required
def dashboard_summary():
    try:
        stats = ParkirModel.get_dashboard_stats()

        return (
            jsonify(
                {
                    "success": True,
                    "data": {
                        "sedang_di_dalam": stats["sedang_di_dalam"],
                        "total_scan_hari_ini": stats["total_scan_hari_ini"],
                        "rata_rata_str": stats["rata_rata_str"],
                        "avg_detik": stats["avg_detik"],
                    },
                }
            ),
            200,
        )

    except Exception:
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
                        log.waktu_masuk.isoformat() if log.waktu_masuk else None
                    ),
                    "waktu_keluar": (
                        log.waktu_keluar.isoformat() if log.waktu_keluar else None
                    ),
                    "status": log.status,
                    "durasi": durasi,
                }
            )

        return jsonify({"success": True, "count": len(data), "data": data}), 200

    except Exception:
        return (
            jsonify(
                {"success": False, "message": "Gagal mengambil data parkir terbaru."}
            ),
            500,
        )


@api_bp.route("/dashboard/chart", methods=["GET"])
@api_login_required
def dashboard_chart():
    from datetime import datetime, timedelta

    try:
        # Ambil jumlah hari dari parameter, default 7 hari
        days_param = request.args.get("days", "7")

        try:
            days = int(days_param)
        except (TypeError, ValueError):
            return (
                jsonify(
                    {"success": False, "message": "Parameter days harus berupa angka."}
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

        # Tentukan rentang tanggal
        today = datetime.utcnow().date()
        start_date = today - timedelta(days=days - 1)
        start_datetime = datetime.combine(start_date, datetime.min.time())
        end_datetime = datetime.combine(today + timedelta(days=1), datetime.min.time())

        # Siapkan data setiap hari, termasuk tanggal tanpa aktivitas
        daily_stats = {}

        for i in range(days):
            date = start_date + timedelta(days=i)
            daily_stats[date.isoformat()] = {
                "tanggal": date.isoformat(),
                "masuk": 0,
                "keluar": 0,
            }

        # Hitung kendaraan masuk berdasarkan waktu_masuk
        logs_masuk = ParkirLog.objects(
            waktu_masuk__gte=start_datetime, waktu_masuk__lt=end_datetime
        )

        for log in logs_masuk:
            if log.waktu_masuk:
                tanggal = log.waktu_masuk.date().isoformat()
                if tanggal in daily_stats:
                    daily_stats[tanggal]["masuk"] += 1

        # Hitung kendaraan keluar berdasarkan waktu_keluar
        logs_keluar = ParkirLog.objects(
            waktu_keluar__gte=start_datetime, waktu_keluar__lt=end_datetime
        )

        for log in logs_keluar:
            if log.waktu_keluar:
                tanggal = log.waktu_keluar.date().isoformat()
                if tanggal in daily_stats:
                    daily_stats[tanggal]["keluar"] += 1

        return (
            jsonify(
                {"success": True, "days": days, "data": list(daily_stats.values())}
            ),
            200,
        )

    except Exception:
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Gagal mengambil statistik grafik parkir.",
                }
            ),
            500,
        )
