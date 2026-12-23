// =====================================================
// SOCKET.IO CLIENT — REALTIME DASHBOARD PARKIR
// =====================================================
const socket = io();
const tbody = document.getElementById("riwayat-body");

const STATUS_WARNA = {
    MASUK: "text-green-600",
    KELUAR: "text-blue-600",
};

function createHistoryRow(data) {
    // Whitelist warna status — nilai dari server tidak pernah masuk class mentah
    const warna = STATUS_WARNA[data.status] || "text-blue-600";
    const row = document.createElement("tr");
    row.dataset.key = `${data.id || (data.npm + '-' + data.status + '-' + data.waktu)}`;

    const selWaktu = document.createElement("td");
    selWaktu.className = "px-3 py-3 border-t";
    selWaktu.textContent = data.waktu;

    const selStatus = document.createElement("td");
    selStatus.className = `px-3 py-3 border-t font-semibold ${warna}`;
    selStatus.textContent = data.status;

    const selNpm = document.createElement("td");
    selNpm.className = "px-3 py-3 border-t";
    selNpm.textContent = data.npm;

    const selNama = document.createElement("td");
    selNama.className = "px-3 py-3 border-t";
    selNama.textContent = data.nama;

    // Nama jurusan dari server dirender aman via textContent (anti DOM XSS).
    const selJurusan = document.createElement("td");
    selJurusan.className = "px-3 py-3 border-t";
    selJurusan.textContent = data.nama_jurusan || "-";
    if (data.kode_jurusan) {
        selJurusan.title = `Kode: ${data.kode_jurusan}`;
    }

    const selDurasi = document.createElement("td");
    selDurasi.className = "px-3 py-3 border-t";
    selDurasi.textContent = data.durasi;

    row.append(selWaktu, selStatus, selNpm, selNama, selJurusan, selDurasi);
    return row;
}

function formatCurrentTime() {
    return new Date().toLocaleTimeString("id-ID", {
        hour: "2-digit",
        minute: "2-digit",
    });
}

// =====================================================
// STATE STATISTIK (FRONTEND — MENETAP)
// =====================================================
const scanState = {
    total: 0,
    masuk: 0,
    keluar: 0,
    invalid: 0
};

// =====================================================
// HELPER RENDER STATISTIK
// =====================================================
function renderScanStats() {
    const total = document.getElementById("total-scan");
    const masuk = document.getElementById("scan-masuk");
    const keluar = document.getElementById("scan-keluar");
    const invalid = document.getElementById("scan-invalid");

    if (!total) return;

    total.textContent = scanState.total;
    masuk.textContent = scanState.masuk;
    keluar.textContent = scanState.keluar;
    invalid.textContent = scanState.invalid;
}

// =====================================================
// LOAD STATISTIK AWAL DARI /api/v1/dashboard/summary
// =====================================================
function muatSummary() {
    if (!document.getElementById("total-scan")) return Promise.resolve();
    return fetch("/api/v1/dashboard/summary", { credentials: "same-origin" })
        .then(res => res.json())
        .then(result => {
            const data = result.data || {};
            scanState.total = data.total_scan_hari_ini ?? scanState.total;
            scanState.masuk = data.masuk_hari_ini ?? scanState.masuk;
            scanState.keluar = data.keluar_hari_ini ?? scanState.keluar;
            renderScanStats();
        })
        .catch(err => console.error("Gagal load summary dashboard:", err));
}

if (document.getElementById("total-scan")) {
    muatSummary();
}

// =====================================================
// LOAD DATA AWAL DARI MONGODB (PERSISTEN)
// =====================================================
function muatLatest() {
    if (!tbody) return Promise.resolve();
    return fetch("/api/v1/dashboard/latest?limit=20", { credentials: "same-origin" })
        .then(res => res.json())
        .then(result => {
            const rows = Array.isArray(result.data) ? result.data : [];
            tbody.replaceChildren();
            rows.forEach(item => {
                // Adaptasi schema /api/v1/latest ke bentuk baris riwayat.
                const waktuMasuk = item.waktu_masuk
                    ? new Date(item.waktu_masuk).toLocaleTimeString("id-ID", {
                          hour: "2-digit",
                          minute: "2-digit",
                      })
                    : "-";
                tbody.appendChild(createHistoryRow({
                    id: item.id,
                    waktu: waktuMasuk,
                    status: (item.status || "").toUpperCase(),
                    npm: item.npm,
                    nama: item.nama,
                    kode_jurusan: item.kode_jurusan,
                    nama_jurusan: item.nama_jurusan,
                    durasi: item.durasi,
                }));
            });
        })
        .catch(err => console.error("Gagal load riwayat:", err));
}

