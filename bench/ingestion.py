"""Bulk ingestion rate of kdb+ and PostgreSQL, from a CSV file into an empty table.

1. Writes one CSV file per data volume to /tmp/ingest/, in the Kaggle column
   order and with the header. Each file has the first N rows by the benchmark
   subset rule: newest date first, then ticker A to Z in byte order. The files
   go on the Linux file system, becuase reading from /mnt/c is slow.
2. kdb+: a new q process runs bench/ingestion.q, which loads each file into
   memory with loadKagglePrices from kdb-starter/setup.q.
3. PostgreSQL: for each load, TRUNCATE the test table and run CHECKPOINT (not
   timed), then time COPY ... FROM STDIN from the file plus the commit. This is
   what the psql command \\copy does. The test table is dropped at the end.

Each load is done 5 times, and the result is the median. The ingestion rate is
the number of rows divided by the time in seconds.
Writes results/ingestion.csv.
kdb+ keeps the table only in memory and writes no log. PostgreSQL writes the
table and its write-ahead log to disk and commits.
"""
import argparse
import csv
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "kdb-starter" / "all_stocks_5yr.csv"
SIZES = [10000, 50000, 100000, 250000, 619040]
# The same column list as the import in postgresSQL/README.md.
COPY_SQL = ("COPY ingest_test (trade_date, open_price, high_price, low_price, close_price, volume, symbol) "
            "FROM STDIN WITH (FORMAT csv, HEADER true)")
FIELDS = ["time", "db", "size", "runs", "median_ms", "min_ms", "max_ms", "rows_per_s", "file_bytes", "runs_ms"]


def write_subsets(out_dir, sizes):
    """Write sub_<N>.csv for each size. The lines are copied unchanged from the source file."""
    lines = SOURCE.read_text(encoding="utf-8").splitlines()
    header, rows = lines[0], lines[1:]
    if header != "date,open,high,low,close,volume,Name":
        sys.exit(f"Unexpected header in {SOURCE}: {header}")
    # Sort by ticker first, then by date. The second sort keeps teh ticker order
    # for rows with the same date, so the result is newest date first, then ticker A to Z.
    rows.sort(key=lambda line: line.rsplit(",", 1)[1])
    rows.sort(key=lambda line: line[:10], reverse=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {}
    for n in sizes:
        path = out_dir / f"sub_{n}.csv"
        path.write_text("\n".join([header, *rows[:n]]) + "\n", encoding="utf-8")
        # Print a short summary, to compare with the subsets in the 2 databases.
        volume = sum(int(r.split(",")[5] or 0) for r in rows[:n])
        print(f"Wrote {path}: {n:,} rows, oldest date {rows[n - 1][:10]}, total volume {volume:,}")
        paths[n] = path
    return paths


def time_kdb(paths, reps):
    """Run bench/ingestion.q in a new q process and read the load times it prints."""
    cmd = ["q", "bench/ingestion.q", "-dir", str(next(iter(paths.values())).parent), "-reps", str(reps),
           "-sizes", *map(str, paths)]
    proc = subprocess.run(cmd, cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    times = {n: [] for n in paths}
    for line in proc.stdout.splitlines():
        if line.startswith("kdb,"):
            _, size, _, ms = line.split(",")
            times[int(size)].append(float(ms))
    # Stop if q did not finish every load, and show what it printed.
    if any(len(t) != reps for t in times.values()):
        sys.exit(f"q did not finish all loads.\n--- q output ---\n{proc.stdout}\n{proc.stderr}")
    return times


def time_postgres(paths, reps):
    """Load each file into an empty test table and time each load."""
    times = {n: [] for n in paths}
    with psycopg.connect() as conn:
        # A new empty table with the same columns as stock_prices.
        conn.execute("DROP TABLE IF EXISTS ingest_test")
        conn.execute("CREATE TABLE ingest_test (LIKE stock_prices)")
        conn.commit()
        try:
            for n, path in paths.items():
                for _ in range(reps):
                    # Empty the table, and start each load with no changed pages from the last one.
                    conn.execute("TRUNCATE ingest_test")
                    conn.commit()
                    conn.execute("CHECKPOINT")
                    conn.commit()
                    # The timed part: send the file with COPY, then commit.
                    t0 = time.perf_counter()
                    with conn.cursor() as cur, cur.copy(COPY_SQL) as copy, path.open("rb") as f:
                        while chunk := f.read(1 << 20):
                            copy.write(chunk)
                    conn.commit()
                    times[n].append((time.perf_counter() - t0) * 1000)
                    # Check that every row arived.
                    count = conn.execute("SELECT count(*) FROM ingest_test").fetchone()[0]
                    conn.commit()
                    if count != n:
                        sys.exit(f"PostgreSQL loaded {count} rows from {path}, expected {n}")
        finally:
            # Remove the test table, even if something failed.
            conn.rollback()
            conn.execute("DROP TABLE IF EXISTS ingest_test")
            conn.commit()
    return times


def main():
    p = argparse.ArgumentParser(description="Measure the bulk ingestion rate of kdb+ and PostgreSQL.")
    p.add_argument("--reps", type=int, default=5, help="loads per data volume")
    p.add_argument("--dir", type=Path, default=Path("/tmp/ingest"), help="folder for the subset CSV files")
    p.add_argument("--out", type=Path, help="CSV file (default: results/ingestion.csv)")
    args = p.parse_args()
    out = args.out or ROOT / "results" / "ingestion.csv"

    paths = write_subsets(args.dir, SIZES)
    results = []
    # Time kdb+ first, then PostgreSQL, never both at the same time.
    for db, timer in [("kdb", time_kdb), ("postgres", time_postgres)]:
        print(f"Timing {db} ...")
        for n, runs in timer(paths, args.reps).items():
            median = statistics.median(runs)
            results.append({
                "time": datetime.now().isoformat(timespec="seconds"), "db": db, "size": n, "runs": len(runs),
                "median_ms": median, "min_ms": min(runs), "max_ms": max(runs),
                "rows_per_s": n / (median / 1000), "file_bytes": paths[n].stat().st_size,
                "runs_ms": ";".join(f"{t:.3f}" for t in runs),
            })
            print(f"  {db:<8} {n:>7,} rows  median {median:9.2f} ms  {n / (median / 1000):12,.0f} rows/s")

    # Save all the results in one CSV file.
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        writer.writerows(results)
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
