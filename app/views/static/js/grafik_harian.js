
document.addEventListener("DOMContentLoaded", async () => {
    const totalAksesEl = document.getElementById("totalAkses");
    const totalMasukEl = document.getElementById("totalMasuk");
    const totalKeluarEl = document.getElementById("totalKeluar");
    const canvas = document.getElementById("grafikHarian");

    try {
        const response = await fetch("/api/v1/dashboard/chart?days=7", {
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

        // Siapkan label dan data grafik
        const labels = data.map(item => item.tanggal);
        const masuk = data.map(item => item.masuk);
        const keluar = data.map(item => item.keluar);

        // Hitung statistik keseluruhan
        const totalMasuk = masuk.reduce(
            (total, jumlah) => total + jumlah, 0
        );

        const totalKeluar = keluar.reduce(
            (total, jumlah) => total + jumlah, 0
        );

        // Perbarui kartu statistik
        totalMasukEl.textContent = totalMasuk;
        totalKeluarEl.textContent = totalKeluar;
        totalAksesEl.textContent = totalMasuk + totalKeluar;

        // Buat grafik
        new Chart(canvas, {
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

    } catch (error) {
        console.error("Kesalahan grafik harian:", error);

        totalAksesEl.textContent = "—";
        totalMasukEl.textContent = "—";
        totalKeluarEl.textContent = "—";

        const container = canvas.parentElement;
        container.innerHTML = `
            <p class="text-center text-red-500 py-10">
                Gagal memuat grafik. Silakan muat ulang halaman.
            </p>
        `;
    }
});
