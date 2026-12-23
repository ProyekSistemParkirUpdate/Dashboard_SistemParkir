document.addEventListener("DOMContentLoaded", function () {

    // ==========================================
    // 0. SIDEBAR TOGGLE TERPUSAT
    // ==========================================

    const sidebarApp = document.getElementById("app");
    const sidebarToggleBtn = document.getElementById("sidebar-toggle");

    if (sidebarApp && sidebarToggleBtn) {
        const sidebarStorageKey = "ulbiparkir-sidebar-hidden";

        function setSidebarHidden(hidden) {
            sidebarApp.classList.toggle("sidebar-hidden", hidden);
            sidebarToggleBtn.setAttribute(
                "aria-expanded",
                hidden ? "false" : "true"
            );
            sidebarToggleBtn.setAttribute(
                "aria-label",
                hidden ? "Tampilkan sidebar" : "Sembunyikan sidebar"
            );
            try {
                localStorage.setItem(sidebarStorageKey, hidden ? "1" : "0");
            } catch (error) {}
        }

        sidebarToggleBtn.addEventListener("click", () => {
            setSidebarHidden(
                !sidebarApp.classList.contains("sidebar-hidden")
            );
        });

        try {
            setSidebarHidden(
                localStorage.getItem(sidebarStorageKey) === "1"
            );
        } catch (error) {
            setSidebarHidden(false);
        }

        document.addEventListener("click", event => {
            if (
                window.matchMedia("(max-width: 760px)").matches &&
                !sidebarApp.classList.contains("sidebar-hidden") &&
                !event.target.closest("#app-sidebar") &&
                !event.target.closest("#sidebar-toggle")
            ) {
                setSidebarHidden(true);
            }
        });
    }

// ==========================================
// 1. GRAFIK AKSES HARIAN
// ==========================================

const canvasGrafik = document.getElementById("grafikHarian");
const judulGrafik = document.getElementById("judulGrafik");

let chartHarian = null;

async function tampilkanGrafikHarian() {
    if (!canvasGrafik) return;

    // Grafik dashboard hanya untuk halaman utama. Halaman /grafik-harian
    // memakai grafik_harian.js agar tidak terjadi konflik double Chart.js.
    if (window.location.pathname !== "/") return;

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

        // Hapus grafik sebelumnya, termasuk chart yang dibuat script lain
        // pada canvas yang sama (mis. grafik_harian.js).
        const chartYangAda = Chart.getChart(canvasGrafik);
        if (chartYangAda) {
            chartYangAda.destroy();
        }

        if (chartHarian && chartHarian !== chartYangAda) {
            chartHarian.destroy();
        }
        chartHarian = null;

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
            window.location.href = "/logout";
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


});




