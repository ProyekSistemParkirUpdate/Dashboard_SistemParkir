r"""Backfill kode_jurusan mahasiswa lama (idempotent, aman untuk data real).

KONFIRMASI USER: seluruh 55 mahasiswa existing berjurusan 041104
(D4 Teknik Informatika). Script ini HANYA mengisi Mahasiswa.kode_jurusan
yang masih kosong/tidak ada; field lain (termasuk legacy `nomor`) tidak
disentuh, dan mahasiswa yang sudah punya kode lain tidak ditimpa.

Mode default adalah --dry-run (tidak menulis DB).
Untuk menerapkan perubahan, jalankan dengan --apply setelah
`scripts/seed_jurusan.py --apply` berhasil.

Contoh (PowerShell):
  .venv\Scripts\python.exe scripts/backfill_kode_jurusan_mahasiswa.py --dry-run
  .venv\Scripts\python.exe scripts/backfill_kode_jurusan_mahasiswa.py --apply
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter

from mongoengine import Q

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app import create_app
from app.models.db_models import (
    Jurusan,
    Mahasiswa,
    normalisasi_kode_jurusan,
)

# HANYA nilai yang sudah dikonfirmasi user. Jangan mengarang kode lain.
KODE_JURUSAN_DIKONFIRMASI = "041104"

QUERY_KOSONG = (
    Q(kode_jurusan__exists=False) | Q(kode_jurusan="") | Q(kode_jurusan=None)
)


def jalankan(*, apply: bool) -> int:
    app = create_app()
    with app.app_context():
        kode = normalisasi_kode_jurusan(KODE_JURUSAN_DIKONFIRMASI)
        master = Jurusan.objects(kode_jurusan=kode).first()
        if master is None:
            print(
                f"[PERINGATAN] Master jurusan {kode} belum ada. "
                "Jalankan `scripts/seed_jurusan.py --apply` terlebih dahulu."
            )
            return 1

        target = list(Mahasiswa.objects(QUERY_KOSONG).only("id", "kode_jurusan"))
        sudah_terisi = Counter()
        for mhs in Mahasiswa.objects().only("kode_jurusan"):
            kode_ada = normalisasi_kode_jurusan(getattr(mhs, "kode_jurusan", ""))
            if kode_ada:
                sudah_terisi[kode_ada] += 1

        print("=== BACKFILL Mahasiswa.kode_jurusan ===")
        print(f"Mode: {'APPLY' if apply else 'DRY-RUN'}")
        print(f"Kode yang dikonfirmasi: {kode} -> {(master.nama_jurusan or '').strip()}")
        print(f"Mahasiswa dengan kode_jurusan kosong: {len(target)}")
        print(f"Mahasiswa dengan kode_jurusan terisi: {sum(sudah_terisi.values())}")
        for kode_ada, jumlah in sorted(sudah_terisi.items()):
            print(f"  - {kode_ada}: {jumlah} mahasiswa (tidak diubah)")

        updated = 0
        if apply:
            for mhs in target:
                # update_one($set) hanya menyentuh field kode_jurusan agar
                # perubahan konkuren pada field lain tidak tertimpa.
                hasil = Mahasiswa.objects(id=mhs.id).update_one(
                    set__kode_jurusan=kode
                )
                updated += int(bool(hasil))
            print(f"Mahasiswa diperbarui: {updated}")
            print(
                "Apply selesai. Hanya Mahasiswa.kode_jurusan kosong yang diisi; "
                "field lain dan data parkir_log tidak diubah."
            )
        else:
            print(
                f"Dry-run selesai. Akan mengisi {len(target)} mahasiswa "
                "bila dijalankan dengan --apply. Tidak ada data yang ditulis."
            )
        return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Backfill Mahasiswa.kode_jurusan (default: dry-run)"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Audit tanpa menulis DB (default)")
    mode.add_argument("--apply", action="store_true", help="Isi kode_jurusan yang masih kosong")
    args = parser.parse_args(argv)
    return jalankan(apply=bool(args.apply))


if __name__ == "__main__":
    raise SystemExit(main())
