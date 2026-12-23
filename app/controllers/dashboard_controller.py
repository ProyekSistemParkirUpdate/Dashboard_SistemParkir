from flask import (
    Blueprint,
    current_app,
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
import uuid
from pathlib import Path

import pytesseract
from PIL import Image
from functools import wraps
from werkzeug.security import generate_password_hash
from werkzeug.utils import secure_filename
from bson import ObjectId
from bson.errors import InvalidId
from mongoengine.errors import NotUniqueError, ValidationError

from app.models.db_models import (
    Jurusan,
    Mahasiswa,
    ParkirLog,
    User,
    format_label_jurusan,
    get_jurusan_map,
    normalisasi_kode_jurusan,
    utc_now_naive,
)
from app.models.parkir_model import ParkirModel

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _valid_object_id(user_id):
    try:
        return str(ObjectId(user_id))
    except (InvalidId, TypeError, ValueError):
        return None


def _validasi_form_user(username, email, password, wajib_password=False):
    """Kembalikan pesan error atau None bila form user valid."""
    if not username or not email:
        return "Username dan email wajib diisi."
    if not EMAIL_RE.match(email):
        return "Format email tidak valid."
    if wajib_password and not password:
        return "Password wajib diisi."
    if password and len(password) < 8:
        return "Password minimal 8 karakter."
    return None


FOTO_PROFIL_EXTENSIONS = {".jpg", ".jpeg", ".png"}


def _folder_foto_profil():
    return Path(current_app.static_folder) / "uploads" / "profile"


def _hapus_file_foto(filename):
    if not filename:
        return
    try:
        (_folder_foto_profil() / Path(filename).name).unlink(missing_ok=True)
    except OSError:
        current_app.logger.warning("Gagal menghapus file foto lama: %s", filename)


def _simpan_foto_profil(file_storage):
    """Validasi & simpan foto profil. Kembalikan (nama_file, pesan_error)."""
    nama_aman = secure_filename(file_storage.filename or "")
    ext = os.path.splitext(nama_aman)[1].lower()
    if ext not in FOTO_PROFIL_EXTENSIONS:
        return None, "Format foto harus .jpg, .jpeg, atau .png."

    try:
        image = Image.open(file_storage.stream)
        image.load()
        file_storage.stream.seek(0)
    except Exception:
        current_app.logger.exception("File foto profil tidak valid")
        return None, "File foto tidak valid."

    folder = _folder_foto_profil()
    folder.mkdir(parents=True, exist_ok=True)
    nama_file = f"{uuid.uuid4().hex}{ext}"
    file_storage.save(folder / nama_file)
    return nama_file, None


dashboard_bp = Blueprint("dashboard", __name__, url_prefix="")
# Konfigurasi Tesseract OCR portabel: path hanya diambil dari env TESSERACT_CMD.
# Bila tidak diisi, pytesseract memakai executable `tesseract` dari PATH.
_tesseract_cmd = os.getenv("TESSERACT_CMD")
if _tesseract_cmd:
    pytesseract.pytesseract.tesseract_cmd = _tesseract_cmd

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


def api_login_required(func):
    """Guard JSON untuk endpoint Ajax: anonim mendapat 401, bukan redirect HTML."""
    @wraps(func)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            return jsonify(
                {"success": False, "message": "Silakan login terlebih dahulu."}
            ), 401
        return func(*args, **kwargs)
    return decorated_function


def api_role_required(*roles):
    """Guard JSON untuk endpoint Ajax berdasarkan role (401 anonim, 403 salah role)."""
    def decorator(func):
        @wraps(func)
        def decorated_function(*args, **kwargs):
            if "user_id" not in session:
                return jsonify(
                    {"success": False, "message": "Silakan login terlebih dahulu."}
                ), 401
            if session.get("role") not in roles:
                return jsonify(
                    {
                        "success": False,
                        "message": "Akses ditolak. Role Anda tidak memiliki izin.",
                    }
                ), 403
            return func(*args, **kwargs)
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
            session.clear()
            session["user_id"] = str(user.id)
            session["username"] = user.username
            session["role"] = user.role
            session["foto_profil"] = getattr(user, "foto_profil", "") or ""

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
    user = ParkirModel.get_user_by_id(session.get("user_id"))

    if not user:
        session.clear()
        flash("Sesi tidak valid. Silakan login ulang.", "error")
        return redirect(url_for("dashboard.login"))

    username = (request.form.get("username") or "").strip()
    email = (request.form.get("email") or "").strip()
    password = request.form.get("password", "")
    hapus_foto = request.form.get("hapus_foto") in ("1", "true", "on")

    error = _validasi_form_user(username, email, password)
    if error:
        flash(error, "error")
        return redirect(url_for("dashboard.profile"))

    # validasi duplikat
    if User.objects(username=username, id__ne=user.id).first():
        flash("Username sudah terpakai!", "error")
        return redirect(url_for("dashboard.profile"))

    if User.objects(email=email, id__ne=user.id).first():
        flash("Email sudah digunakan!", "error")
        return redirect(url_for("dashboard.profile"))

    # Foto profil (opsional): validasi ekstensi + isi gambar, simpan unik.
    foto_lama = getattr(user, "foto_profil", "") or ""
    foto_baru = None
    file_foto = request.files.get("foto_profil")
    if file_foto and file_foto.filename:
        foto_baru, foto_error = _simpan_foto_profil(file_foto)
        if foto_error:
            flash(foto_error, "error")
            return redirect(url_for("dashboard.profile"))

    user.username = username
    user.email = email
    if foto_baru:
        user.foto_profil = foto_baru
    elif hapus_foto and foto_lama:
        # Hapus foto tanpa mengganti: kosongkan field (file lama
        # dihapus setelah save berhasil, lihat blok di bawah).
        user.foto_profil = ""

    if password:
        user.password = generate_password_hash(password)

    try:
        user.save()
    except NotUniqueError:
        _hapus_file_foto(foto_baru)
        flash("Username atau email sudah digunakan.", "error")
        return redirect(url_for("dashboard.profile"))
    except ValidationError:
        _hapus_file_foto(foto_baru)
        flash("Data profil tidak valid.", "error")
        return redirect(url_for("dashboard.profile"))

    foto_tersimpan = getattr(user, "foto_profil", "") or ""
    if foto_lama and foto_lama != foto_tersimpan:
        _hapus_file_foto(foto_lama)

    session["username"] = user.username
    session["foto_profil"] = foto_tersimpan
    flash("Profil berhasil diperbarui!", "success")
    return redirect(url_for("dashboard.profile"))


@dashboard_bp.route("/delete_account", methods=["POST"])
@login_required
def delete_account():
    user = ParkirModel.get_user_by_id(session.get("user_id"))

    if not user:
        session.clear()
        flash("Sesi tidak valid. Silakan login ulang.", "error")
        return redirect(url_for("dashboard.login"))

    _hapus_file_foto(getattr(user, "foto_profil", "") or "")
    try:
        user.delete()
    except Exception:
        current_app.logger.exception("Gagal menghapus akun sendiri")
        flash("Gagal menghapus akun. Coba lagi nanti.", "error")
        return redirect(url_for("dashboard.profile"))

    session.clear()
    flash("Akun Anda berhasil dihapus.", "success")
    return redirect(url_for("dashboard.login"))


@dashboard_bp.route("/users/<user_id>/update", methods=["POST"])
@login_required
@role_required("admin")
def update_user(user_id):
    valid_id = _valid_object_id(user_id)
    if not valid_id:
        flash("ID user tidak valid.", "error")
        return redirect(url_for("dashboard.profile"))

    user = User.objects(id=valid_id).first()

    if not user:
        flash("User tidak ditemukan", "error")
        return redirect(url_for("dashboard.profile"))

    username = (request.form.get("username") or "").strip()
    email = (request.form.get("email") or "").strip()
    role = request.form.get("role", "petugas")
    password = request.form.get("password", "")

    error = _validasi_form_user(username, email, password)
    if error:
        flash(error, "error")
        return redirect(url_for("dashboard.profile"))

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

    try:
        user.save()
    except NotUniqueError:
        flash("Username atau email sudah digunakan.", "error")
        return redirect(url_for("dashboard.profile"))
    except ValidationError:
        flash("Data user tidak valid.", "error")
        return redirect(url_for("dashboard.profile"))

    if str(user.id) == str(session.get("user_id")):
        session["username"] = user.username
        session["role"] = user.role

    flash("Data user berhasil diperbarui!", "success")
    return redirect(url_for("dashboard.profile"))


@dashboard_bp.route("/delete_user/<user_id>", methods=["POST"])
@login_required
@role_required("admin")
def delete_user(user_id):
    valid_id = _valid_object_id(user_id)
    if not valid_id:
        flash("ID user tidak valid.", "error")
        return redirect(url_for("dashboard.profile"))

    user = User.objects(id=valid_id).first()

    if not user:
        flash("User tidak ditemukan!", "error")
        return redirect(url_for("dashboard.profile"))

    if str(user.id) == session["user_id"]:
        flash("Tidak dapat menghapus akun sendiri!", "error")
        return redirect(url_for("dashboard.profile"))

    user.delete()
    flash("User berhasil dihapus!", "success")
    return redirect(url_for("dashboard.profile"))


@dashboard_bp.route("/grafik-harian")
@login_required
def grafik_harian():
    current_user = ParkirModel.get_user_by_id(session.get("user_id"))

    return render_template(
        "grafik_harian.html",
        current_user=current_user
    )


@dashboard_bp.route('/akses-per-jam')
@login_required
def akses_per_jam():
    return render_template('akses_per_jam.html')


@dashboard_bp.route('/riwayat')
@login_required
def riwayat():
    current_user = ParkirModel.get_user_by_id(session.get("user_id"))

    if not current_user:
        session.clear()
        flash("Silakan login kembali.", "warning")
        return redirect(url_for("dashboard.login"))

    return render_template(
        "riwayat.html",
        current_user=current_user,
        is_admin=(current_user.role == "admin"),
        is_petugas=(current_user.role == "petugas"),
        jurusan_options=_opsi_jurusan_aktif(),
        kode_belum_terdaftar="__unregistered__",
    )


@dashboard_bp.route('/laporan-bulanan')
@login_required
@role_required("admin", "petugas")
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


def _opsi_jurusan_aktif():
    jurusan = Jurusan.objects(is_active=True).order_by("kode_jurusan")
    return [
        {
            "kode_jurusan": normalisasi_kode_jurusan(j.kode_jurusan),
            "nama_jurusan": (j.nama_jurusan or "").strip(),
            "jenjang": (j.jenjang or "").strip(),
        }
        for j in jurusan
        if normalisasi_kode_jurusan(j.kode_jurusan)
    ]


def _daftar_jurusan_admin():
    jurusan = Jurusan.objects().order_by("kode_jurusan")
    return [
        {
            "kode_jurusan": normalisasi_kode_jurusan(j.kode_jurusan),
            "nama_jurusan": (j.nama_jurusan or "").strip(),
            "jenjang": (j.jenjang or "").strip(),
            "is_active": bool(j.is_active),
        }
        for j in jurusan
    ]


@dashboard_bp.route("/admin/mahasiswa", methods=["GET"])
@login_required
@role_required("admin")
def admin_mahasiswa():
    try:
        page = int(request.args.get("page", "1"))
    except (TypeError, ValueError):
        page = 1
    try:
        per_page = int(request.args.get("per_page", "10"))
    except (TypeError, ValueError):
        per_page = 10
    per_page = max(1, min(per_page, 100))

    qs = Mahasiswa.objects().order_by("npm")
    total_data = qs.count()
    total_pages = max(1, (total_data + per_page - 1) // per_page)
    page = max(1, min(page, total_pages))

    list_mahasiswa = list(qs.skip((page - 1) * per_page).limit(per_page))
    kode_list = [getattr(m, "kode_jurusan", "") for m in list_mahasiswa]
    jurusan_map = get_jurusan_map(kode_list)

    return render_template(
        "admin_mahasiswa.html",
        mahasiswa=list_mahasiswa,
        page=page,
        per_page=per_page,
        total_data=total_data,
        total_pages=total_pages,
        jurusan_map=jurusan_map,
        jurusan_options=_opsi_jurusan_aktif(),
        jurusan_master=_daftar_jurusan_admin(),
        format_label_jurusan=format_label_jurusan,
    )


# ------------------------------------------------------------
# A. INPUT MANUAL (Sudah ada, disempurnakan sedikit)
# ------------------------------------------------------------
@dashboard_bp.route("/admin/mahasiswa/tambah", methods=["POST"])
@login_required
@role_required("admin")
def tambah_mahasiswa():
    npm = request.form.get("npm", "").strip()
    nama = request.form.get("nama", "").strip()
    # Legacy field 'nomor' tidak dipakai sebagai jurusan; tetap diterima aman jika ada.
    nomor = request.form.get("nomor", "").strip()
    kode_jurusan = normalisasi_kode_jurusan(request.form.get("kode_jurusan", ""))

    if not npm or not nama:
        flash("NPM dan Nama tidak boleh kosong!", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    # Validasi NPM harus angka (opsional, sesuaikan dengan aturan kampus)
    if not re.fullmatch(r"\d{6,}", npm):
        flash("NPM harus berupa angka minimal 6 digit.", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    if kode_jurusan and not re.fullmatch(r"\d{2,10}", kode_jurusan):
        flash("Kode jurusan harus berupa angka (contoh: 041104).", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    if Mahasiswa.objects(npm=npm).first():
        flash(f"Mahasiswa dengan NPM {npm} sudah terdaftar!", "warning")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    Mahasiswa(
        npm=npm,
        nama=nama,
        kode_jurusan=kode_jurusan,
        nomor=nomor,
        aktif=True,
    ).save()
    if kode_jurusan and not Jurusan.objects(kode_jurusan=kode_jurusan).first():
        flash(
            f"Mahasiswa {nama} ditambahkan. Kode jurusan {kode_jurusan} belum terdaftar di master (akan tampil sebagai 'Belum Terdaftar').",
            "warning",
        )
    else:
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
# B2. EDIT MAHASISWA (via modal)
# ------------------------------------------------------------
@dashboard_bp.route("/admin/mahasiswa/edit", methods=["POST"])
@login_required
@role_required("admin")
def edit_mahasiswa():
    npm_lama = (request.form.get("npm_lama") or "").strip()
    npm_baru = (request.form.get("npm_baru") or "").strip()
    nama = (request.form.get("nama") or "").strip()
    kode_jurusan = normalisasi_kode_jurusan(request.form.get("kode_jurusan") or "")
    # Field legacy "nomor" dipertahankan di DB tapi tidak diedit sebagai jurusan.

    if not npm_lama or not npm_baru or not nama:
        flash("NPM dan nama wajib diisi.", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    if not re.fullmatch(r"\d{6,}", npm_baru):
        flash("NPM harus berupa angka minimal 6 digit.", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    if kode_jurusan and not re.fullmatch(r"\d{2,10}", kode_jurusan):
        flash("Kode jurusan harus berupa angka (contoh: 041104).", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    mhs = Mahasiswa.objects(npm=npm_lama).first()
    if not mhs:
        flash("Mahasiswa tidak ditemukan.", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    if npm_baru != npm_lama and Mahasiswa.objects(npm=npm_baru).first():
        flash(f"NPM {npm_baru} sudah dipakai mahasiswa lain.", "warning")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    mhs.npm = npm_baru
    mhs.nama = nama
    mhs.kode_jurusan = kode_jurusan

    try:
        mhs.save()
    except NotUniqueError:
        flash("NPM sudah digunakan mahasiswa lain.", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))
    except ValidationError:
        flash("Data mahasiswa tidak valid.", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    if kode_jurusan and not Jurusan.objects(kode_jurusan=kode_jurusan).first():
        flash(
            f"Mahasiswa {nama} diperbarui. Kode jurusan {kode_jurusan} belum terdaftar di master (akan tampil sebagai 'Belum Terdaftar').",
            "warning",
        )
    else:
        flash(f"Mahasiswa {nama} berhasil diperbarui!", "success")
    return redirect(url_for("dashboard.admin_mahasiswa"))


# ------------------------------------------------------------
# C. IMPORT CSV
# ------------------------------------------------------------

# ------------------------------------------------------------
# MASTER JURUSAN (Admin)
# ------------------------------------------------------------
@dashboard_bp.route("/admin/jurusan/tambah", methods=["POST"])
@login_required
@role_required("admin")
def tambah_jurusan():
    kode_jurusan = normalisasi_kode_jurusan(request.form.get("kode_jurusan", ""))
    nama_jurusan = (request.form.get("nama_jurusan") or "").strip()
    jenjang = (request.form.get("jenjang") or "").strip()

    if not kode_jurusan or not nama_jurusan:
        flash("Kode jurusan dan nama jurusan wajib diisi.", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    if not re.fullmatch(r"\d{2,10}", kode_jurusan):
        flash("Kode jurusan harus berupa angka 2-10 digit dan menjaga leading zero (contoh: 041104).", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    if Jurusan.objects(kode_jurusan=kode_jurusan).first():
        flash(f"Kode jurusan {kode_jurusan} sudah terdaftar.", "warning")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    Jurusan(
        kode_jurusan=kode_jurusan,
        nama_jurusan=nama_jurusan,
        jenjang=jenjang,
        is_active=True,
    ).save()
    flash(f"Jurusan {nama_jurusan} ({kode_jurusan}) berhasil ditambahkan.", "success")
    return redirect(url_for("dashboard.admin_mahasiswa"))


@dashboard_bp.route("/admin/jurusan/edit", methods=["POST"])
@login_required
@role_required("admin")
def edit_jurusan():
    kode_lama = normalisasi_kode_jurusan(request.form.get("kode_jurusan_lama", ""))
    kode_baru = normalisasi_kode_jurusan(request.form.get("kode_jurusan", ""))
    nama_jurusan = (request.form.get("nama_jurusan") or "").strip()
    jenjang = (request.form.get("jenjang") or "").strip()
    is_active = request.form.get("is_active") == "1"

    jurusan = Jurusan.objects(kode_jurusan=kode_lama).first()
    if not jurusan:
        flash("Data jurusan tidak ditemukan.", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    if not kode_baru or not nama_jurusan:
        flash("Kode jurusan dan nama jurusan wajib diisi.", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    if not re.fullmatch(r"\d{2,10}", kode_baru):
        flash("Kode jurusan harus berupa angka 2-10 digit dan menjaga leading zero (contoh: 041104).", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    if kode_baru != kode_lama and Jurusan.objects(kode_jurusan=kode_baru).first():
        flash(f"Kode jurusan {kode_baru} sudah dipakai jurusan lain.", "warning")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    jurusan.kode_jurusan = kode_baru
    jurusan.nama_jurusan = nama_jurusan
    jurusan.jenjang = jenjang
    jurusan.is_active = is_active
    jurusan.updated_at = utc_now_naive()
    try:
        jurusan.save()
    except NotUniqueError:
        flash("Kode jurusan sudah digunakan.", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))
    except ValidationError:
        flash("Data jurusan tidak valid.", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    # Jika kode berubah, sinkronkan referensi mahasiswa (data master). Log parkir
    # tetap historis apa adanya; tampilan fallback akan menandai kode lama.
    if kode_baru != kode_lama:
        Mahasiswa.objects(kode_jurusan=kode_lama).update(set__kode_jurusan=kode_baru)

    flash(f"Jurusan {nama_jurusan} ({kode_baru}) berhasil diperbarui.", "success")
    return redirect(url_for("dashboard.admin_mahasiswa"))


@dashboard_bp.route("/admin/jurusan/hapus", methods=["POST"])
@login_required
@role_required("admin")
def hapus_jurusan():
    kode_jurusan = normalisasi_kode_jurusan(request.form.get("kode_jurusan", ""))
    jurusan = Jurusan.objects(kode_jurusan=kode_jurusan).first()
    if not jurusan:
        flash("Data jurusan tidak ditemukan.", "error")
        return redirect(url_for("dashboard.admin_mahasiswa"))

    # Aman untuk data real: jangan blokir karena riwayat; riwayat akan fallback.
    jurusan.delete()
    flash(
        f"Jurusan {kode_jurusan} dihapus dari master. Data riwayat lama tetap aman dan akan tampil sebagai 'Belum Terdaftar ({kode_jurusan})' bila belum dipetakan.",
        "warning",
    )
    return redirect(url_for("dashboard.admin_mahasiswa"))

@dashboard_bp.route("/admin/mahasiswa/import-csv", methods=["POST"])
@api_login_required
@api_role_required("admin")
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
                    "message": "Header CSV harus berisi kolom: npm, nama (opsional: kode_jurusan)",
                }
            ),
            400,
        )

    berhasil, dilewati, errors = 0, 0, []
    seen = set()

    for idx, row in enumerate(reader, start=2):
        npm = (row.get("npm") or "").strip()
        nama = (row.get("nama") or "").strip()
        kode_jurusan = normalisasi_kode_jurusan(row.get("kode_jurusan") or row.get("kode jurusan") or "")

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

        if kode_jurusan and not re.fullmatch(r"\d{2,10}", kode_jurusan):
            dilewati += 1
            errors.append(
                {"baris": idx, "alasan": f"Kode jurusan '{kode_jurusan}' tidak valid (harus angka 2-10 digit)"}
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
            # Legacy field `nomor` tidak dipakai untuk jurusan.
            Mahasiswa(
                npm=npm,
                nama=nama,
                kode_jurusan=kode_jurusan,
                nomor="",
                aktif=True,
            ).save()
            seen.add(npm)
            berhasil += 1
        except Exception:
            current_app.logger.exception(
                "Gagal menyimpan mahasiswa CSV baris %s", idx
            )
            dilewati += 1
            errors.append({"baris": idx, "alasan": "Gagal menyimpan data."})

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
@api_login_required
@api_role_required("admin")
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
    except Exception:
        current_app.logger.exception("Gagal memproses OCR")
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Gagal memproses gambar. Coba gambar lain.",
                }
            ),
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
@api_login_required
@api_role_required("admin")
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
        except Exception:
            current_app.logger.exception(
                "Gagal menyimpan hasil OCR baris %s", i
            )
            dilewati += 1
            errors.append({"baris": i, "alasan": "Gagal menyimpan data."})

    return jsonify(
        {
            "success": True,
            "berhasil": berhasil,
            "dilewati": dilewati,
            "errors": errors,
        }
    )
