from flask import (
    Blueprint,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
import csv
import io
import re
import os
import pytesseract
from PIL import Image
from functools import wraps
from werkzeug.security import generate_password_hash
from app.models.db_models import ParkirLog, User, Mahasiswa
from app.models.parkir_model import ParkirModel

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="")
# Konfigurasi Tesseract OCR
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            flash("Silakan login terlebih dahulu", "warning")
            return redirect(url_for("dashboard.login"))
        return f(*args, **kwargs)
    return decorated_function


# ============================
# ROLE REQUIRED
# ============================
def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if "user_id" not in session:
                flash("Silakan login terlebih dahulu", "warning")
                return redirect(url_for("dashboard.login"))

            if session.get("role") not in roles:
                flash("Anda tidak memiliki hak akses.", "error")
                return redirect(url_for("dashboard.index"))

            return f(*args, **kwargs)
        return decorated_function
    return decorator


def _render_registration_error(message):
    """Flash a registration validation error and render the form."""
    flash(message, "error")
    return render_template("register.html")


# ============================
# LOGIN
# ============================
@dashboard_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        user = ParkirModel.validate_login(username, password)

        if user:
            session["user_id"] = str(user.id)
            session["username"] = user.username
            session["role"] = user.role

            flash(f"Selamat datang, {user.username}!", "success")
            return redirect(url_for("dashboard.index"))
        else:
            flash("Username atau password salah", "error")

    return render_template("login.html", mode="login")


# ============================
# REGISTER
# ============================
@dashboard_bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        # Validasi basic
        if not all([email, username, password, confirm]):
            return _render_registration_error("Semua field harus diisi.")

        if password != confirm:
            return _render_registration_error(
                "Password dan konfirmasi password tidak cocok."
            )

        # Cek duplikasi
        if User.objects(username=username).first():
            return _render_registration_error("Username sudah digunakan.")

        if User.objects(email=email).first():
            return _render_registration_error("Email sudah terdaftar.")

        # Semua yang daftar = PETUGAS
        user = User(
            username=username,
            email=email,
            password=generate_password_hash(password),
            role="petugas",
        )
        user.save()

        flash("Registrasi berhasil! Silakan login.", "success")
        return redirect(url_for("dashboard.login"))

    # GET
    return render_template("register.html")


# ============================
# LOGOUT
# ============================
@dashboard_bp.route("/logout")
def logout():
    session.clear()
    flash("Anda telah logout", "info")
    return redirect(url_for("dashboard.login"))


# ============================
# DASHBOARD UTAMA
# ============================
@dashboard_bp.route("/")
@login_required
def index():
    logs = ParkirLog.objects.order_by("-waktu_masuk")[:20]

    role = session.get("role")

    return render_template(
        "index.html",
        logs=logs,
        is_admin=(role == "admin"),
        is_petugas=(role == "petugas")
    )


# ============================================================
# PROFILE PAGE — ADMIN & PETUGAS
# ============================================================
@dashboard_bp.route("/profile")
@login_required
def profile():
    user_id = session.get("user_id")
    current_user = ParkirModel.get_user_by_id(user_id)

    # kalau user nggak ketemu di Mongo
    if not current_user:
        flash("User tidak ditemukan. Silakan login ulang.", "error")
        # bersihkan session & paksa login ulang
        session.clear()
        return redirect(url_for("dashboard.login"))

    role = current_user.role

    is_admin = role == "admin"
    is_petugas = role == "petugas"

    # daftar user untuk tabel
    if is_admin:
        users = ParkirModel.get_all_users()
    else:
        users = ParkirModel.get_petugas()

    return render_template(
        "profile.html",
        current_user=current_user,
        users=users,
        is_admin=is_admin,
        is_petugas=is_petugas,
    )


