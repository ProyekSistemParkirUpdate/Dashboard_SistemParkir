"""Helper metrik latency/throughput untuk skrip benchmark CHK-033."""

import json
import math
from pathlib import Path


def percentile(values, pct):
    if not values:
        return None
    ordered = sorted(values)
    rank = math.ceil(pct / 100 * len(ordered))
    idx = min(max(rank - 1, 0), len(ordered) - 1)
    return ordered[idx]


def summarize(latency_ms):
    """Hasilkan min/avg/p50/p95/p99/max dari daftar latency (ms)."""
    if not latency_ms:
        return {
            "count": 0, "min_ms": None, "avg_ms": None,
            "p50_ms": None, "p95_ms": None, "p99_ms": None, "max_ms": None,
        }
    return {
        "count": len(latency_ms),
        "min_ms": min(latency_ms),
        "avg_ms": sum(latency_ms) / len(latency_ms),
        "p50_ms": percentile(latency_ms, 50),
        "p95_ms": percentile(latency_ms, 95),
        "p99_ms": percentile(latency_ms, 99),
        "max_ms": max(latency_ms),
    }


def tulis_hasil(nama_file, payload):
    out_path = Path(__file__).resolve().parent / "results" / nama_file
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Hasil tersimpan: {out_path}")
    return out_path
