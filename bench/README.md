# Benchmark scripts

These scripts time kdb+ and PostgreSQL and save the results in `results/`. `make_charts.py` then makes the report's figures and latency table.

You need kdb+, PostgreSQL and the live query page set up as in `kdb-starter/`, `postgresSQL/` and `frontend/`, all in one Ubuntu (WSL) instance. Use the Linux Node.js: `which node` must not show `/mnt/c/`. You also need Python 3 with matplotlib and psycopg 3, and the PostgreSQL connection variables:

```bash
sudo apt install -y python3-matplotlib python3-psycopg
export PGHOST=localhost PGUSER=postgres PGPASSWORD=postgres PGDATABASE=stock_market_benchmark
```

## Run

From the repository root:

1. Start kdb+ and the server in two terminals, and leave them open:

   ```bash
   cd frontend && q serve.q -p 5001
   cd frontend && npm start
   ```

2. Run the full benchmark (450 tests). It writes `results/benchmark.csv`:

   ```bash
   python3 bench/run_benchmarks.py
   ```

3. Make the figures and the latency table in `Final_Report/generated/`:

   ```bash
   python3 bench/make_charts.py
   ```

4. Time the queries inside each database, then the bulk load. Don't run these during step 2:

   ```bash
   (cd frontend && q ../bench/direct_timings.q)
   python3 bench/direct_timings_postgres.py
   python3 bench/ingestion.py
   ```

   These write `results/direct_kdb.csv`, `results/direct_postgres.csv` and `results/ingestion.csv`.

Each script overwrites its results file. For a quick test, write somewhere else:

```bash
python3 bench/run_benchmarks.py --repeats 1 --runs 10 --clients 1 --out /tmp/test.csv
```

Run any Python script with `--help` to see its options.

## Notes

- KDB-X Community Edition allows at most 16 connections per q process, so the runner stops at 16 clients.
- With many clients, the Node.js server can be the limit, not the database. See `results/harness_cpu_check.md`.
- `server.mjs` makes the `bench_subset_*` tables only if they don't exist. If you reload `stock_prices`, drop them first.