@dashboard_bp.route("/profile/update", methods=["POST"])
@login_required
def update_profile():
    user = ParkirModel.get_user_by_id(session["user_id"])

    username = request.form["username"].strip()
    email = request.form["email"].strip()
    password = request.form.get("password", "")

    # validasi duplikat
    if User.objects(username=username, id__ne=user.id).first():
        flash("Username sudah terpakai!", "error")
        return redirect(url_for("dashboard.profile"))

    if User.objects(email=email, id__ne=user.id).first():
        flash("Email sudah digunakan!", "error")
        return redirect(url_for("dashboard.profile"))

    user.username = username
    user.email = email

    if password:
        user.password = generate_password_hash(password)

    user.save()
    flash("Profil berhasil diperbarui!", "success")
    return redirect(url_for("dashboard.profile"))


@dashboard_bp.route("/users/<user_id>/update", methods=["POST"])
@login_required
@role_required("admin")
def update_user(user_id):
    user = User.objects(id=user_id).first()

    if not user:
        flash("User tidak ditemukan", "error")
        return redirect(url_for("dashboard.profile"))

    username = request.form["username"].strip()
    email = request.form["email"].strip()
    role = request.form.get("role", "petugas")
    password = request.form.get("password", "")

    # Validasi username
    if User.objects(username=username, id__ne=user.id).first():
        flash("Username sudah digunakan!", "error")
        return redirect(url_for("dashboard.profile"))

    # Validasi email
    if User.objects(email=email, id__ne=user.id).first():
        flash("Email sudah digunakan!", "error")
        return redirect(url_for("dashboard.profile"))

    user.username = username
    user.email = email

    if role in ("admin", "petugas"):
        user.role = role

    if password:
        user.password = generate_password_hash(password)

    user.save()
    flash("Data user berhasil diperbarui!", "success")
    return redirect(url_for("dashboard.profile"))


@dashboard_bp.route("/delete_user/<user_id>")
@login_required
@role_required("admin")
def delete_user(user_id):
    user = User.objects(id=user_id).first()

    if not user:
        flash("User tidak ditemukan!", "error")
        return redirect(url_for("dashboard.profile"))

    if str(user.id) == session["user_id"]:
        flash("Tidak dapat menghapus akun sendiri!", "error")
        return redirect(url_for("dashboard.profile"))

    user.delete()
    flash("User berhasil dihapus!", "success")
    return redirect(url_for("dashboard.profile"))


