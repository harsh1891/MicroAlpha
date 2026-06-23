from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import csv
from typing import Iterable


NORMALIZED_COLUMNS = [
    "timestamp_ns",
    "event_type",
    "price",
    "quantity",
    "side",
    "level",
]


@dataclass(frozen=True, slots=True)
class TickEvent:
    timestamp_ns: int
    event_type: str
    price: float
    quantity: float
    side: str
    level: int = 1


def read_events(path: str | Path, limit: int | None = None) -> list[TickEvent]:
    events: list[TickEvent] = []
    with Path(path).open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = set(NORMALIZED_COLUMNS) - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path} is missing columns: {sorted(missing)}")

        for row in reader:
            events.append(
                TickEvent(
                    timestamp_ns=int(row["timestamp_ns"]),
                    event_type=row["event_type"],
                    price=float(row["price"]),
                    quantity=float(row["quantity"]),
                    side=row["side"],
                    level=int(row["level"] or 1),
                )
            )
            if limit is not None and len(events) >= limit:
                break
    return events


def write_events(path: str | Path, events: Iterable[TickEvent]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=NORMALIZED_COLUMNS)
        writer.writeheader()
        for event in events:
            writer.writerow(
                {
                    "timestamp_ns": event.timestamp_ns,
                    "event_type": event.event_type,
                    "price": f"{event.price:.10f}",
                    "quantity": f"{event.quantity:.10f}",
                    "side": event.side,
                    "level": event.level,
                }
            )


def events_to_dataframe(events: Iterable[TickEvent]):
    import pandas as pd

    return pd.DataFrame(
        (
            {
                "timestamp_ns": event.timestamp_ns,
                "event_type": event.event_type,
                "price": event.price,
                "quantity": event.quantity,
                "side": event.side,
                "level": event.level,
            }
            for event in events
        ),
        columns=NORMALIZED_COLUMNS,
    )


def dataframe_to_events(df) -> list[TickEvent]:
    return [
        TickEvent(
            timestamp_ns=int(row.timestamp_ns),
            event_type=str(row.event_type),
            price=float(row.price),
            quantity=float(row.quantity),
            side=str(row.side),
            level=int(row.level),
        )
        for row in df.itertuples(index=False)
    ]
