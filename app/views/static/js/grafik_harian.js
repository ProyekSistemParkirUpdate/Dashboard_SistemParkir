
document.addEventListener("DOMContentLoaded", () => {

    // =====================================
    // ELEMENT HTML
    // =====================================

    const totalAksesEl = document.getElementById("totalAkses");
    const totalMasukEl = document.getElementById("totalMasuk");
    const totalKeluarEl = document.getElementById("totalKeluar");

    const tanggalMulai = document.getElementById("tanggalMulai");
    const tanggalAkhir = document.getElementById("tanggalAkhir");

    const btnFilter = document.getElementById("btnFilter");
    const btnReset = document.getElementById("btnReset");

    const judulGrafik = document.getElementById("judulGrafik");
    const pesanFilter = document.getElementById("pesanFilter");

    const canvas = document.getElementById("grafikHarian");

    // Elemen notifikasi
    const toast = document.getElementById("toastNotification");
    const toastIcon = document.getElementById("toastIcon");
    const toastTitle = document.getElementById("toastTitle");
    const toastMessage = document.getElementById("toastMessage");

    let chart = null;
    let toastTimer = null;

    // =====================================
    // NOTIFIKASI
    // =====================================

    function showToast(type, title, message, duration = 3000) {

        if (!toast) return;

        clearTimeout(toastTimer);

        toast.classList.remove("hidden");

        toastTitle.textContent = title;
        toastMessage.textContent = message;

        if (type === "loading") {
            toastIcon.innerHTML =
                '<i class="bx bx-loader-alt bx-spin text-blue-600"></i>';

        } else if (type === "success") {
            toastIcon.innerHTML =
                '<i class="bx bx-check-circle text-green-600"></i>';

        } else {
            toastIcon.innerHTML =
                '<i class="bx bx-error-circle text-red-600"></i>';
        }

        if (type !== "loading") {
            toastTimer = setTimeout(() => {
                toast.classList.add("hidden");
            }, duration);
        }
    }

    // =====================================
    // FORMAT TANGGAL
    // =====================================

    function formatTanggal(tanggal) {

        return new Date(tanggal + "T00:00:00").toLocaleDateString(
            "id-ID",
            {
                day: "2-digit",
                month: "short",
                year: "numeric"
            }
        );
    }

    // =====================================
    // LOADING BUTTON
    // =====================================

    function setLoading(loading) {

        btnFilter.disabled = loading;
        btnReset.disabled = loading;

        btnFilter.classList.toggle("opacity-60", loading);
        btnFilter.classList.toggle("cursor-not-allowed", loading);

        btnReset.classList.toggle("opacity-60", loading);
        btnReset.classList.toggle("cursor-not-allowed", loading);
    }

    // =====================================
    // MEMUAT DATA GRAFIK
    // =====================================

    async function loadChart(startDate = null, endDate = null, action = "filter") {

        setLoading(true);

        showToast(
            "loading",
            "Sedang Memproses",
            action === "reset"
                ? "Mengembalikan grafik ke periode 7 hari terakhir..."
                : "Sedang mengambil data parkir..."
        );

        try {

            let url = "/api/v1/dashboard/chart";

            if (startDate && endDate) {

                const params = new URLSearchParams({
                    start_date: startDate,
                    end_date: endDate
                });

                url += "?" + params.toString();

            } else {

                url += "?days=7";
            }

            const response = await fetch(url, {
                method: "GET",
                credentials: "same-origin",
                headers: {
                    "Accept": "application/json"
                }
            });

            const result = await response.json();

            if (!response.ok || !result.success) {
                throw new Error(
                    result.message || "Gagal mengambil data grafik."
                );
            }

            const data = result.data;

            // =====================================
            // MENYIAPKAN DATA GRAFIK
            // =====================================

            const labels = data.map(item => formatTanggal(item.tanggal));

            const masuk = data.map(item => item.masuk);

            const keluar = data.map(item => item.keluar);

            // =====================================
            // MENGHITUNG TOTAL
            // =====================================

            const totalMasuk = masuk.reduce(
                (total, jumlah) => total + jumlah, 0
            );

            const totalKeluar = keluar.reduce(
                (total, jumlah) => total + jumlah, 0
            );

            const totalAkses = totalMasuk + totalKeluar;

            // =====================================
            // MEMPERBARUI KARTU STATISTIK
            // =====================================

            totalAksesEl.textContent = totalAkses;
            totalMasukEl.textContent = totalMasuk;
            totalKeluarEl.textContent = totalKeluar;

            // =====================================
            // MEMPERBARUI GRAFIK
            // =====================================

          const existingChart = Chart.getChart(canvas);

            if (existingChart) {
                existingChart.destroy();
            }
            
            chart = new Chart(canvas, {

                type: "line",

                data: {
                    labels: labels,

                    datasets: [
                        {
                            label: "Kendaraan Masuk",
                            data: masuk,
                            borderColor: "#22c55e",
                            backgroundColor: "rgba(34, 197, 94, 0.1)",
                            tension: 0.3,
                            fill: true
                        },
                        {
                            label: "Kendaraan Keluar",
                            data: keluar,
                            borderColor: "#3b82f6",
                            backgroundColor: "rgba(59, 130, 246, 0.1)",
                            tension: 0.3,
                            fill: true
                        }
                    ]
                },

                options: {
                    responsive: true,
                    maintainAspectRatio: false,

                    interaction: {
                        intersect: false,
                        mode: "index"
                    },

                    plugins: {
                        legend: {
                            position: "top"
                        }
                    },

                    scales: {
                        y: {
                            beginAtZero: true,

                            ticks: {
                                precision: 0
                            }
                        }
                    }
                }
            });

            // =====================================
            // MEMPERBARUI JUDUL GRAFIK
            // =====================================

            if (startDate && endDate) {

                judulGrafik.textContent =
                    `Grafik Akses ${formatTanggal(startDate)} - ${formatTanggal(endDate)}`;

                pesanFilter.textContent =
                    `Menampilkan data ${formatTanggal(startDate)} sampai ${formatTanggal(endDate)}.`;

            } else {

                judulGrafik.textContent =
                    "Grafik Akses 7 Hari Terakhir";

                pesanFilter.textContent =
                    "Menampilkan statistik selama 7 hari terakhir.";
            }

            // =====================================
            // NOTIFIKASI BERHASIL
            // =====================================

            showToast(
                "success",
                "Berhasil",
                action === "reset"
                    ? "Filter berhasil direset."
                    : "Grafik berhasil diperbarui.",
                2500
            );

        } catch (error) {

            console.error("Kesalahan grafik harian:", error);

            showToast(
                "error",
                "Gagal Memproses",
                error.message || "Terjadi kesalahan saat mengambil data.",
                3500
            );

        } finally {

            setLoading(false);
        }
    }

    // =====================================
    // TOMBOL TERAPKAN FILTER
    // =====================================

    btnFilter.addEventListener("click", () => {

        const startDate = tanggalMulai.value;
        const endDate = tanggalAkhir.value;

        // Validasi tanggal kosong
        if (!startDate || !endDate) {

            showToast(
                "error",
                "Tanggal Belum Lengkap",
                "Silakan pilih tanggal mulai dan tanggal akhir.",
                3000
            );

            return;
        }

        // Validasi urutan tanggal
        if (startDate > endDate) {

            showToast(
                "error",
                "Tanggal Tidak Valid",
                "Tanggal mulai tidak boleh melebihi tanggal akhir.",
                3000
            );

            return;
        }

        // Validasi maksimal 31 hari
        const start = new Date(startDate + "T00:00:00");
        const end = new Date(endDate + "T00:00:00");

        const difference =
            Math.round((end - start) / (1000 * 60 * 60 * 24)) + 1;

        if (difference > 31) {

            showToast(
                "error",
                "Rentang Terlalu Panjang",
                "Maksimal periode filter adalah 31 hari.",
                3000
            );

            return;
        }

        loadChart(startDate, endDate, "filter");
    });

    // =====================================
    // TOMBOL RESET
    // =====================================

    btnReset.addEventListener("click", () => {

        tanggalMulai.value = "";
        tanggalAkhir.value = "";

        loadChart(null, null, "reset");
    });

    // =====================================
    // LOAD AWAL HALAMAN
    // =====================================

    loadChart(null, null, "initial");

});