@dashboard_bp.route("/api/riwayat-parkir")
@login_required
def api_riwayat_parkir():
    logs = ParkirLog.objects().order_by("-waktu_masuk")

    data = []
    for log in logs:
        durasi = "—"
        if log.waktu_masuk and log.waktu_keluar:
            delta = log.waktu_keluar - log.waktu_masuk
            menit = int(delta.total_seconds() // 60)
            durasi = f"{menit}m"

        data.append(
            {
                "waktu": log.waktu_masuk.strftime("%H:%M") if log.waktu_masuk else "-",
                "status": log.status.upper(),  # MASUK / KELUAR
                "npm": log.npm,
                "nama": log.nama,
                "durasi": durasi,
            }
        )

    return jsonify(data)

@dashboard_bp.route("/grafik-harian")
@login_required
def grafik_harian():
    current_user = User.objects(
        username=session.get("username")
    ).first()

    return render_template(
        "grafik_harian.html",
        current_user=current_user
    )


@dashboard_bp.route('/akses-per-jam')
def akses_per_jam():
    return render_template('akses_per_jam.html')


@dashboard_bp.route('/laporan-bulanan')
def laporan_bulanan():
    return render_template('laporan_bulanan.html')


@dashboard_bp.route("/pengaturan")
@login_required
def pengaturan():
    current_user = ParkirModel.get_user_by_id(session["user_id"])

    if not current_user:
        session.clear()
        flash("Silakan login kembali.", "warning")
        return redirect(url_for("dashboard.login"))

    return render_template(
        "pengaturan.html",
        current_user=current_user,
        is_admin=(current_user.role == "admin"),
        is_petugas=(current_user.role == "petugas")
    )


# ============================================================
# MANAJEMEN DATA MAHASISWA (Hanya untuk Admin)
# ============================================================


@dashboard_bp.route("/admin/mahasiswa", methods=["GET"])
@login_required
@role_required("admin")
def admin_mahasiswa():
    list_mahasiswa = Mahasiswa.objects().order_by("npm")
    return render_template("admin_mahasiswa.html", mahasiswa=list_mahasiswa)


# ------------------------------------------------------------
# A. INPUT MANUAL (Sudah ada, disempurnakan sedikit)
# ------------------------------------------------------------
@dashboard_bp.route("/admin/mahasiswa/tambah", methods=["POST"])
@login_required
@role_required("admin")
def tambah_mahasiswa():
    npm = request.form.get("npm", "").strip()
    nama = request.form.get("nama", "").strip()
    nomor = request.form.get("nomor", "").strip()

    if not npm or not nama:
        flash("NPM dan Nama tidak boleh kosong!", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    # Validasi NPM harus angka (opsional, sesuaikan dengan aturan kampus)
    if not re.fullmatch(r"\d{6,}", npm):
        flash("NPM harus berupa angka minimal 6 digit.", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    if Mahasiswa.objects(npm=npm).first():
        flash(f"Mahasiswa dengan NPM {npm} sudah terdaftar!", "warning")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    Mahasiswa(npm=npm, nama=nama, nomor=nomor, aktif=True).save()
    flash(f"Mahasiswa {nama} berhasil ditambahkan!", "success")
    return redirect(url_for("dashboard.admin_mahasiswa"))


# ------------------------------------------------------------
# B. HAPUS MAHASISWA (Sudah ada)
# ------------------------------------------------------------
@dashboard_bp.route("/admin/mahasiswa/hapus/<npm>", methods=["POST"])
@login_required
@role_required("admin")
def hapus_mahasiswa(npm):
    mhs = Mahasiswa.objects(npm=npm).first()

    if mhs:
        mhs.delete()
        flash(f"Mahasiswa dengan NPM {npm} berhasil dihapus.", "success")
    else:
        flash("Mahasiswa tidak ditemukan.", "error")

    return redirect(url_for("dashboard.admin_mahasiswa"))


# ------------------------------------------------------------
# C. IMPORT CSV
# ------------------------------------------------------------
@dashboard_bp.route("/admin/mahasiswa/import-csv", methods=["POST"])
@login_required
@role_required("admin")
def import_csv_mahasiswa():
    file = request.files.get("csv_file")

    if not file or file.filename == "":
        return jsonify({"success": False, "message": "File CSV belum dipilih."}), 400

    if not file.filename.lower().endswith(".csv"):
        return jsonify({"success": False, "message": "File harus berformat .csv"}), 400

    raw_bytes = file.read()

    try:
        raw_text = raw_bytes.decode("utf-8-sig")  # utf-8-sig untuk buang BOM Excel
    except UnicodeDecodeError:
        raw_text = raw_bytes.decode("latin-1")

    reader = csv.DictReader(io.StringIO(raw_text))
    header = {(c or "").strip().lower() for c in (reader.fieldnames or [])}

    if not {"npm", "nama"}.issubset(header):
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Header CSV harus berisi kolom: npm, nama",
                }
            ),
            400,
        )

    berhasil, dilewati, errors = 0, 0, []
    seen = set()

    for idx, row in enumerate(reader, start=2):
        npm = (row.get("npm") or "").strip()
        nama = (row.get("nama") or "").strip()

        if not npm or not nama:
            dilewati += 1
            errors.append({"baris": idx, "alasan": "NPM atau nama kosong"})
            continue

        if not re.fullmatch(r"\d{6,}", npm):
            dilewati += 1
            errors.append(
                {"baris": idx, "alasan": f"NPM '{npm}' bukan numerik minimal 6 digit"}
            )
            continue

        if npm in seen:
            dilewati += 1
            errors.append(
                {"baris": idx, "alasan": f"NPM '{npm}' duplikat di dalam file"}
            )
            continue

        if Mahasiswa.objects(npm=npm).first():
            dilewati += 1
            errors.append(
                {"baris": idx, "alasan": f"NPM '{npm}' sudah ada di database"}
            )
            continue

        try:
            # Untuk CSV, nomor diisi string kosong, aktif True
            Mahasiswa(npm=npm, nama=nama, nomor="", aktif=True).save()
            seen.add(npm)
            berhasil += 1
        except Exception as e:
            dilewati += 1
            errors.append({"baris": idx, "alasan": f"Gagal simpan: {str(e)}"})

    return jsonify(
        {
            "success": True,
            "berhasil": berhasil,
            "dilewati": dilewati,
            "errors": errors,
        }
    )


