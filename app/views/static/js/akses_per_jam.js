
document.addEventListener('DOMContentLoaded', function () {
    const canvas = document.getElementById('grafikPerJam');

    if (!canvas) {
        console.error('Canvas grafikPerJam tidak ditemukan.');
        return;
    }

    let grafikPerJam = null;

    async function loadGrafikPerJam() {
        try {
            const response = await fetch(
                '/api/v1/dashboard/hourly',
                {
                    credentials: 'same-origin'
                }
            );

            const data = await response.json();

            if (!response.ok || !data.success) {
                throw new Error(
                    data.message || 'Gagal mengambil data grafik.'
                );
            }

            // Isi kartu statistik dari respons /api/v1/dashboard/hourly.
            const totalMasuk = data.total_masuk
                ?? (data.masuk || []).reduce((sum, n) => sum + Number(n || 0), 0);
            const totalKeluar = data.total_keluar
                ?? (data.keluar || []).reduce((sum, n) => sum + Number(n || 0), 0);

            const totalMasukEl = document.getElementById('totalMasuk');
            const totalKeluarEl = document.getElementById('totalKeluar');
            const totalAksesEl = document.getElementById('totalAkses');

            if (totalMasukEl) totalMasukEl.textContent = totalMasuk;
            if (totalKeluarEl) totalKeluarEl.textContent = totalKeluar;
            if (totalAksesEl) totalAksesEl.textContent = totalMasuk + totalKeluar;

            if (grafikPerJam) {
                grafikPerJam.destroy();
            }

            grafikPerJam = new Chart(canvas, {
                type: 'bar',
                data: {
                    labels: data.labels,
                    datasets: [
                        {
                            label: 'Kendaraan Masuk',
                            data: data.masuk,
                            backgroundColor: '#22c55e'
                        },
                        {
                            label: 'Kendaraan Keluar',
                            data: data.keluar,
                            backgroundColor: '#f97316'
                        }
                    ]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    interaction: {
                        intersect: false,
                        mode: 'index'
                    },
                    scales: {
                        y: {
                            beginAtZero: true,
                            ticks: {
                                precision: 0
                            }
                        }
                    },
                    plugins: {
                        title: {
                            display: true,
                            text: 'Statistik Akses Per Jam - ' + data.date
                        }
                    }
                }
            });

            console.log('Grafik akses per jam berhasil dimuat.');

        } catch (error) {
            console.error('Kesalahan grafik:', error);
        }
    }

    loadGrafikPerJam();
});
