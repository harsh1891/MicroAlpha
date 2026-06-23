from __future__ import annotations

import sys
from pathlib import Path

# Add the workspace root to python path to import src modules correctly
sys.path.append(str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd
from src.tick_parser import read_events, write_events, TickEvent, events_to_dataframe
from src.signals_vectorized import compute_signals_vectorized
from verify import verify_correctness


def main() -> None:
    sample_path = Path("data/sample_data.csv")
    stress_path = Path("data/stress_test.csv")

    if not sample_path.exists():
        print(f"{sample_path} not found. Generating sample data first...")
        from data.download_data import generate_sample
        generate_sample(sample_path, rows=20000)

    # 1. Load the first 1,000 events as a baseline
    print("Loading baseline events from sample_data.csv...")
    events = read_events(sample_path, limit=1000)

    # 2. Inject a quote stuffing burst at event 500
    print("Injecting quote stuffing burst...")
    base_ts = events[500].timestamp_ns + 2_000_000_000  # 2s gap to isolate the window
    mid_price = events[500].price
    if not mid_price or mid_price <= 0:
        mid_price = 43000.0

    stress_events = []
    current_ts = base_ts

    # 50 placements and 50 cancellations alternating at 0.1ms (100,000 ns) intervals
    # Total window duration = 100 * 100,000 ns = 10,000,000 ns = 10ms
    for i in range(50):
        # Placement
        current_ts += 100_000
        stress_events.append(
            TickEvent(
                timestamp_ns=current_ts,
                event_type="bid_update",
                price=mid_price - 0.5,
                quantity=10.0,
                side="bid",
                level=1,
            )
        )
        # Cancellation
        current_ts += 100_000
        stress_events.append(
            TickEvent(
                timestamp_ns=current_ts,
                event_type="bid_update",
                price=mid_price - 0.5,
                quantity=0.0,
                side="bid",
                level=1,
            )
        )

    # Shift remaining events from index 501 onwards to be 2s after the burst
    post_burst_ts = current_ts + 2_000_000_000
    shift_amount = post_burst_ts - events[501].timestamp_ns
    shifted_post_events = []
    for ev in events[501:]:
        shifted_post_events.append(
            TickEvent(
                timestamp_ns=ev.timestamp_ns + shift_amount,
                event_type=ev.event_type,
                price=ev.price,
                quantity=ev.quantity,
                side=ev.side,
                level=ev.level,
            )
        )

    # Assemble all events
    all_events = events[:501] + stress_events + shifted_post_events
    print(f"Total events in stress dataset: {len(all_events)}")

    # Write events to CSV
    write_events(stress_path, all_events)
    print(f"Stress test dataset written to {stress_path}")

    # 3. Verify correctness between implementations
    print("Verifying implementation correctness on the stress dataset...")
    verify_correctness(str(stress_path), tolerance=1e-6, top_n=5)

    # 4. Analyze signals and print detection results
    print("Running detector on the stress dataset...")
    df = events_to_dataframe(all_events)
    signals = compute_signals_vectorized(df, top_n=5)

    flagged = signals[signals["stuffing_flag"]]
    total_flagged = len(flagged)

    if total_flagged > 0:
        first_flagged = flagged.iloc[0]
        first_ts_ns = int(first_flagged["timestamp_ns"])
        # Format timestamp to UTC string format
        dt = pd.to_datetime(first_ts_ns, unit="ns", utc=True)
        dt_str = dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        
        peak_ratio = signals["stuffing_ratio"].max()
        print("\n=== QUOTE STUFFING DETECTION RESULTS ===")
        print(f"First flagged timestamp: {dt_str} (NS: {first_ts_ns})")
        print(f"Peak stuffing ratio:     {peak_ratio:.4f}")
        print(f"Total flagged events:    {total_flagged}")
        print("=========================================\n")
    else:
        print("No quote stuffing events detected!")


if __name__ == "__main__":
    main()
