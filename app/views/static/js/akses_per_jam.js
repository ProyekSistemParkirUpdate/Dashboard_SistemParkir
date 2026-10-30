fetch('/api/analytics/hourly')
    .then(response => response.json())
    .then(data => {
        new Chart(document.getElementById('grafikPerJam'), {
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
                responsive: true
            }
        });
    });