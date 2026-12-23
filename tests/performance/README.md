# Uji Kinerja (CHK-033)

Skrip benchmark untuk mengukur latency (min/avg/p50/p95/p99/max), throughput,
success rate, dan error rate pada stack uji lokal — tanpa perangkat fisik.

## Skrip

| File | Fungsi |
|---|---|
| `bench_lib.py` | Helper persentil latency (`time.perf_counter_ns`) dan penulis hasil JSON |
| `seed_data.py` | Seed data sintetis (mahasiswa uji prefix NPM `888` + `parkir_log` multi‑hari/multi‑jam); `--cleanup` menghapusnya |
| `benchmark_mqtt.py` | Kirim QR sekuensial via Paho, ukur publish→respon pada laju target |
| `benchmark_api.py` | Ukur endpoint analitik `/api/v1/*` (mode in‑process `test_client` atau HTTP) |

## Cara Menjalankan

```powershell
# 1) Seed 5.000 baris sintetis
python tests/performance/seed_data.py --count 5000

# 2) Benchmark API (in-process, 5 worker)
python tests/performance/benchmark_api.py --requests 500 --workers 5 --repetitions 3

# 3) Benchmark MQTT bertahap — backend harus berjalan (python app.py)
python tests/performance/benchmark_mqtt.py --count 100 --rate 5
python tests/performance/benchmark_mqtt.py --count 100 --rate 10
python tests/performance/benchmark_mqtt.py --count 100 --rate 25
python tests/performance/benchmark_mqtt.py --count 100 --rate 50 --repetitions 3

# 4) Bersihkan seed
python tests/performance/seed_data.py --cleanup
```

Hasil JSON tersimpan di `tests/performance/results/` (`api_metrics.json`,
`mqtt_metrics.json`).

## Hasil Smoke Run (API, in‑process)

Smoke run 100 request, 5 worker, dataset seed 200 baris
(`results/api_metrics.json`):

| Metrik | Nilai |
|---|---|
| Latency min / avg / p50 / p95 / p99 / max | 6,02 / 27,29 / 20,26 / 67,05 / 78,31 / 78,66 ms |
| Throughput | 177,71 req/s |
| Success rate | 100 % |
| Error rate | 0 % |

Angka smoke run ini hanya bukti skrip berjalan; pengukuran resmi (5.000
baris, laju bertahap 1/5/10/25/50 msg/s, ≥3 pengulangan) dilakukan pada
evaluasi akhir sesuai `docs/testing/blackbox_test_plan.md` dan BAB IV.
