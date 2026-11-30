# seed_mahasiswa.py
from app import create_app
from app.models.db_models import Mahasiswa

app = create_app()

with app.app_context():
    data_mahasiswa = [
        {"nomor": "041104", "npm": "714240001", "nama": "AFFIFAH PUTRI DEZA"},
        {"nomor": "041104", "npm": "714240002", "nama": "NADI AZZADA AKBAR"},
        {"nomor": "041104", "npm": "714240003", "nama": "ZAHRA RAMANAYSHILLA SOPIAN"},
        {"nomor": "041104", "npm": "714240004", "nama": "MUHAMMAD FARIS RODJA"},
        {"nomor": "041104", "npm": "714240005", "nama": "ALIF SATRIA RAGHIB"},
        {"nomor": "041104", "npm": "714240006", "nama": "MUHAMMAD RASHID AL SAVERO"},
        {"nomor": "041104", "npm": "714240007", "nama": "FAIDIL ZAHPAR"},
        {"nomor": "041104", "npm": "714240008", "nama": "MUHAMMAD ARIF RIVALDI"},
        {"nomor": "041104", "npm": "714240010", "nama": "DZAKWAN ARYA JOUZA RENDYANA"},
        {"nomor": "041104", "npm": "714240011", "nama": "ALIFYA AZZAHRA"},
        {
            "nomor": "041104",
            "npm": "714240012",
            "nama": "SAMSHI YUDHA PRATAMA NUR ISLAM",
        },
        {"nomor": "041104", "npm": "714240013", "nama": "MOHAMMAD ISA WIDIANTO"},
        {"nomor": "041104", "npm": "714240014", "nama": "AL YASMIN ASSA’DIYAH"},
        {"nomor": "041104", "npm": "714240015", "nama": "ADITYA FIRMANSYAH"},
        {"nomor": "041104", "npm": "714240041", "nama": "RADITYA RIZKI RAHARJA"},
        {"nomor": "041104", "npm": "714240048", "nama": "KEYLA SUN"},
        {"nomor": "041104", "npm": "714240049", "nama": "MUHAMMAD RADHI RABBANI"},
        {"nomor": "041104", "npm": "714240050", "nama": "RIDWAN HAKIM RAMADHAN"},
        {"nomor": "041104", "npm": "714240051", "nama": "RAFLI PUTRA PRATAMA"},
        {"nomor": "041104", "npm": "714240052", "nama": "ZAHRA NUR’AZIJAH LUTFIANI"},
        {"nomor": "041104", "npm": "714240064", "nama": "SAMUEL RO ITAN SIDABUTAR"},
        {
            "nomor": "041104",
            "npm": "714240066",
            "nama": "MOCHAMMAD RAIHAN HAMDAN AL FARUQ",
        },
        {"nomor": "041104", "npm": "714240016", "nama": "UGI SUGIMAN RAHMATULLAH"},
        {"nomor": "041104", "npm": "714240017", "nama": "ZAHRA SABILA"},
        {
            "nomor": "041104",
            "npm": "714240020",
            "nama": "SAMUEL HARRY PRIATNO LUMBANTORUAN",
        },
        {"nomor": "041104", "npm": "714240021", "nama": "REVANIA ZAHRANI RAMADEANI"},
        {"nomor": "041104", "npm": "714240022", "nama": "HAIKAL ADITAMA TURAH"},
        {"nomor": "041104", "npm": "714240025", "nama": "MUHAMMAD AZI TRIYADI"},
        {"nomor": "041104", "npm": "714240026", "nama": "FARHAN MALIK IBRAHIM"},
        {"nomor": "041104", "npm": "714240027", "nama": "ABDULLAH AVEROUSE IBNU SINA"},
        {"nomor": "041104", "npm": "714240028", "nama": "YONALDI ERNANDA PUTRO"},
        {"nomor": "041104", "npm": "714240030", "nama": "WAHYU ANDIKA TRISTIANTO"},
        {
            "nomor": "041104",
            "npm": "714240043",
            "nama": "MOCHAMAD FARIZAL TRYVAVALI GUNAWAN",
        },
        {"nomor": "041104", "npm": "714240053", "nama": "MUHAMAD MAULANA FEBRIAN"},
        {"nomor": "041104", "npm": "714240054", "nama": "FIQRY FIRMANSYAH"},
        {"nomor": "041104", "npm": "714240055", "nama": "MOCHAMAD ANDIKA RIZKIA"},
        {"nomor": "041104", "npm": "714240056", "nama": "ISMI NABILAH"},
        {"nomor": "041104", "npm": "714240057", "nama": "RAHMA AULIA KHOIRUNNISA"},
        {"nomor": "041104", "npm": "714240063", "nama": "MOCHAMMAD RENDRA ADITYA"},
        {"nomor": "041104", "npm": "714240042", "nama": "BAGAS AGUNG WIYONO"},
        {"nomor": "041104", "npm": "714240046", "nama": "FATIMAH AZZAHRA NUR FAIDAH"},
        {"nomor": "041104", "npm": "714240045", "nama": "HASAN ZUBEIR POHAN"},
        {"nomor": "041104", "npm": "714240024", "nama": "MHD BAIHAQI SIREGAR"},
        {"nomor": "041104", "npm": "714240032", "nama": "MOCHAMMAD FAUZI NUR FADILAH"},
        {"nomor": "041104", "npm": "714240044", "nama": "MUHAMAD RIFAIDI"},
        {"nomor": "041104", "npm": "714240060", "nama": "MUHAMMAD BAGUS TRI ATMAJA"},
        {"nomor": "041104", "npm": "714240062", "nama": "MUHAMMAD MALIK NUR"},
        {"nomor": "041104", "npm": "714240033", "nama": "NANDA SEPTIANA RAMADHANI"},
        {"nomor": "041104", "npm": "714240038", "nama": "NAWAL HAROMAEN"},
        {"nomor": "041104", "npm": "714240059", "nama": "RAFLI MOCHAMAD RAMADHAN"},
        {"nomor": "041104", "npm": "714240047", "nama": "RICHARD FIRMANSYAH"},
        {"nomor": "041104", "npm": "714240035", "nama": "WA ODE NUR ALIA"},
        {"nomor": "041104", "npm": "714240036", "nama": "ZIDAN ARDIANSYAH"},
        {"nomor": "041104", "npm": "714240061", "nama": "ZIDAN HAIRRA RAMADHAN"},
        # Tambahkan mahasiswa lain di sini:
        # {"nomor": "041105", "npm": "714240033", "nama": "NAMA MAHASISWA 2"},
    ]

    for d in data_mahasiswa:
        existing = Mahasiswa.objects(npm=d["npm"]).first()
        if existing:
            print(f"⏭️  {d['npm']} - {d['nama']} sudah ada, skip")
            continue

        Mahasiswa(
            npm=d["npm"],
            nama=d["nama"],
            nomor=d.get("nomor", ""),
            aktif=True,
        ).save()
        print(f"✅ {d['npm']} - {d['nama']} ditambahkan")

    print(f"\nTotal mahasiswa di DB: {Mahasiswa.objects.count()}")
