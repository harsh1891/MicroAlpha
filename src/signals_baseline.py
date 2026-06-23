from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math

from .orderbook import OrderBookState
from .tick_parser import TickEvent


@dataclass(frozen=True, slots=True)
class SignalSnapshot:
    timestamp_ns: int
    obi: float
    tfi: float
    spread_vol: float
    stuffing_ratio: float
    stuffing_flag: bool
    momentum_10ms: float
    momentum_100ms: float
    momentum_1000ms: float


def _std(values: deque[float]) -> float:
    if not values:
        return 0.0
    mean = sum(values) / len(values)
    return math.sqrt(sum((value - mean) ** 2 for value in values) / len(values))


def compute_signals_baseline(
    events: list[TickEvent],
    *,
    top_n: int = 5,
    tfi_window_ms: int = 500,
    spread_window_ticks: int = 100,
    stuffing_window_ms: int = 1000,
    stuffing_threshold: float = 0.8,
    momentum_windows_ms: tuple[int, ...] = (10, 100, 1000),
) -> list[SignalSnapshot]:
    book = OrderBookState(max_levels=top_n)
    trade_window: deque[tuple[int, float, float]] = deque()
    spread_window: deque[float] = deque(maxlen=spread_window_ticks)
    activity_window: deque[tuple[int, int, int]] = deque()
    mid_history: list[tuple[int, float]] = []
    mid_pointers = {window_ms: 0 for window_ms in momentum_windows_ms}
    last_mid = 0.0
    snapshots: list[SignalSnapshot] = []

    tfi_window_ns = tfi_window_ms * 1_000_000
    stuffing_window_ns = stuffing_window_ms * 1_000_000
    momentum_windows_ns = {window_ms: window_ms * 1_000_000 for window_ms in momentum_windows_ms}

    buyer_volume = 0.0
    seller_volume = 0.0
    placements = 0
    cancellations = 0

    for event in events:
        book.update(event)

        if event.event_type == "trade":
            buy_qty = event.quantity if event.side == "buy" else 0.0
            sell_qty = event.quantity if event.side == "sell" else 0.0
            buyer_volume += buy_qty
            seller_volume += sell_qty
            trade_window.append((event.timestamp_ns, buy_qty, sell_qty))

        cutoff = event.timestamp_ns - tfi_window_ns
        while trade_window and trade_window[0][0] < cutoff:
            _, old_buy, old_sell = trade_window.popleft()
            buyer_volume -= old_buy
            seller_volume -= old_sell

        if event.event_type in {"bid_update", "ask_update"}:
            is_cancel = int(event.quantity <= 0)
            is_place = int(event.quantity > 0)
            cancellations += is_cancel
            placements += is_place
            activity_window.append((event.timestamp_ns, is_place, is_cancel))

        activity_cutoff = event.timestamp_ns - stuffing_window_ns
        while activity_window and activity_window[0][0] < activity_cutoff:
            _, old_place, old_cancel = activity_window.popleft()
            placements -= old_place
            cancellations -= old_cancel

        spread_window.append(book.spread)
        mid = book.mid_price
        if mid is not None:
            last_mid = mid
        mid_history.append((event.timestamp_ns, last_mid))

        momentum_values: dict[int, float] = {}
        for window_ms, window_ns in momentum_windows_ns.items():
            target = event.timestamp_ns - window_ns
            pointer = mid_pointers[window_ms]
            while pointer + 1 < len(mid_history) and mid_history[pointer + 1][0] <= target:
                pointer += 1
            mid_pointers[window_ms] = pointer
            if mid_history[pointer][0] <= target:
                momentum_values[window_ms] = last_mid - mid_history[pointer][1]
            else:
                momentum_values[window_ms] = 0.0

        active_buyer_volume = max(buyer_volume, 0.0)
        active_seller_volume = max(seller_volume, 0.0)
        trade_total = active_buyer_volume + active_seller_volume
        tfi = active_buyer_volume / trade_total if trade_total > 1e-12 else 0.5
        stuffing_ratio = cancellations / placements if placements > 0 else 0.0

        snapshots.append(
            SignalSnapshot(
                timestamp_ns=event.timestamp_ns,
                obi=book.order_book_imbalance(),
                tfi=tfi,
                spread_vol=_std(spread_window),
                stuffing_ratio=stuffing_ratio,
                stuffing_flag=stuffing_ratio > stuffing_threshold,
                momentum_10ms=momentum_values.get(10, 0.0),
                momentum_100ms=momentum_values.get(100, 0.0),
                momentum_1000ms=momentum_values.get(1000, 0.0),
            )
        )

    return snapshots
