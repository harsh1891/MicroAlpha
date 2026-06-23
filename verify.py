from __future__ import annotations

import argparse

import numpy as np

from src.signal_store import snapshots_to_dataframe
from src.signals_baseline import compute_signals_baseline
from src.signals_vectorized import compute_signals_vectorized
from src.tick_parser import events_to_dataframe, read_events


CHECK_COLUMNS = [
    "obi",
    "tfi",
    "spread_vol",
    "stuffing_ratio",
    "momentum_10ms",
    "momentum_100ms",
    "momentum_1000ms",
]


def verify_correctness(path: str, limit: int | None = None, tolerance: float = 1e-6, top_n: int = 5) -> None:
    events = read_events(path, limit=limit)
    baseline = snapshots_to_dataframe(compute_signals_baseline(events, top_n=top_n))
    vectorized = compute_signals_vectorized(events_to_dataframe(events), top_n=top_n)

    for column in CHECK_COLUMNS:
        max_diff = np.max(np.abs(baseline[column].to_numpy() - vectorized[column].to_numpy()))
        assert max_diff < tolerance, f"Signal {column} differs by {max_diff}"

    flag_matches = (baseline["stuffing_flag"].to_numpy() == vectorized["stuffing_flag"].to_numpy()).all()
    assert flag_matches, "Signal stuffing_flag differs"
    print(f"Correctness verification: PASSED - {len(events):,} events match within {tolerance:g} tolerance")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify baseline and vectorized signal parity.")
    parser.add_argument("--data", default="data/sample_data.csv")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--tolerance", type=float, default=1e-6)
    parser.add_argument("--top-n", type=int, default=5)
    args = parser.parse_args()
    verify_correctness(args.data, limit=args.limit, tolerance=args.tolerance, top_n=args.top_n)


if __name__ == "__main__":
    main()
