# app/models/db_models.py

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from mongoengine import (
    Document,
    StringField,
    EmailField,
    DateTimeField,
    BooleanField,
)

ZONA_WIB = ZoneInfo("Asia/Jakarta")


def utc_now_naive():
    """Waktu UTC saat ini untuk disimpan sebagai datetime naive di MongoDB.

    Menggantikan datetime.utcnow() yang deprecated sejak Python 3.12.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


def utc_ke_wib(waktu):
    """Ubah datetime UTC naive dari MongoDB menjadi datetime WIB (aware)."""
    if not waktu:
        return None
    if waktu.tzinfo is not None:
        return waktu.astimezone(ZONA_WIB)
    return waktu.replace(tzinfo=timezone.utc).astimezone(ZONA_WIB)


def tanggal_wib_ke_utc(tanggal):
    """Ubah tanggal WIB menjadi batas awal hari UTC-naive untuk query MongoDB."""
    awal_wib = datetime.combine(tanggal, datetime.min.time(), tzinfo=ZONA_WIB)
    return awal_wib.astimezone(timezone.utc).replace(tzinfo=None)


class User(Document):
    username = StringField(required=True, unique=True)
    email = EmailField(required=True, unique=True)
    password = StringField(required=True)
    role = StringField(choices=("admin", "petugas"), default="petugas")
    foto_profil = StringField(default="")

    meta = {"collection": "user"}


def normalisasi_kode_jurusan(value):
    """Normalisasi kode jurusan: selalu string dan di-strip (leading zero dipertahankan)."""
    if value is None:
        return ""
    return str(value).strip()


def format_label_jurusan(kode_jurusan, nama_jurusan=None):
    """Format label aman untuk tampilan user.

    - kode kosong -> "-"
    - kode terdaftar -> nama jurusan
    - kode belum terdaftar -> "Belum Terdaftar (<kode>)"
    """
    kode = normalisasi_kode_jurusan(kode_jurusan)
    if not kode:
        return "-"
    nama = (nama_jurusan or "").strip()
    if nama:
        return nama
    return f"Belum Terdaftar ({kode})"


class Jurusan(Document):
    kode_jurusan = StringField(required=True, unique=True)
    nama_jurusan = StringField(required=True)
    jenjang = StringField(default="")
    is_active = BooleanField(default=True)
    created_at = DateTimeField(default=utc_now_naive)
    updated_at = DateTimeField(default=utc_now_naive)

    meta = {
        "collection": "jurusan",
        "indexes": ["kode_jurusan", "is_active"],
    }


def get_jurusan_map(kode_list=None, *, aktif_saja=False):
    """Ambil mapping kode_jurusan -> nama_jurusan untuk mencegah N+1 query.

    Args:
        kode_list: iterable kode jurusan yang ingin di-resolve. None = semua.
        aktif_saja: bila True, hanya jurusan aktif.
    """
    query = Jurusan.objects
    if aktif_saja:
        query = query.filter(is_active=True)
    if kode_list is not None:
        kode_bersih = []
        seen = set()
        for kode in kode_list:
            kode_norm = normalisasi_kode_jurusan(kode)
            if kode_norm and kode_norm not in seen:
                seen.add(kode_norm)
                kode_bersih.append(kode_norm)
        if not kode_bersih:
            return {}
        query = query.filter(kode_jurusan__in=kode_bersih)

    return {
        normalisasi_kode_jurusan(item.kode_jurusan): (item.nama_jurusan or "").strip()
        for item in query.only("kode_jurusan", "nama_jurusan")
        if normalisasi_kode_jurusan(item.kode_jurusan)
    }


def resolve_nama_jurusan(kode_jurusan, jurusan_map=None):
    """Resolve kode jurusan ke label tampilan yang aman."""
    kode = normalisasi_kode_jurusan(kode_jurusan)
    if not kode:
        return "-"
    if jurusan_map is None:
        jurusan_map = get_jurusan_map([kode])
    nama = (jurusan_map or {}).get(kode)
    if nama:
        return nama.strip()
    return f"Belum Terdaftar ({kode})"


class ParkirLog(Document):
    # Kode jurusan dari segmen-1 QR KTM (mis. "001") — BUKAN nomor
    # polisi kendaraan. Dicatat apa adanya dari QR, tidak divalidasi
    # dan tidak unik (satu kampus punya banyak kode jurusan).
    nomor = StringField()
    npm = StringField(required=True)  # dari QR
    nama = StringField()  # dari QR
    waktu_masuk = DateTimeField()
    waktu_keluar = DateTimeField()
    status = StringField(choices=("masuk", "keluar"), required=True)

    meta = {
        "collection": "parkir_log",
        "indexes": [
            ("npm", "-waktu_masuk"),
            "-waktu_masuk",
            "waktu_keluar",
            ("status", "waktu_keluar"),
        ],
    }


class Mahasiswa(Document):
    npm = StringField(required=True, unique=True)
    nama = StringField(required=True)
    # Field master data jurusan mahasiswa (aditif). Disimpan sebagai string
    # yang sudah di-strip dan menjaga leading zero (mis. "041104").
    kode_jurusan = StringField(default="")
    # LEGACY: dulu salah berlabel "Nomor Polisi". Jangan dipakai untuk
    # jurusan master mahasiswa; dipertahankan agar dokumen lama tetap terbaca.
    nomor = StringField(default="")
    aktif = BooleanField(default=True)
    created_at = DateTimeField(default=utc_now_naive)

    # npm sudah unique=True (indeks dibuat otomatis); jangan dideklarasikan ganda di indexes.
    # strict=False: toleran terhadap field aditif lama/baru saat migrasi agar
    # proses yang belum reload model tidak mematikan validasi scan.
    meta = {"collection": "mahasiswa", "strict": False}
