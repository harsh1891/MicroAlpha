from __future__ import annotations

import json
from pathlib import Path
from time import perf_counter_ns
import numpy as np
import pandas as pd

from src.signals_vectorized import compute_signals_vectorized


def _time_ms(fn) -> tuple[float, pd.DataFrame]:
    start = perf_counter_ns()
    res = fn()
    elapsed_ms = (perf_counter_ns() - start) / 1_000_000
    return elapsed_ms, res


def main() -> None:
    days = [
        "2024-01-01_1m",
        "2024-01-02",
        "2024-01-03",
        "2024-01-04",
        "2024-01-05",
    ]

    results = {}
    total_latency_ms = 0.0
    total_events = 0

    print("=== MICROALPHA MULTI-DAY BENCHMARK ===")
    print("Running vectorized signal engine on 5 consecutive days...\n")

    for day in days:
        filename = f"binance_btcusdt_futures_{day}.csv"
        if day != "2024-01-01_1m":
            filename = f"binance_btcusdt_futures_{day}.csv"
        path = Path("data") / filename
        if not path.exists():
            print(f"Error: {path} does not exist. Please run the download script first.")
            return

        # Load data
        load_start = perf_counter_ns()
        df = pd.read_csv(path)
        event_count = len(df)
        total_events += event_count

        # Run vectorized signals (warmup + 3 runs to get a stable median latency)
        latencies = []
        for run_idx in range(4):
            elapsed, vectorized_signals = _time_ms(lambda: compute_signals_vectorized(df))
            if run_idx > 0:  # Skip warmup
                latencies.append(elapsed)

        median_latency = float(np.median(latencies))
        std_latency = float(np.std(latencies))
        total_latency_ms += median_latency

        # Signal Statistics
        obi_mean = float(vectorized_signals["obi"].mean())
        obi_std = float(vectorized_signals["obi"].std(ddof=0))
        tfi_mean = float(vectorized_signals["tfi"].mean())
        tfi_std = float(vectorized_signals["tfi"].std(ddof=0))
        stuffing_events = int(vectorized_signals["stuffing_flag"].sum())
        spread_vol_mean = float(vectorized_signals["spread_vol"].mean())

        day_label = day.replace("_1m", "")
        print(f"Day {day_label}: {filename}")
        print(f"  Event count: {event_count:,}")
        print(f"  Latency:     {median_latency:.1f} ms +/- {std_latency:.1f} ms")
        print(f"  OBI mean:    {obi_mean:.3f}, std: {obi_std:.3f}")
        print(f"  TFI mean:    {tfi_mean:.3f}, std: {tfi_std:.3f}")
        print(f"  Spread Vol:  {spread_vol_mean:.6f}")
        print(f"  Stuffing:    {stuffing_events} events detected")
        print("-" * 50)

        results[day_label] = {
            "event_count": event_count,
            "latency_ms": latencies,
            "median_latency_ms": median_latency,
            "obi_mean": obi_mean,
            "obi_std": obi_std,
            "tfi_mean": tfi_mean,
            "tfi_std": tfi_std,
            "stuffing_events": stuffing_events,
            "spread_vol_mean": spread_vol_mean,
        }

    # Combined Summary
    print("\n=== COMBINED SUMMARY ===")
    print(f"Total days:          5")
    print(f"Total events:        {total_events:,}")
    print(f"Total latency:       {total_latency_ms:.1f} ms (avg {(total_latency_ms/5):.1f} ms/day)")
    print(f"Overall throughput:  {(total_events / (total_latency_ms / 1000)):,.0f} events/sec")
    
    # Save to JSON
    output_json = "benchmark_multiday.json"
    payload = {
        "daily_results": results,
        "combined": {
            "total_days": 5,
            "total_events": total_events,
            "total_latency_ms": total_latency_ms,
            "average_latency_ms": total_latency_ms / 5,
            "throughput_events_per_sec": total_events / (total_latency_ms / 1000),
        }
    }
    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    print(f"\nResults successfully exported to {output_json}")


if __name__ == "__main__":
    main()
