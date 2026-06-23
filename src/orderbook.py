from __future__ import annotations

from dataclasses import dataclass, field

from .tick_parser import TickEvent


@dataclass(slots=True)
class OrderBookState:
    max_levels: int = 5
    bids: dict[int, tuple[float, float]] = field(default_factory=dict)
    asks: dict[int, tuple[float, float]] = field(default_factory=dict)

    def update(self, event: TickEvent) -> None:
        if event.event_type == "bid_update":
            self._update_side(self.bids, event)
        elif event.event_type == "ask_update":
            self._update_side(self.asks, event)

    @staticmethod
    def _update_side(levels: dict[int, tuple[float, float]], event: TickEvent) -> None:
        if event.quantity <= 0:
            levels.pop(event.level, None)
            return
        levels[event.level] = (event.price, event.quantity)

    @property
    def best_bid(self) -> float | None:
        return self.bids.get(1, (None, 0.0))[0]

    @property
    def best_ask(self) -> float | None:
        return self.asks.get(1, (None, 0.0))[0]

    @property
    def mid_price(self) -> float | None:
        if self.best_bid is None or self.best_ask is None:
            return None
        return (self.best_bid + self.best_ask) / 2.0

    @property
    def spread(self) -> float:
        if self.best_bid is None or self.best_ask is None:
            return 0.0
        return max(self.best_ask - self.best_bid, 0.0)

    def order_book_imbalance(self, top_n: int | None = None) -> float:
        limit = top_n if top_n is not None else self.max_levels
        bid_volume = sum(qty for lvl, (_, qty) in self.bids.items() if lvl <= limit)
        ask_volume = sum(qty for lvl, (_, qty) in self.asks.items() if lvl <= limit)
        total = bid_volume + ask_volume
        if total <= 0:
            return 0.5
        return bid_volume / total
