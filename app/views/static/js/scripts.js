
document.addEventListener("DOMContentLoaded", function () {

// ==========================================
// 1. GRAFIK AKSES HARIAN
// ==========================================

const canvasGrafik = document.getElementById("grafikHarian");
const judulGrafik = document.getElementById("judulGrafik");

let chartHarian = null;

async function tampilkanGrafikHarian() {
    if (!canvasGrafik) return;

    if (typeof Chart === "undefined") {
        console.error("Chart.js belum dimuat!");
        return;
    }

    try {
        // Menggunakan API yang sama dengan halaman Grafik Harian
        const response = await fetch(
            "/api/v1/dashboard/chart?days=7",
            {
                method: "GET",
                credentials: "same-origin",
                headers: {
                    "Accept": "application/json"
                }
            }
        );

        if (!response.ok) {
            throw new Error("Gagal mengambil data grafik.");
        }

        const hasil = await response.json();

        if (!hasil.success || !Array.isArray(hasil.data)) {
            throw new Error(
                hasil.message || "Format data grafik tidak valid."
            );
        }

        const data = hasil.data;

        // Format tanggal seperti halaman Grafik Harian
        const labels = data.map(item => {
            return new Date(
                item.tanggal + "T00:00:00"
            ).toLocaleDateString("id-ID", {
                day: "2-digit",
                month: "short",
                year: "numeric"
            });
        });

        const dataMasuk = data.map(item => Number(item.masuk || 0));
        const dataKeluar = data.map(item => Number(item.keluar || 0));

        // Judul grafik
        if (judulGrafik) {
            judulGrafik.textContent = "Grafik Akses 7 Hari Terakhir";
        }

        // Hapus grafik sebelumnya
        if (chartHarian) {
            chartHarian.destroy();
        }

        // Membuat grafik dengan konfigurasi yang sama
        // seperti halaman Grafik Harian
        chartHarian = new Chart(canvasGrafik, {
            type: "line",

            data: {
                labels: labels,

                datasets: [
                    {
                        label: "Kendaraan Masuk",
                        data: dataMasuk,

                        borderColor: "#22c55e",
                        backgroundColor: "rgba(34, 197, 94, 0.12)",

                        borderWidth: 2,
                        pointRadius: 2,
                        pointHoverRadius: 5,
                        pointBackgroundColor: "#22c55e",

                        fill: true,
                        tension: 0
                    },

                    {
                        label: "Kendaraan Keluar",
                        data: dataKeluar,

                        borderColor: "#3b82f6",
                        backgroundColor: "rgba(59, 130, 246, 0.10)",

                        borderWidth: 2,
                        pointRadius: 2,
                        pointHoverRadius: 5,
                        pointBackgroundColor: "#3b82f6",

                        fill: true,
                        tension: 0
                    }
                ]
            },

            options: {
                responsive: true,
                maintainAspectRatio: false,

                interaction: {
                    mode: "index",
                    intersect: false
                },

                plugins: {
                    legend: {
                        display: true,
                        position: "top",
                        align: "center",

                        labels: {
                            usePointStyle: false,
                            boxWidth: 25,
                            boxHeight: 8,
                            padding: 15,
                            font: {
                                size: 11
                            }
                        }
                    },

                    tooltip: {
                        backgroundColor: "#ffffff",
                        titleColor: "#1e3a8a",
                        bodyColor: "#475569",
                        borderColor: "#dbeafe",
                        borderWidth: 1,
                        padding: 10
                    }
                },

                scales: {
                    x: {
                        grid: {
                            display: false
                        },

                        ticks: {
                            color: "#64748b",
                            font: {
                                size: 10
                            }
                        }
                    },

                    y: {
                        beginAtZero: true,

                        ticks: {
                            precision: 0,
                            stepSize: 1,
                            color: "#64748b",
                            font: {
                                size: 10
                            }
                        },

                        grid: {
                            color: "#e5e7eb"
                        }
                    }
                }
            }
        });

    } catch (error) {
        console.error("Kesalahan grafik Dashboard:", error);

        if (judulGrafik) {
            judulGrafik.textContent = "Grafik Akses Harian";
        }
    }
}

    // Jalankan grafik
    tampilkanGrafikHarian();


    // ==========================================
    // 2. MENU NAVIGASI
    // ==========================================

    const menuToggle = document.getElementById("menu-toggle");
    const navMenu = document.querySelector("header nav");

    if (menuToggle && navMenu) {
        menuToggle.addEventListener("change", function () {
            navMenu.classList.toggle("max-md:hidden", !this.checked);
        });
    }


    // ==========================================
    // 3. LOGOUT
    // ==========================================

    const logoutBtn = document.getElementById("logout-btn");

    if (logoutBtn) {
        logoutBtn.addEventListener("click", function () {
            window.location.href = "/login";
        });
    }


    // ==========================================
    // 4. STYLE TOMBOL
    // ==========================================

    document.querySelectorAll(".btn-primary").forEach(btn => {
        btn.classList.add(
            "inline-flex",
            "items-center",
            "justify-center",
            "gap-2",
            "px-4",
            "py-3",
            "rounded-xl",
            "font-bold",
            "text-white",
            "bg-gradient-to-br",
            "from-blue-600",
            "to-blue-700",
            "shadow-md",
            "hover:shadow-lg",
            "transition-transform"
        );
    });

    document.querySelectorAll(".btn-secondary").forEach(btn => {
        btn.classList.add(
            "inline-flex",
            "items-center",
            "justify-center",
            "gap-2",
            "px-4",
            "py-3",
            "rounded-xl",
            "font-bold",
            "text-blue-900",
            "bg-white",
            "border",
            "border-blue-200",
            "shadow-md",
            "hover:shadow-lg",
            "transition-transform"
        );
    });


    // ==========================================
    // 5. FILTER DATA PARKIR
    // ==========================================

    const filterTanggal = document.getElementById("filterTanggal");
    const tabelParkir = document.getElementById("tabelParkir");

    if (filterTanggal && tabelParkir) {

        filterTanggal.addEventListener("change", async function () {

            const tanggal = this.value;

            if (!tanggal) return;

            try {
                const response = await fetch(
                    `/api/parkir?tanggal=${encodeURIComponent(tanggal)}`
                );

                if (!response.ok) {
                    throw new Error("Gagal mengambil data parkir");
                }

                const data = await response.json();

                tabelParkir.innerHTML = "";

                if (data.length === 0) {
                    tabelParkir.innerHTML = `
                        <tr>
                            <td colspan="5"
                                class="text-center text-slate-400 py-4">
                                Tidak ada data parkir pada tanggal tersebut
                            </td>
                        </tr>
                    `;
                    return;
                }

                data.forEach((row, index) => {

                    const tr = document.createElement("tr");
                    tr.className = "border-b";

                    const values = [
                        index + 1,
                        row.kode_kendaraan,
                        row.waktu_masuk,
                        row.waktu_keluar ?? "-",
                        row.status
                    ];

                    values.forEach((value, i) => {
                        const td = document.createElement("td");

                        td.className = "px-3 py-2";
                        td.textContent = value ?? "-";

                        if (i === 4) {
                            td.classList.add(
                                row.status === "IN"
                                    ? "text-green-600"
                                    : "text-red-600",
                                "font-semibold"
                            );
                        }

                        tr.appendChild(td);
                    });

                    tabelParkir.appendChild(tr);
                });

            } catch (error) {
                console.error("Kesalahan filter:", error);

                tabelParkir.innerHTML = `
                    <tr>
                        <td colspan="5"
                            class="text-center text-red-500 py-4">
                            Gagal memuat data
                        </td>
                    </tr>
                `;
            }
        });
    }

});


