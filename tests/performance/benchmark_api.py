"""Benchmark REST API memakai Flask test_client in-process (CHK-033).

Mengukur latency endpoint analitik (/summary, /latest, /chart, /hourly,
/riwayat) terhadap MongoDB yang terhubung ke aplikasi, tanpa server HTTP
eksternal. Untuk pengukuran via HTTP sungguhan, jalankan server lalu
setel BENCH_COOKIE berisi cookie sesi login dan gunakan --base-url.

Contoh:
    python tests/performance/benchmark_api.py --requests 100
    python tests/performance/benchmark_api.py --base-url http://127.0.0.1:5000 --requests 200
"""

import argparse
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bench_lib import summarize, tulis_hasil  # noqa: E402

ENDPOINTS = [
    "/api/v1/dashboard/summary",
    "/api/v1/dashboard/latest?limit=20",
    "/api/v1/dashboard/chart?days=7",
    "/api/v1/dashboard/hourly",
    "/api/v1/riwayat?page=1&per_page=10",
]


def ukur_satu(client, counters):
    started = time.perf_counter_ns()
    response = client.get(ENDPOINTS[counters["i"] % len(ENDPOINTS)])
    counters["i"] += 1
    elapsed_ms = (time.perf_counter_ns() - started) / 1e6
    return elapsed_ms, response.status_code


def benchmark_in_process(requests, workers):
    from app import create_app

    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["user_id"] = "bench-user"
        sess["role"] = "admin"

    counters = {"i": 0}
    started_all = time.perf_counter_ns()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda _: ukur_satu(client, counters), range(requests)))
    elapsed_s = (time.perf_counter_ns() - started_all) / 1e9

    latencies = [ms for ms, status in results if status == 200]
    errors = len(results) - len(latencies)
    return {
        "mode": "in-process flask test_client",
        "requests": requests,
        "workers": workers,
        "latency": summarize(latencies),
        "throughput_req_s": (len(latencies) / elapsed_s) if elapsed_s else None,
        "success_rate_pct": (len(latencies) / requests * 100) if requests else None,
        "error_rate_pct": (errors / requests * 100) if requests else None,
    }


def benchmark_http(base_url, requests, workers):
    cookie = os.getenv("BENCH_COOKIE", "")

    def satu(i):
        url = base_url.rstrip("/") + ENDPOINTS[i % len(ENDPOINTS)]
        req = urllib.request.Request(url, headers={"Cookie": cookie})
        started = time.perf_counter_ns()
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                resp.read()
            return (time.perf_counter_ns() - started) / 1e6, 200
        except Exception:
            return (time.perf_counter_ns() - started) / 1e6, 0

    started_all = time.perf_counter_ns()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(satu, range(requests)))
    elapsed_s = (time.perf_counter_ns() - started_all) / 1e9
    latencies = [ms for ms, status in results if status == 200]
    errors = len(results) - len(latencies)
    return {
        "mode": "http",
        "base_url": base_url,
        "requests": requests,
        "workers": workers,
        "latency": summarize(latencies),
        "throughput_req_s": (len(latencies) / elapsed_s) if elapsed_s else None,
        "success_rate_pct": (len(latencies) / requests * 100) if requests else None,
        "error_rate_pct": (errors / requests * 100) if requests else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--repetitions", type=int, default=1)
    args = parser.parse_args()

    runs = []
    for _ in range(args.repetitions):
        if args.base_url:
            runs.append(benchmark_http(args.base_url, args.requests, args.workers))
        else:
            runs.append(benchmark_in_process(args.requests, args.workers))

    tulis_hasil("api_metrics.json", {"runs": runs})
    print(runs)


if __name__ == "__main__":
    main()