if (tbody) {
    muatLatest();
}

// =====================================================
// REALTIME UPDATE (SCAN BARU)
// =====================================================
socket.on("qr_update", (data) => {
    if (!tbody) return;
    if (!["MASUK", "KELUAR"].includes(data.status)) return;

    const key = `${data.id || (data.npm + '-' + data.status + '-' + data.waktu)}`;
    if (document.querySelector(`[data-key="${key}"]`)) return;

    tbody.prepend(createHistoryRow(data));
});

// =====================================================
// STATISTIK DASHBOARD (DARI BACKEND — AUTHORITATIVE)
// =====================================================
socket.on("parkir_stats", data => {
    // Kontrak payload identik dengan get_dashboard_stats() di backend.
    scanState.total = data.total_scan_hari_ini ?? scanState.total;
    scanState.masuk = data.masuk_hari_ini ?? scanState.masuk;
    scanState.keluar = data.keluar_hari_ini ?? scanState.keluar;
    scanState.invalid = data.invalid ?? scanState.invalid;

    renderScanStats();
});

// =====================================================
// STATUS SISTEM + LOG AKTIVITAS
// =====================================================
const systemStatusEl = document.getElementById("system-status");
const activityLogEl = document.getElementById("activity-log");

function addActivityLog(iconBg, icon, title, desc, titleColor) {
    if (!activityLogEl) return;

    const time = formatCurrentTime();

    const div = document.createElement("div");
    div.className = "flex items-start gap-3";

    const ikonWrap = document.createElement("div");
    ikonWrap.className = `${iconBg} p-2 rounded-full ${titleColor}`;

    const ikon = document.createElement("i");
    ikon.className = `${icon} text-xs`;
    ikonWrap.appendChild(ikon);

    const teksWrap = document.createElement("div");

    const judul = document.createElement("p");
    judul.className = `font-semibold ${titleColor}`;
    judul.textContent = title;

    const keterangan = document.createElement("p");
    keterangan.className = "text-xs text-gray-500";
    keterangan.textContent = `${desc} • ${time}`;

    teksWrap.append(judul, keterangan);
    div.append(ikonWrap, teksWrap);

    activityLogEl.prepend(div);

    if (activityLogEl.children.length > 6) {
        activityLogEl.removeChild(activityLogEl.lastChild);
    }
}

// =====================================================
// DROPDOWN NOTIFIKASI
// =====================================================
const notifBtn = document.getElementById("notifBtn");
const notifDropdown = document.getElementById("notifDropdown");
const notifList = document.getElementById("notifList");
const notifCount = document.getElementById("notifCount");

let unreadNotif = 0;

notifBtn?.addEventListener("click", () => {
    notifDropdown.classList.toggle("hidden");
    unreadNotif = 0;
    updateNotifCount();
});

function updateNotifCount() {
    if (!notifCount) return;

    if (unreadNotif > 0) {
        notifCount.classList.remove("hidden");
        notifCount.innerText = unreadNotif;
    } else {
        notifCount.classList.add("hidden");
    }
}

const NOTIF_STORAGE_KEY = "ulbiparkir-notifications";
const NOTIF_MAX_STORAGE = 20;

function _preferensiAktif(key) {
    try {
        return localStorage.getItem(key) !== "false";
    } catch (error) {
        return true;
    }
}

function _buatItemNotifikasi(title, desc, color, time) {
    const li = document.createElement("li");
    li.className = "px-4 py-3 border-b hover:bg-blue-50";

    const judul = document.createElement("div");
    judul.className = `font-semibold ${color}`;
    judul.textContent = title;

    const keterangan = document.createElement("div");
    keterangan.className = "text-xs text-gray-500";
    keterangan.textContent = `${desc} • ${time}`;

    li.append(judul, keterangan);
    return li;
}

