# Performance Benchmark Report

Measured locally with `benchmarks/run_benchmarks.py` (raw JSON: `benchmarks/latest_results.json`).

- **Hardware:** Apple Silicon MacBook Pro (`Darwin 25.6.0 arm64`)
- **Python:** `3.12.16`
- **Methodology:** `time.perf_counter()` across repeated executions + `tracemalloc` peak traced memory. No fabricated estimates.

| Benchmark | Repetitions | Median (ms) | Min (ms) | Max (ms) | Peak Memory (MB) |
|---|---:|---:|---:|---:|---:|
| Returns + Rolling Vol (10,000 records) | 5 | 0.84 | 0.78 | 1.90 | 0.41 |
| Returns + Rolling Vol (100,000 records) | 5 | 2.65 | 2.52 | 3.43 | 3.92 |
| Returns + Rolling Vol (1,000,000 records) | 3 | 23.10 | 22.09 | 27.60 | 39.11 |
| Market Buy Simulation (100 L2 levels) | 5 | 2.25 | 2.21 | 2.34 | 0.07 |
| Market Buy Simulation (1,000 L2 levels) | 5 | 22.51 | 21.22 | 22.84 | 0.63 |
| Market Buy Simulation (10,000 L2 levels) | 5 | 253.46 | 238.16 | 276.11 | 6.33 |
| Multi-Exchange Execution Comparison (3 venues) | 7 | 4.52 | 4.04 | 4.92 | 0.08 |
| Smart Order Routing Simulation (3 venues) | 7 | 6.19 | 5.65 | 6.36 | 0.11 |
| Backtest MA Crossover (1,000 bars) | 5 | 31.07 | 30.12 | 31.56 | 0.31 |
| Excel 13-Sheet Workbook Generation | 3 | 135.94 | 132.74 | 136.91 | 2.55 |
| PDF Research Report Generation | 3 | 60.15 | 59.72 | 61.11 | 0.60 |

## Takeaways
- Vectorized NumPy/Pandas analytics process **1,000,000 records in 23.1 ms** (~39 MB peak memory).
- Exact `Decimal` L2 book-walking scales linearly with level count (2.25 ms for 100 levels, 22.51 ms for 1,000 levels, 253.46 ms for 10,000 levels) with tiny memory footprint.
- Multi-exchange comparison (4.52 ms) and greedy SOR (6.19 ms) are fast enough for interactive real-time simulation.
- Full institutional reporting (13-sheet Excel + PDF) completes in under 200 ms combined.