# ------------------------------------------------------------
# D. OCR TAHAP 1 — Baca Gambar (TIDAK menyimpan)
# ------------------------------------------------------------
@dashboard_bp.route("/admin/mahasiswa/ocr", methods=["POST"])
@login_required
@role_required("admin")
def ocr_mahasiswa():
    file = request.files.get("image_file")
    if not file or file.filename == "":
        return jsonify({"success": False, "message": "File gambar belum dipilih."}), 400

    allowed_ext = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
    ext = os.path.splitext(file.filename.lower())[1]

    if ext not in allowed_ext:
        return (
            jsonify({"success": False, "message": "Format gambar tidak didukung."}),
            400,
        )

    try:
        image = Image.open(file.stream)
        image.load()  # Paksa baca penuh, deteksi file corrupt
    except Exception:
        return jsonify({"success": False, "message": "Gambar tidak valid."}), 400

    try:
        # Proses OCR
        teks = pytesseract.image_to_string(image)
    except Exception as e:
        return (
            jsonify({"success": False, "message": f"Gagal memproses OCR: {str(e)}"}),
            500,
        )

    data = []
    # Ekstraksi teks menjadi NPM dan Nama menggunakan Regex
    for line in teks.splitlines():
        line = line.strip()
        if not line:
            continue

        # Mencari pola: (6+ digit angka) diikuti (spasi/tab/koma) lalu (teks nama)
        m = re.match(r"(\d{6,})\s*[,;\t ]+\s*(.+)", line)
        if m:
            data.append({"npm": m.group(1), "nama": m.group(2).strip()})

    # Kembalikan JSON, frontend akan menampilkannya di tabel review
    return jsonify({"success": True, "data": data})


# ------------------------------------------------------------
# E. OCR TAHAP 2 — Simpan Hasil Review Admin
# ------------------------------------------------------------
@dashboard_bp.route("/admin/mahasiswa/ocr/simpan", methods=["POST"])
@login_required
@role_required("admin")
def simpan_hasil_ocr():
    payload = request.get_json(silent=True) or {}
    items = payload.get("data", [])

    if not isinstance(items, list) or not items:
        return jsonify({"success": False, "message": "Data kosong."}), 400

    berhasil, dilewati, errors = 0, 0, []
    seen = set()

    for i, item in enumerate(items, start=1):
        npm = str(item.get("npm", "")).strip()
        nama = str(item.get("nama", "")).strip()

        if not npm or not nama:
            dilewati += 1
            errors.append({"baris": i, "alasan": "NPM atau nama kosong"})
            continue
        if not re.fullmatch(r"\d{6,}", npm):
            dilewati += 1
            errors.append({"baris": i, "alasan": f"NPM '{npm}' tidak valid"})
            continue
        if npm in seen:
            dilewati += 1
            errors.append({"baris": i, "alasan": f"NPM '{npm}' duplikat di payload"})
            continue
        if Mahasiswa.objects(npm=npm).first():
            dilewati += 1
            errors.append({"baris": i, "alasan": f"NPM '{npm}' sudah ada"})
            continue

        try:
            # Untuk OCR, nomor diisi string kosong, aktif True
            Mahasiswa(npm=npm, nama=nama, nomor="", aktif=True).save()
            seen.add(npm)
            berhasil += 1
        except Exception as e:
            dilewati += 1
            errors.append({"baris": i, "alasan": f"Gagal simpan: {str(e)}"})

    return jsonify(
        {
            "success": True,
            "berhasil": berhasil,
            "dilewati": dilewati,
            "errors": errors,
        }
    )
