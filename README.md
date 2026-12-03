# KDB-Performance-Analysis

CS4411 project: the architecture and performance of kdb+ (KDB-X Community Edition), compared with PostgreSQL 18 on the Kaggle S&P 500 daily prices.

| Folder | Contents |
|---|---|
| `kdb-starter/` | kdb+ loader and benchmark queries |
| `postgresSQL/` | PostgreSQL table and benchmark queries |
| `frontend/` | Live query page and benchmark server |
| `bench/` | Benchmark, timing and chart scripts |
| `results/` | Raw results behind the report |
| `Final_Report/` | The report (LaTeX source and `report.pdf`) |

Set up `kdb-starter/` and `postgresSQL/` first, then `frontend/`. To repeat the measurements, see `bench/README.md`.

Tested on Ubuntu 24.04 (WSL 2) with KDB-X Community Edition 5.0, PostgreSQL 18.7, Node.js 24 and Python 3.12. The report's methodology section lists the full environment.
