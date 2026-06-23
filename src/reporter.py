from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from statistics import median, stdev


@dataclass(frozen=True)
class BenchmarkResult:
    name: str
    latencies_ms: list[float]

    @property
    def median_ms(self) -> float:
        return median(self.latencies_ms)

    @property
    def std_ms(self) -> float:
        return stdev(self.latencies_ms) if len(self.latencies_ms) > 1 else 0.0


def format_benchmark_report(
    *,
    dataset_name: str,
    event_count: int,
    results: list[BenchmarkResult],
    signal_stats: dict[str, float | int],
) -> str:
    baseline = results[0].median_ms
    lines = [
        "=== MICROALPHA BENCHMARK RESULTS ===",
        f"Dataset: {event_count:,} tick events ({dataset_name})",
        "Signals computed: 5 (OBI, TFI, SpreadVol, QuoteStuffing, Momentum)",
        "",
        "Implementation       Median Latency    Std Dev      vs Baseline",
        "------------------------------------------------------------------",
    ]

    for result in results:
        if result.name == results[0].name:
            ratio = "1.0x"
        else:
            ratio = f"{baseline / result.median_ms:.1f}x faster"
        lines.append(
            f"{result.name:<20} {result.median_ms:>9,.1f} ms    "
            f"+/-{result.std_ms:>7,.1f} ms   {ratio:>12}"
        )

    lines.extend(
        [
            "------------------------------------------------------------------",
            "",
            "Signal Statistics:",
            f"OBI mean: {signal_stats['obi_mean']:.3f}, std: {signal_stats['obi_std']:.3f}",
            f"TFI mean: {signal_stats['tfi_mean']:.3f}, std: {signal_stats['tfi_std']:.3f}",
            f"Quote stuffing events detected: {signal_stats['stuffing_events']:,}",
            f"Avg spread volatility: {signal_stats['spread_vol_mean']:.6f}",
        ]
    )
    return "\n".join(lines)


def write_results_json(path: str | Path, *, results: list[BenchmarkResult], signal_stats: dict[str, float | int]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "implementations": [
            {
                "name": result.name,
                "latencies_ms": result.latencies_ms,
                "median_ms": result.median_ms,
                "std_ms": result.std_ms,
            }
            for result in results
        ],
        "signal_stats": signal_stats,
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
