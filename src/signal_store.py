from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import csv
from typing import Iterable


SIGNAL_COLUMNS = [
    "timestamp_ns",
    "obi",
    "tfi",
    "spread_vol",
    "stuffing_ratio",
    "stuffing_flag",
    "momentum_10ms",
    "momentum_100ms",
    "momentum_1000ms",
]


def snapshots_to_dataframe(snapshots: Iterable[object]):
    import pandas as pd

    return pd.DataFrame((asdict(snapshot) for snapshot in snapshots), columns=SIGNAL_COLUMNS)


def save_signals_csv(path: str | Path, signals) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if hasattr(signals, "to_csv"):
        signals.to_csv(path, index=False)
        return

    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=SIGNAL_COLUMNS)
        writer.writeheader()
        for signal in signals:
            writer.writerow(asdict(signal))
