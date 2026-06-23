from __future__ import annotations

import argparse
from pathlib import Path
from time import perf_counter_ns

from src.reporter import BenchmarkResult, format_benchmark_report, write_results_json
from src.signal_store import snapshots_to_dataframe
from src.signals_baseline import compute_signals_baseline
from src.signals_vectorized import compute_signals_vectorized
from src.tick_parser import events_to_dataframe, read_events


def _time_ms(fn) -> tuple[float, object]:
    start = perf_counter_ns()
    value = fn()
    elapsed_ms = (perf_counter_ns() - start) / 1_000_000
    return elapsed_ms, value


def run_benchmark(data_path: str, runs: int, limit: int | None, output_json: str) -> str:
    events = read_events(data_path, limit=limit)
    events_df = events_to_dataframe(events)

    compute_signals_baseline(events)
    vectorized_signals = compute_signals_vectorized(events_df)

    baseline_latencies: list[float] = []
    vectorized_latencies: list[float] = []

    for _ in range(runs):
        elapsed, _ = _time_ms(lambda: compute_signals_baseline(events))
        baseline_latencies.append(elapsed)

    for _ in range(runs):
        elapsed, vectorized_signals = _time_ms(lambda: compute_signals_vectorized(events_df))
        vectorized_latencies.append(elapsed)

    results = [
        BenchmarkResult("Baseline (loop)", baseline_latencies),
        BenchmarkResult("Vectorized (numpy)", vectorized_latencies),
    ]
    signal_stats = {
        "obi_mean": float(vectorized_signals["obi"].mean()),
        "obi_std": float(vectorized_signals["obi"].std(ddof=0)),
        "tfi_mean": float(vectorized_signals["tfi"].mean()),
        "tfi_std": float(vectorized_signals["tfi"].std(ddof=0)),
        "stuffing_events": int(vectorized_signals["stuffing_flag"].sum()),
        "spread_vol_mean": float(vectorized_signals["spread_vol"].mean()),
    }

    report = format_benchmark_report(
        dataset_name=Path(data_path).name,
        event_count=len(events),
        results=results,
        signal_stats=signal_stats,
    )
    print(report)
    write_results_json(output_json, results=results, signal_stats=signal_stats)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark MicroAlpha signal generation latency.")
    parser.add_argument("--data", default="data/sample_data.csv")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--output-json", default="benchmark_results.json")
    args = parser.parse_args()
    run_benchmark(args.data, runs=args.runs, limit=args.limit, output_json=args.output_json)


if __name__ == "__main__":
    main()