function _simpanNotifikasi(notifikasi) {
    try {
        const tersimpan = JSON.parse(
            sessionStorage.getItem(NOTIF_STORAGE_KEY) || "[]"
        );
        const daftar = Array.isArray(tersimpan) ? tersimpan : [];
        daftar.unshift(notifikasi);
        sessionStorage.setItem(
            NOTIF_STORAGE_KEY,
            JSON.stringify(daftar.slice(0, NOTIF_MAX_STORAGE))
        );
    } catch (error) {}
}

function _muatNotifikasiTersimpan() {
    if (!notifList) return;
    try {
        const tersimpan = JSON.parse(
            sessionStorage.getItem(NOTIF_STORAGE_KEY) || "[]"
        );
        if (!Array.isArray(tersimpan)) return;
        tersimpan.slice(0, NOTIF_MAX_STORAGE).forEach(item => {
            notifList.appendChild(
                _buatItemNotifikasi(item.title, item.desc, item.color, item.time)
            );
        });
    } catch (error) {}
}

function addNotification(title, desc, color, kategori) {
    if (!notifList) return;

    if (kategori === "aktivitas" && !_preferensiAktif("notifAktivitas")) return;
    if (kategori === "ditolak" && !_preferensiAktif("notifDitolak")) return;

    const time = formatCurrentTime();
    notifList.prepend(_buatItemNotifikasi(title, desc, color, time));
    _simpanNotifikasi({ title, desc, color, time, kategori: kategori || "" });
    unreadNotif++;
    updateNotifCount();
}

_muatNotifikasiTersimpan();

// =====================================================
// EVENT STATUS QR (REALTIME)
// =====================================================
function setSystemStatus(warnaDot, pesan) {
    if (!systemStatusEl) return;
    systemStatusEl.textContent = "";

    const dot = document.createElement("span");
    dot.className = `w-2.5 h-2.5 rounded-full ${warnaDot}`;

    systemStatusEl.append(dot, document.createTextNode(pesan));
}

