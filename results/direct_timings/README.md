# Direct timings: first measurements

Vincent's first measurements, timed inside each database on a different machine. These are his spreadsheet exports, unchanged. All values are in milliseconds.

| File | System | How it was timed |
|---|---|---|
| `kdb.csv` | kdb+ | `\t:1000` in q |
| `postgres.csv` | PostgreSQL | `EXPLAIN ANALYZE`, mean of 10 runs |

`\t:1000` gives the **total** time of 1,000 runs. Divide the kdb+ query values by 1,000 to get the time of one run.

The report does not use these values. The final values are in `results/direct_kdb.csv`, `results/direct_postgres.csv` and `results/ingestion.csv`, made by the scripts in `bench/`.
