from __future__ import annotations

import numpy as np
import pandas as pd


def _rolling_time_sum(values: np.ndarray, timestamp_ns: np.ndarray, window_ns: int) -> np.ndarray:
    starts = np.searchsorted(timestamp_ns, timestamp_ns - window_ns, side="left")
    cumulative = np.concatenate(([0.0], np.cumsum(values, dtype="float64")))
    return cumulative[np.arange(len(values)) + 1] - cumulative[starts]


def compute_signals_vectorized(
    events_df: pd.DataFrame,
    *,
    top_n: int = 5,
    tfi_window_ms: int = 500,
    spread_window_ticks: int = 100,
    stuffing_window_ms: int = 1000,
    stuffing_threshold: float = 0.8,
    momentum_windows_ms: tuple[int, ...] = (10, 100, 1000),
) -> pd.DataFrame:
    df = events_df.sort_values("timestamp_ns", kind="mergesort").reset_index(drop=True).copy()
    df["timestamp_ns"] = df["timestamp_ns"].astype("int64")
    df["price"] = df["price"].astype("float64")
    df["quantity"] = df["quantity"].astype("float64")
    df["level"] = df["level"].astype("int64")
    timestamp_ns = df["timestamp_ns"].to_numpy()

    bid_volume = np.zeros(len(df), dtype="float64")
    ask_volume = np.zeros(len(df), dtype="float64")
    for level in range(1, top_n + 1):
        bid_level = df["quantity"].where((df["event_type"] == "bid_update") & (df["level"] == level))
        ask_level = df["quantity"].where((df["event_type"] == "ask_update") & (df["level"] == level))
        bid_volume += bid_level.ffill().fillna(0.0).to_numpy()
        ask_volume += ask_level.ffill().fillna(0.0).to_numpy()

    total_book_volume = bid_volume + ask_volume
    obi = np.divide(
        bid_volume,
        total_book_volume,
        out=np.full(len(df), 0.5, dtype="float64"),
        where=total_book_volume > 0,
    )

    buyer_qty = df["quantity"].where((df["event_type"] == "trade") & (df["side"] == "buy"), 0.0)
    seller_qty = df["quantity"].where((df["event_type"] == "trade") & (df["side"] == "sell"), 0.0)
    buyer_roll = _rolling_time_sum(buyer_qty.to_numpy(), timestamp_ns, tfi_window_ms * 1_000_000)
    seller_roll = _rolling_time_sum(seller_qty.to_numpy(), timestamp_ns, tfi_window_ms * 1_000_000)
    buyer_roll = np.maximum(buyer_roll, 0.0)
    seller_roll = np.maximum(seller_roll, 0.0)
    trade_total = buyer_roll + seller_roll
    tfi = np.divide(
        buyer_roll,
        trade_total,
        out=np.full(len(df), 0.5, dtype="float64"),
        where=trade_total > 1e-12,
    )

    bid1_update = (df["event_type"] == "bid_update") & (df["level"] == 1)
    ask1_update = (df["event_type"] == "ask_update") & (df["level"] == 1)
    bid1_qty = df["quantity"].where(bid1_update).ffill().fillna(0.0)
    ask1_qty = df["quantity"].where(ask1_update).ffill().fillna(0.0)
    best_bid = df["price"].where(bid1_update & (df["quantity"] > 0)).ffill().where(bid1_qty > 0)
    best_ask = df["price"].where(ask1_update & (df["quantity"] > 0)).ffill().where(ask1_qty > 0)
    spread = (best_ask - best_bid).clip(lower=0).fillna(0.0)
    spread_vol = spread.rolling(spread_window_ticks, min_periods=1).std(ddof=0).fillna(0.0).to_numpy()
    mid = ((best_bid + best_ask) / 2.0).ffill().fillna(0.0)

    placement = ((df["event_type"].isin(["bid_update", "ask_update"])) & (df["quantity"] > 0)).astype("int64")
    cancellation = ((df["event_type"].isin(["bid_update", "ask_update"])) & (df["quantity"] <= 0)).astype("int64")
    placement_roll = _rolling_time_sum(placement.to_numpy(), timestamp_ns, stuffing_window_ms * 1_000_000)
    cancellation_roll = _rolling_time_sum(cancellation.to_numpy(), timestamp_ns, stuffing_window_ms * 1_000_000)
    stuffing_ratio = np.divide(
        cancellation_roll,
        placement_roll,
        out=np.zeros(len(df), dtype="float64"),
        where=placement_roll > 0,
    )

    result = pd.DataFrame(
        {
            "timestamp_ns": df["timestamp_ns"].to_numpy(),
            "obi": obi,
            "tfi": tfi,
            "spread_vol": spread_vol,
            "stuffing_ratio": stuffing_ratio,
            "stuffing_flag": stuffing_ratio > stuffing_threshold,
        }
    )

    right = pd.DataFrame({"history_ns": df["timestamp_ns"].to_numpy(), "history_mid": mid.to_numpy()})
    for window_ms in momentum_windows_ms:
        lookup = pd.DataFrame({"target_ns": df["timestamp_ns"].to_numpy() - window_ms * 1_000_000})
        matched = pd.merge_asof(
            lookup,
            right,
            left_on="target_ns",
            right_on="history_ns",
            direction="backward",
            allow_exact_matches=True,
        )
        result[f"momentum_{window_ms}ms"] = (mid.to_numpy() - matched["history_mid"].fillna(mid).to_numpy())

    for column in ["momentum_10ms", "momentum_100ms", "momentum_1000ms"]:
        if column not in result:
            result[column] = 0.0

    return result[
        [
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
    ]
