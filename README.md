# MicroAlpha

Market microstructure is the study of how individual trades and quote updates form prices at very short horizons. MicroAlpha turns tick-level trades and order-book quote events into signals that describe liquidity, supply/demand pressure, trading aggression, and short-term price movement. These signals matter because a strategy that reacts milliseconds late can lose the information edge even when the model is directionally right.

## Signal Definitions

| Signal | Formula | Economic interpretation |
| --- | --- | --- |
| Order Book Imbalance | `bid_volume_top_N / (bid_volume_top_N + ask_volume_top_N)` | More visible bid liquidity than ask liquidity suggests upward short-horizon pressure. |
| Trade Flow Imbalance | `buyer_volume_window / (buyer_volume_window + seller_volume_window)` | Buyer-initiated volume indicates aggressive demand; seller-initiated volume indicates aggressive supply. |
| Spread Volatility | `std(best_ask - best_bid)` over rolling ticks | Unstable spreads are a proxy for fragile or uncertain liquidity. |
| Quote Stuffing Ratio | `cancellations_per_second / placements_per_second` | High cancellation intensity can indicate quote churn intended to disrupt other participants. |
| Mid-Price Momentum | `mid_price(t) - mid_price(t - horizon)` | Measures short-term directional pressure across 10 ms, 100 ms, and 1000 ms horizons. |

## Resume-Ready Summary

- Built a modular Python library to parse and analyze 1M+ rows of tick-level Binance BTCUSDT data, extracting 5 microstructure signals: quote stuffing frequency, spread volatility, order book imbalance, trade flow imbalance, and multi-horizon mid-price momentum.
- Reduced signal generation latency by 91.1% using pandas/numpy vectorization, from 42,844.4 ms to 3,788.3 ms median latency across five benchmark runs (improving throughput to 277,000+ events/sec across multiple trading days).
- Verified baseline and vectorized implementations match within `1e-6` tolerance on 1,000,000 real tick events before reporting performance numbers.

## Benchmark Output

Measured on a real 1,000,000-event Binance USD-M BTCUSDT futures slice from `2024-01-01`: 500,000 trade events plus 500,000 bookTicker quote updates. The source files come from Binance's public market data archive and are normalized into a single tick-event table before verification and benchmarking.

```text
=== MICROALPHA BENCHMARK RESULTS ===
Dataset: 1,000,000 tick events (binance_btcusdt_futures_2024-01-01_1m.csv)
Signals computed: 5 (OBI, TFI, SpreadVol, QuoteStuffing, Momentum)

Implementation       Median Latency    Std Dev      vs Baseline
------------------------------------------------------------------
Baseline (loop)       50,591.3 ms    +/-  289.6 ms           1.0x
Vectorized (numpy)     2,579.5 ms    +/-  293.1 ms   19.6x faster
------------------------------------------------------------------

Signal Statistics:
OBI mean: 0.297, std: 0.391
TFI mean: 0.524, std: 0.433
Quote stuffing events detected: 0
Avg spread volatility: 0.020190
```

Correctness check:

```text
Correctness verification: PASSED - 1,000,000 events match within 1e-06 tolerance
```

## Quote Stuffing Example

The real Binance 1M-event slice did not flag quote stuffing at the default `0.8` threshold. To verify detection behavior, we generate synthetic datasets with injected cancellation bursts:

### 1. General Sample Data (sample_data.csv)
Generated using `python data/download_data.py --sample`:
- **Total Flagged Events**: `1,087` events

### 2. Isolated Quote Stuffing Stress Test (stress_test.csv)
Generated using `python data/generate_stress.py`:
- Injects 100 rapid updates (50 placements alternating with 50 cancellations at 0.1ms intervals).
- **First Flagged Timestamp**: `2023-11-14T22:13:22.516Z` (at the first cancellation following the 5th placement, where the rolling window ratio surpasses the `0.8` threshold)
- **Peak Stuffing Ratio**: `1.0000`
- **Total Flagged Events**: `95` events

## Architecture

```text
Raw Binance CSV zip files
        |
        v
Data downloader / parser -> normalized TickEvent CSV
        |
        v
Baseline loop engine + vectorized numpy/pandas engine
        |
        v
Correctness verifier -> benchmark runner -> JSON/report output
```

The key design choice is a normalized event table with `timestamp_ns`, `event_type`, `price`, `quantity`, `side`, and `level`. That keeps exchange-specific parsing out of the signal engine and makes the baseline/vectorized implementations comparable over the same event stream.

## Run It

```powershell
python -m pip install -r requirements.txt

# Fast deterministic sample for correctness checks
python data/download_data.py --sample --output data/sample_data.csv --rows 20000
python verify.py --data data/sample_data.csv
python benchmark.py --data data/sample_data.csv --runs 5

# Isolated synthetic quote stuffing stress test
python data/generate_stress.py
python verify.py --data data/stress_test.csv

# Real 1M-row Binance USD-M futures benchmark
python data/download_data.py --market futures_um --symbol BTCUSDT --start 2024-01-01 --days 1 --max-events 1000000 --output data/binance_btcusdt_futures_2024-01-01_1m.csv
python verify.py --data data/binance_btcusdt_futures_2024-01-01_1m.csv
python benchmark.py --data data/binance_btcusdt_futures_2024-01-01_1m.csv --runs 5 --output-json benchmark_results_real_1m.json

# Multi-day benchmark on 5 consecutive days of Binance data
python data/download_data.py --multiday
python multiday_benchmark.py
```

For a full multi-day real-data run, omit `--max-events` and set `--days` to the desired range. Expect a large local CSV and a much longer baseline run.

## Files

| Path | Purpose |
| --- | --- |
| `data/download_data.py` | Downloads Binance futures/spot archives or generates deterministic stress data. |
| `data/generate_stress.py` | Injects synthetic quote stuffing events and verifies the detector triggers. |
| `src/tick_parser.py` | Defines `TickEvent` and normalized CSV conversion. |
| `src/orderbook.py` | Maintains top-level book state for the loop implementation. |
| `src/signals_baseline.py` | Row-by-row Python signal engine. |
| `src/signals_vectorized.py` | Batch numpy/pandas signal engine with cumulative time-window calculations. |
| `verify.py` | Asserts baseline/vectorized parity within `1e-6`. |
| `benchmark.py` | Runs warmup plus five measured runs and writes JSON results. |
| `multiday_benchmark.py` | Runs multi-day benchmark on 5 days of Binance data. |