// ==========================================
// 6. DOWNLOAD LAPORAN CSV
// ==========================================


const btnCSV = document.getElementById("btnCSV");

if (btnCSV) {
    btnCSV.addEventListener("click", async function () {
        const tombolAwal = btnCSV.innerHTML;

        try {
            // Nonaktifkan tombol selama proses unduhan
            btnCSV.disabled = true;
            btnCSV.innerHTML = "Memproses unduhan...";

            const params = new URLSearchParams();

            // Ambil filter tanggal riwayat jika tersedia
            const startDate = document.getElementById("start_date");
            const endDate = document.getElementById("end_date");

            // Ambil filter status dan NPM jika tersedia
            const status = document.getElementById("filterStatus");
            const npm = document.getElementById("filterNPM");

            // Ambil filter bulan dan tahun pada halaman laporan bulanan
            const bulan = document.getElementById("bulan");
            const tahun = document.getElementById("tahun");

            if (startDate?.value && endDate?.value) {
                // Halaman riwayat parkir
                params.append("start_date", startDate.value);
                params.append("end_date", endDate.value);

            } else if (bulan?.value && tahun?.value) {
                // Halaman laporan bulanan
                const bulanAngka = bulan.value.padStart(2, "0");
                const tahunAngka = tahun.value;

                const tanggalAwal = `${tahunAngka}-${bulanAngka}-01`;

                const jumlahHari = new Date(
                    Number(tahunAngka),
                    Number(bulan.value),
                    0
                ).getDate();

                const tanggalAkhir =
                    `${tahunAngka}-${bulanAngka}-${String(jumlahHari).padStart(2, "0")}`;

                params.append("start_date", tanggalAwal);
                params.append("end_date", tanggalAkhir);

            } else {
                throw new Error(
                    "Filter tanggal atau bulan dan tahun tidak ditemukan."
                );
            }

            // Tambahkan filter tambahan jika tersedia
            if (status?.value) {
                params.append("status", status.value);
            }

            if (npm?.value) {
                params.append("npm", npm.value.trim());
            }

            // Bentuk URL API
            const url = `/api/v1/riwayat/export?${params.toString()}`;
            console.log("URL export CSV:", url);

            // Panggil API Flask
            const response = await fetch(url, {
                method: "GET",
                credentials: "same-origin"
            });

            // Periksa status respons
            if (!response.ok) {
                const errorText = await response.text();

                console.error("Respons error Flask:", errorText);

                throw new Error(
                    `Gagal mengunduh CSV. Status: ${response.status}`
                );
            }

            // Pastikan respons berupa CSV
            const contentType = response.headers.get("Content-Type") || "";

            if (!contentType.toLowerCase().includes("csv")) {
                const responseText = await response.text();

                console.error("Respons bukan CSV:", responseText);

                throw new Error(
                    "Server tidak mengembalikan file CSV."
                );
            }

            // Ambil file CSV
            const blob = await response.blob();

            if (blob.size === 0) {
                throw new Error("File CSV kosong.");
            }

            // Buat URL sementara untuk unduhan
            const urlBlob = window.URL.createObjectURL(blob);
            const link = document.createElement("a");

            // Nama file berdasarkan filter
            const namaBulan = bulan
                ? bulan.value.padStart(2, "0")
                : null;

            const namaTahun = tahun
                ? tahun.value
                : null;

            link.href = urlBlob;
            link.download = namaBulan && namaTahun
                ? `laporan_parkir_${namaTahun}_${namaBulan}.csv`
                : "laporan_riwayat_parkir.csv";

            document.body.appendChild(link);
            link.click();
            link.remove();

            // Bersihkan URL sementara setelah browser memulai unduhan
            setTimeout(() => {
                window.URL.revokeObjectURL(urlBlob);
            }, 1000);

            console.log("Unduhan CSV berhasil dimulai.");

        } catch (error) {
            console.error("Kesalahan download CSV:", error);

            alert(
                "Gagal mengunduh laporan CSV. Periksa Console dan server Flask."
            );

        } finally {
            btnCSV.disabled = false;
            btnCSV.innerHTML = tombolAwal;
        }
    });
}

