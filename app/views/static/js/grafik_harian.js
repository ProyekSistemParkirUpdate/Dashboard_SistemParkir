fetch('/api/analytics/daily')
    .then(response => response.json())
    .then(data => {
        new Chart(document.getElementById('grafikHarian'), {
            type: 'line',
            data: {
                labels: data.labels,
                datasets: [
                    {
                        label: 'Kendaraan Masuk',
                        data: data.masuk,
                        borderColor: '#22c55e',
                        tension: 0.3
                    },
                    {
                        label: 'Kendaraan Keluar',
                        data: data.keluar,
                        borderColor: '#3b82f6',
                        tension: 0.3
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: true
            }
        });
    });