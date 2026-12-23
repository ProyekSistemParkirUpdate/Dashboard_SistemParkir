r"""Seed/audit master jurusan (idempotent, aman untuk data real).

Mode default adalah --dry-run (tidak menulis DB).
Untuk menerapkan perubahan, jalankan dengan --apply.

Contoh (PowerShell):
  .venv\Scripts\python.exe scripts/seed_jurusan.py --dry-run
  .venv\Scripts\python.exe scripts/seed_jurusan.py --apply
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app import create_app
from app.models.db_models import (
    Jurusan,
    Mahasiswa,
    ParkirLog,
    normalisasi_kode_jurusan,
    utc_now_naive,
)

# HANYA data yang dikonfirmasi user. Jangan menambah kode lain tanpa konfirmasi.
SEED_JURUSAN = [
    {
        "kode_jurusan": "041104",
        "nama_jurusan": "D4 Teknik Informatika",
        "jenjang": "D4",
        "is_active": True,
    },
]


def _audit_kode_parkir_log():
    counts = Counter()
    kosong = 0
    for log in ParkirLog.objects.only("nomor"):
        kode = normalisasi_kode_jurusan(getattr(log, "nomor", ""))
        if not kode:
            kosong += 1
            continue
        counts[kode] += 1
    return counts, kosong


def _audit_kode_mahasiswa():
    counts = Counter()
    kosong = 0
    for mhs in Mahasiswa.objects.only("kode_jurusan", "nomor"):
        kode = normalisasi_kode_jurusan(getattr(mhs, "kode_jurusan", ""))
        if not kode:
            # jangan pakai legacy nomor sebagai kode jurusan; hanya laporkan kosong
            kosong += 1
            continue
        counts[kode] += 1
    return counts, kosong


def jalankan(*, apply: bool) -> int:
    app = create_app()
    with app.app_context():
        master = {
            normalisasi_kode_jurusan(j.kode_jurusan): j
            for j in Jurusan.objects.only("kode_jurusan", "nama_jurusan", "jenjang", "is_active")
        }

        print("=== AUDIT MASTER JURUSAN ===")
        print(f"Mode: {'APPLY' if apply else 'DRY-RUN'}")
        print(f"Jumlah master jurusan saat ini: {len(master)}")
        print(f"Jumlah seed dikonfirmasi: {len(SEED_JURUSAN)}")

        for item in SEED_JURUSAN:
            kode = normalisasi_kode_jurusan(item["kode_jurusan"])
            nama = item["nama_jurusan"].strip()
            existing = master.get(kode)
            if existing is None:
                print(f"[SEED] AKAN TAMBAH: {kode} -> {nama}")
                if apply:
                    Jurusan(
                        kode_jurusan=kode,
                        nama_jurusan=nama,
                        jenjang=(item.get("jenjang") or "").strip(),
                        is_active=bool(item.get("is_active", True)),
                        created_at=utc_now_naive(),
                        updated_at=utc_now_naive(),
                    ).save()
                    print(f"[SEED] DITAMBAH: {kode}")
            else:
                perubahan = []
                if (existing.nama_jurusan or "").strip() != nama:
                    perubahan.append("nama_jurusan")
                if (existing.jenjang or "").strip() != (item.get("jenjang") or "").strip():
                    perubahan.append("jenjang")
                if bool(existing.is_active) != bool(item.get("is_active", True)):
                    perubahan.append("is_active")
                if perubahan:
                    print(f"[SEED] AKAN UPDATE {kode}: {', '.join(perubahan)}")
                    if apply:
                        existing.nama_jurusan = nama
                        existing.jenjang = (item.get("jenjang") or "").strip()
                        existing.is_active = bool(item.get("is_active", True))
                        existing.updated_at = utc_now_naive()
                        existing.save()
                        print(f"[SEED] DIUPDATE: {kode}")
                else:
                    print(f"[SEED] SUDAH SESUAI: {kode} -> {nama}")

        # refresh master setelah apply
        master_codes = {
            normalisasi_kode_jurusan(j.kode_jurusan)
            for j in Jurusan.objects.only("kode_jurusan")
            if normalisasi_kode_jurusan(j.kode_jurusan)
        }

        log_counts, log_kosong = _audit_kode_parkir_log()
        mhs_counts, mhs_kosong = _audit_kode_mahasiswa()

        print("\n=== AUDIT PARKIR_LOG.nomor (kode jurusan dari QR) ===")
        print(f"Record dengan kode kosong: {log_kosong}")
        belum_terdaftar = {k: v for k, v in log_counts.items() if k not in master_codes}
        print(f"Kode unik ditemukan: {len(log_counts)}")
        print(f"Kode belum terdaftar: {len(belum_terdaftar)}")
        for kode, jumlah in sorted(belum_terdaftar.items(), key=lambda kv: (-kv[1], kv[0])):
            print(f"  - {kode}: {jumlah} record")

        print("\n=== AUDIT MAHASISWA.kode_jurusan ===")
        print(f"Mahasiswa dengan kode_jurusan kosong: {mhs_kosong}")
        mhs_belum = {k: v for k, v in mhs_counts.items() if k not in master_codes}
        print(f"Kode unik ditemukan: {len(mhs_counts)}")
        print(f"Kode belum terdaftar: {len(mhs_belum)}")
        for kode, jumlah in sorted(mhs_belum.items(), key=lambda kv: (-kv[1], kv[0])):
            print(f"  - {kode}: {jumlah} mahasiswa")

        if not apply:
            print("\nDry-run selesai. Tidak ada data yang ditulis.")
            print("Untuk menerapkan seed master jurusan yang dikonfirmasi, jalankan dengan --apply.")
        else:
            print("\nApply selesai. Hanya master Jurusan yang di-upsert; data parkir_log/mahasiswa tidak dihapus.")
        return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Seed/audit master jurusan (default: dry-run)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Audit tanpa menulis DB (default)")
    mode.add_argument("--apply", action="store_true", help="Terapkan seed master jurusan yang dikonfirmasi")
    args = parser.parse_args(argv)
    return jalankan(apply=bool(args.apply))


if __name__ == "__main__":
    raise SystemExit(main())