socket.on("qr_status", (data) => {
    // Jangan return dini: notifikasi & log harus tetap bekerja di halaman
    // tanpa elemen #system-status. setSystemStatus() sendiri sudah guard.
    switch (data.status) {
        case "READY":
            setSystemStatus("bg-blue-500", "Perangkat siap digunakan");
            addActivityLog(
                "bg-blue-100",
                "bx bx-video",
                "Kamera Aktif",
                "ESP32 siap digunakan",
                "text-blue-700"
            );
            addNotification("Perangkat siap", "Sistem siap digunakan", "text-blue-700", "aktivitas");
            break;

        case "INVALID":
            const keteranganInvalid = data.nama
                ? `${data.nama} (${data.nama_jurusan || "-"})`
                : "Scan ditolak";
            setSystemStatus("bg-red-500", "QR tidak valid");
            addActivityLog(
                "bg-red-100",
                "bx bx-error-circle",
                "QR Tidak Valid",
                keteranganInvalid,
                "text-red-600"
            );
            addNotification(
                "QR tidak valid",
                keteranganInvalid,
                "text-red-600",
                "ditolak"
            );

            // STATISTIK
            scanState.total++;
            scanState.invalid++;
            renderScanStats();
            break;

        case "VALID":
            scanState.total++;

            if (data.aksi === "MASUK") {
                scanState.masuk++;
                setSystemStatus("bg-green-500", "Kendaraan masuk");
                const keteranganMasuk = `${data.nama} (${data.nama_jurusan || "-"})`;
                addActivityLog(
                    "bg-green-100",
                    "bx bx-log-in-circle",
                    "Motor Masuk",
                    keteranganMasuk,
                    "text-green-700"
                );
                addNotification(
                    "Motor Masuk",
                    keteranganMasuk,
                    "text-green-700",
                    "aktivitas"
                );
            }

            if (data.aksi === "KELUAR") {
                scanState.keluar++;
                setSystemStatus("bg-yellow-500", "Kendaraan keluar");
                const keteranganKeluar = `${data.nama} (${data.nama_jurusan || "-"}) \u2014 ${data.durasi}`;
                addActivityLog(
                    "bg-yellow-100",
                    "bx bx-log-out-circle",
                    "Motor Keluar",
                    keteranganKeluar,
                    "text-yellow-700"
                );
                addNotification(
                    "Motor Keluar",
                    keteranganKeluar,
                    "text-yellow-700",
                    "aktivitas"
                );
            }

            renderScanStats();
            break;

        case "SCAN_TOO_FAST":
            const keteranganCepat = data.nama
                ? `${data.nama} (${data.nama_jurusan || "-"})`
                : "Cooldown aktif";
            setSystemStatus("bg-orange-500", "Scan terlalu cepat, tunggu sebentar");
            addActivityLog(
                "bg-orange-100",
                "bx bx-timer",
                "Scan Terlalu Cepat",
                keteranganCepat,
                "text-orange-600"
            );
            addNotification(
                "Scan terlalu cepat",
                keteranganCepat,
                "text-orange-600",
                "ditolak"
            );

            scanState.total++;
            scanState.invalid++;
            renderScanStats();
            break;

        case "PARKIR_PENUH":
            const keteranganPenuh = data.nama
                ? `${data.nama} (${data.nama_jurusan || "-"})`
                : "Kapasitas parkir sudah penuh";
            setSystemStatus("bg-red-500", "Parkir penuh");
            addActivityLog(
                "bg-red-100",
                "bx bx-error-circle",
                "Parkir Penuh",
                keteranganPenuh,
                "text-red-600"
            );
            addNotification(
                "Parkir penuh",
                keteranganPenuh,
                "text-red-600",
                "ditolak"
            );

            scanState.total++;
            scanState.invalid++;
            renderScanStats();
            break;

        case "DUPLICATE_QR":
            // Retransmisi MQTT QoS1 / pengiriman ulang event yang sama:
            // transaksi sudah diproses sekali, jangan tambah statistik.
            setSystemStatus("bg-blue-500", "Scan duplikat (sudah diproses)");
            addActivityLog(
                "bg-blue-100",
                "bx bx-refresh",
                "Scan Duplikat",
                data.nama ? `${data.nama} (${data.nama_jurusan || "-"})` : "Event sudah diproses",
                "text-blue-700"
            );
            break;

        case "SERVER_ERROR":
            // Kegagalan DB/sementara: bukan QR invalid, pengguna boleh scan ulang.
            setSystemStatus("bg-red-500", "Gangguan server, coba scan ulang");
            addActivityLog(
                "bg-red-100",
                "bx bx-error",
                "Gangguan Server",
                data.nama ? `${data.nama} (${data.nama_jurusan || "-"})` : "Gagal memproses scan",
                "text-red-600"
            );
            addNotification(
                "Gangguan server",
                "Scan gagal diproses, silakan coba lagi",
                "text-red-600",
                "ditolak"
            );
            break;

        case "TIMEOUT":
            // Tidak ada QR terbaca -> nama_jurusan bernilai "-".
            addNotification(
                "QR tidak terbaca",
                data.message || "Tidak ada QR terdeteksi selama 15 detik",
                "text-orange-600",
                "ditolak"
            );
            break;
    }
});

// =====================================================
// AUTO CLOSE DROPDOWN
// =====================================================
document.addEventListener("click", (e) => {
    if (!notifBtn || !notifDropdown) return;

    if (!notifBtn.contains(e.target) && !notifDropdown.contains(e.target)) {
        notifDropdown.classList.add("hidden");
    }
});

// =====================================================
// STATUS KONEKSI SOCKET
// =====================================================
let socketSudahTerhubung = false;

socket.on("connect", () => {
    console.log("🔌 Socket.IO connected:", socket.id);

    // Reconnect setelah putus: sinkronkan ulang statistik & riwayat terbaru.
    // Koneksi pertama dilewati karena load awal sudah berjalan saat halaman dibuka.
    if (socketSudahTerhubung) {
        muatSummary();
        muatLatest();
    }
    socketSudahTerhubung = true;
});

socket.on("disconnect", () => {
    console.log("🔌 Socket.IO disconnected");
});
