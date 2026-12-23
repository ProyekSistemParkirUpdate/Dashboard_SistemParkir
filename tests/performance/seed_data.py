"""Seed data sintetis untuk benchmark (CHK-033).

Membuat mahasiswa uji (NPM awalan 888xxxxxxx) beserta parkir_log historis
yang tersebar dalam 7 hari terakhir, agar query analitik agregasi
(CHK-018) terukur pada data multi-hari/multi-jam.

Contoh:
    python tests/performance/seed_data.py --count 5000
    python tests/performance/seed_data.py --cleanup
"""

import argparse
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app import create_app  # noqa: E402
from app.models.db_models import Mahasiswa, ParkirLog, utc_now_naive  # noqa: E402

PREFIX = "888"


def npm_untuk(i):
    return f"{PREFIX}{i:07d}"


def seed(count):
    now = utc_now_naive()
    mahasiswa = []
    logs = []
    for i in range(count):
        npm = npm_untuk(i)
        mahasiswa.append(
            Mahasiswa(npm=npm, nama=f"Mahasiswa Bench {i}", nomor="", aktif=True)
        )
        waktu_masuk = now - timedelta(
            days=i % 7, hours=i % 24, minutes=i % 60, seconds=i % 60
        )
        if i % 2 == 0:
            logs.append(
                ParkirLog(
                    nomor=f"B{i:05d}", npm=npm, nama=f"Mahasiswa Bench {i}",
                    waktu_masuk=waktu_masuk,
                    waktu_keluar=waktu_masuk + timedelta(minutes=30),
                    status="keluar",
                )
            )
        else:
            logs.append(
                ParkirLog(
                    nomor=f"B{i:05d}", npm=npm, nama=f"Mahasiswa Bench {i}",
                    waktu_masuk=waktu_masuk, waktu_keluar=None, status="masuk",
                )
            )

    # insert massal per dokumen; MongoEngine Document.insert ada untuk list.
    try:
        Mahasiswa.objects(npm__startswith=PREFIX).delete()
        ParkirLog.objects(npm__startswith=PREFIX).delete()
        Mahasiswa.objects.insert(mahasiswa, load_bulk=False)
        ParkirLog.objects.insert(logs, load_bulk=False)
    except Exception:
        for m in mahasiswa:
            m.save()
        for log in logs:
            log.save()
    print(f"Seed selesai: {len(mahasiswa)} mahasiswa, {len(logs)} parkir_log (prefix NPM {PREFIX}).")


def cleanup():
    ParkirLog.objects(npm__startswith=PREFIX).delete()
    Mahasiswa.objects(npm__startswith=PREFIX).delete()
    print("Seed data benchmark dibersihkan.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=5000)
    parser.add_argument("--cleanup", action="store_true")
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        if args.cleanup:
            cleanup()
        else:
            seed(args.count)


if __name__ == "__main__":
    main()
