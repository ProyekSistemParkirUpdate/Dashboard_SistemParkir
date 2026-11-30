# app/models/db_models.py

from datetime import datetime
from mongoengine import (
    Document,
    StringField,
    EmailField,
    DateTimeField,
    BooleanField,
)


class User(Document):
    username = StringField(required=True, unique=True)
    email = StringField(required=True, unique=True)
    password = StringField(required=True)
    role = StringField(default="petugas")  # atau "admin"

    meta = {"collection": "user"}


class ParkirLog(Document):
    nomor = StringField()
    npm = StringField(required=True)  # dari QR
    nama = StringField()  # dari QR
    waktu_masuk = DateTimeField()
    waktu_keluar = DateTimeField()
    status = StringField(choices=("masuk", "keluar"), required=True)

    meta = {"collection": "parkir_log"}


class Mahasiswa(Document):
    npm = StringField(required=True, unique=True)
    nama = StringField(required=True)
    nomor = StringField()  # nomor kartu/QR (misal "041104")
    aktif = BooleanField(default=True)
    created_at = DateTimeField(default=datetime.utcnow)

    meta = {
        "collection": "mahasiswa",
        "indexes": ["npm"],
    }
