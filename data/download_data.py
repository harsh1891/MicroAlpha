from __future__ import annotations

import argparse
import csv
from datetime import date, timedelta
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path
import random
import sys
import urllib.request
import zipfile

sys.path.append(str(Path(__file__).resolve().parents[1]))

from src.tick_parser import TickEvent, write_events


BINANCE_BASES = {
    "spot": "https://data.binance.vision/data/spot/daily",
    "futures_um": "https://data.binance.vision/data/futures/um/daily",
}


def _download_zip(url: str, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    destination = output_dir / url.rsplit("/", 1)[-1]
    if destination.exists():
        return destination
    print(f"Downloading {url}")
    urllib.request.urlretrieve(url, destination)
    return destination


def _rows_from_zip(path: Path):
    with zipfile.ZipFile(path) as archive:
        name = archive.namelist()[0]
        with archive.open(name) as raw:
            text = (line.decode("utf-8").strip() for line in raw)
            reader = csv.reader(text)
            for row in reader:
                if row:
                    yield row


def _as_bool(value: str) -> bool:
    return value.strip().lower() in {"true", "1", "t", "yes"}


def _exchange_timestamp_to_ns(value: str | int) -> int:
    timestamp = int(value)
    if timestamp > 100_000_000_000_000_000:
        return timestamp
    if timestamp > 100_000_000_000_000:
        return timestamp * 1_000
    return timestamp * 1_000_000


def _datetime_text_to_ns(value: str) -> int:
    parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    return int(parsed.timestamp() * 1_000_000_000)


def parse_trades_zip(path: Path):
    for row in _rows_from_zip(path):
        if row[0].lower() in {"id", "trade_id"}:
            continue
        try:
            price = float(row[1])
            quantity = float(row[2])
            timestamp_ns = _exchange_timestamp_to_ns(row[4])
            is_buyer_maker = _as_bool(row[5])
        except (IndexError, ValueError):
            continue
        yield TickEvent(
            timestamp_ns=timestamp_ns,
            event_type="trade",
            price=price,
            quantity=quantity,
            side="sell" if is_buyer_maker else "buy",
            level=1,
        )


def parse_bookticker_zip(path: Path):
    for row in _rows_from_zip(path):
        if row[0].lower() in {"updateid", "u"}:
            continue
        try:
            if len(row) >= 8:
                bid_price, bid_qty, ask_price, ask_qty = map(float, row[2:6])
                timestamp_ns = _exchange_timestamp_to_ns(row[7])
            else:
                bid_price, bid_qty, ask_price, ask_qty = map(float, row[1:5])
                timestamp_ns = _exchange_timestamp_to_ns(row[-1])
        except (IndexError, ValueError):
            continue
        yield TickEvent(timestamp_ns, "bid_update", bid_price, bid_qty, "bid", 1)
        yield TickEvent(timestamp_ns, "ask_update", ask_price, ask_qty, "ask", 1)


def parse_bookdepth_zip(path: Path):
    for row in _rows_from_zip(path):
        if row[0].lower() == "timestamp":
            continue
        try:
            timestamp_ns = _datetime_text_to_ns(row[0])
            percentage = int(float(row[1]))
            quantity = float(row[2])
            notional = float(row[3])
        except (IndexError, ValueError):
            continue
        if percentage == 0 or quantity <= 0:
            continue
        side = "bid" if percentage < 0 else "ask"
        level = min(abs(percentage), 5)
        price = notional / quantity
        yield TickEvent(timestamp_ns, f"{side}_update", price, quantity, side, level)


def download_binance(
    *,
    symbol: str,
    market: str,
    start: date,
    days: int,
    output: Path,
    raw_dir: Path,
    include_book_depth: bool,
    max_events: int | None,
) -> None:
    events: list[TickEvent] = []
    base = BINANCE_BASES[market]
    market_raw_dir = raw_dir / market
    remaining_trades = None if max_events is None else max(1, max_events // 2)
    remaining_book = None if max_events is None else max(1, max_events - remaining_trades)
    for offset in range(days):
        day = start + timedelta(days=offset)
        day_text = day.isoformat()
        trade_url = f"{base}/trades/{symbol}/{symbol}-trades-{day_text}.zip"
        book_url = f"{base}/bookTicker/{symbol}/{symbol}-bookTicker-{day_text}.zip"
        depth_url = f"{base}/bookDepth/{symbol}/{symbol}-bookDepth-{day_text}.zip"

        trade_zip = _download_zip(trade_url, market_raw_dir)
        trade_events = parse_trades_zip(trade_zip)
        if remaining_trades is None:
            events.extend(trade_events)
        elif remaining_trades > 0:
            chunk = list(islice(trade_events, remaining_trades))
            events.extend(chunk)
            remaining_trades -= len(chunk)

        try:
            book_zip = _download_zip(book_url, market_raw_dir)
        except Exception as exc:
            print(f"BookTicker download failed for {day_text}: {exc}")
        else:
            book_events = parse_bookticker_zip(book_zip)
            if remaining_book is None:
                events.extend(book_events)
            elif remaining_book > 0:
                chunk = list(islice(book_events, remaining_book))
                events.extend(chunk)
                remaining_book -= len(chunk)

        if include_book_depth and max_events is None:
            try:
                depth_zip = _download_zip(depth_url, market_raw_dir)
            except Exception as exc:
                print(f"BookDepth download failed for {day_text}: {exc}")
            else:
                events.extend(parse_bookdepth_zip(depth_zip))

    events.sort(key=lambda event: event.timestamp_ns)
    write_events(output, events)
    print(f"Wrote {len(events):,} normalized tick events to {output}")


def generate_sample(path: Path, rows: int = 20_000, seed: int = 7) -> None:
    rng = random.Random(seed)
    events: list[TickEvent] = []
    timestamp_ns = 1_700_000_000_000_000_000
    mid = 43_000.0
    spread = 0.5

    for level in range(1, 6):
        events.append(TickEvent(timestamp_ns, "bid_update", mid - spread / 2 - level * 0.1, 1.0 + level, "bid", level))
        events.append(TickEvent(timestamp_ns, "ask_update", mid + spread / 2 + level * 0.1, 1.0 + level, "ask", level))

    for index in range(rows - 10):
        timestamp_ns += rng.randint(100_000, 2_000_000)
        mid += rng.gauss(0.0, 0.08)
        spread = max(0.1, spread + rng.gauss(0.0, 0.02))
        level = rng.randint(1, 5)
        event_roll = rng.random()

        if 4_000 <= index <= 5_100 and event_roll < 0.9:
            side = "bid" if rng.random() < 0.5 else "ask"
            event_type = f"{side}_update"
            price = mid - level * 0.1 if side == "bid" else mid + level * 0.1
            events.append(TickEvent(timestamp_ns, event_type, price, 0.0, side, level))
            continue

        if event_roll < 0.42:
            side = "bid"
            price = mid - spread / 2 - (level - 1) * 0.1
            quantity = max(0.0, rng.lognormvariate(0.0, 0.55))
            events.append(TickEvent(timestamp_ns, "bid_update", price, quantity, side, level))
        elif event_roll < 0.84:
            side = "ask"
            price = mid + spread / 2 + (level - 1) * 0.1
            quantity = max(0.0, rng.lognormvariate(0.0, 0.55))
            events.append(TickEvent(timestamp_ns, "ask_update", price, quantity, side, level))
        else:
            side = "buy" if rng.random() < 0.5 else "sell"
            price = mid + spread / 2 if side == "buy" else mid - spread / 2
            quantity = rng.lognormvariate(-1.0, 0.8)
            events.append(TickEvent(timestamp_ns, "trade", price, quantity, side, 1))

    write_events(path, sorted(events, key=lambda event: event.timestamp_ns))
    print(f"Wrote {len(events):,} sample tick events to {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Download or generate MicroAlpha tick data.")
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--market", choices=sorted(BINANCE_BASES), default="futures_um")
    parser.add_argument("--start", default="2024-01-01")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--output", default="data/binance_btcusdt_ticks.csv")
    parser.add_argument("--raw-dir", default="data/raw")
    parser.add_argument("--include-book-depth", action="store_true")
    parser.add_argument("--max-events", type=int, help="Normalize a bounded mixed slice for quick real-data benchmarks.")
    parser.add_argument("--sample", action="store_true", help="Generate deterministic sample data instead of downloading.")
    parser.add_argument("--rows", type=int, default=20_000)
    parser.add_argument("--multiday", action="store_true", help="Download 5 days (2024-01-01 to 2024-01-05) separately.")
    args = parser.parse_args()

    if args.multiday:
        for offset in range(5):
            day = date(2024, 1, 1) + timedelta(days=offset)
            day_str = day.isoformat()
            if offset == 0:
                output_name = "binance_btcusdt_futures_2024-01-01_1m.csv"
            else:
                output_name = f"binance_btcusdt_futures_{day_str}.csv"
            output_path = Path("data") / output_name
            if output_path.exists():
                print(f"{output_path} already exists, skipping")
                continue
            download_binance(
                symbol=args.symbol.upper(),
                market=args.market,
                start=day,
                days=1,
                output=output_path,
                raw_dir=Path(args.raw_dir),
                include_book_depth=args.include_book_depth,
                max_events=1000000,
            )
    elif args.sample:
        generate_sample(Path(args.output), rows=args.rows)
    else:
        download_binance(
            symbol=args.symbol.upper(),
            market=args.market,
            start=date.fromisoformat(args.start),
            days=args.days,
            output=Path(args.output),
            raw_dir=Path(args.raw_dir),
            include_book_depth=args.include_book_depth,
            max_events=args.max_events,
        )


if __name__ == "__main__":
    main()
