"""Run every benchmark combination through the live benchmark server and save the results.

Start kdb+ and the benchmark server first, both from frontend/ (see frontend/README.md):
    q serve.q -p 5001
    npm start

Then, from the repository root:
    python3 bench/run_benchmarks.py # full run
    python3 bench/run_benchmarks.py --repeats 1 --runs 10 --clients 1  # quick check

Each test is one call to the server's /api/run endpoint, so the timing is done by
server.mjs exactly as on the web page. Every result is written to the CSV file as
soon as it arrives, so an interupted run keeps what it has measured.
"""
import argparse
import csv
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The databases, queries, data volumes and client counts of the full run.
DATABASES = ["kdb", "postgres"]
QUERIES = ["stockPrices", "dailyVolume", "closingPrices"]
SIZES = [10000, 50000, 100000, 250000, 619040]
CLIENTS = [1, 2, 4, 8, 16]
# Every query reads only the newest 8 trading days, which every subset contains,
# so both databases must return these row counts at every size.
EXPECTED_ROWS = {"stockPrices": 8, "dailyVolume": 4040, "closingPrices": 505}
# The columns of the results CSV file.
FIELDS = ["time", "repeat", "db", "query", "size", "clients", "runs", "rows", "rows_ok",
          "mean_ms", "p50_ms", "p95_ms", "p99_ms", "max_ms", "qps", "error"]
MAX_RUNS = 500  # limit enforced by server.mjs
KDB_MAX_CONNECTIONS = 16  # KDB-X Community Edition limit per q process


def int_list(text):
    """Read a comma separated list of numbers, for example 1,2,4."""
    return [int(x) for x in text.split(",")]


def str_list(text):
    """Read a comma separated list of names, for example kdb,postgres."""
    return text.split(",")


def parse_args():
    p = argparse.ArgumentParser(description="Run all benchmark tests and save the results as CSV.")
    p.add_argument("--server", default="http://localhost:3000", help="benchmark server address")
    p.add_argument("--runs", type=int, default=100, help=f"timed runs per client (1-{MAX_RUNS})")
    p.add_argument("--repeats", type=int, default=3, help="how many times to repeat the whole set")
    p.add_argument("--clients", type=int_list, default=CLIENTS, help="comma-separated client counts")
    p.add_argument("--sizes", type=int_list, default=SIZES, help="comma-separated data volumes")
    p.add_argument("--queries", type=str_list, default=QUERIES, help="comma-separated query names")
    p.add_argument("--dbs", type=str_list, default=DATABASES, help="comma-separated databases")
    p.add_argument("--pause", type=float, default=0.5,
                   help="seconds to wait between tests, so connections close before the next test")
    p.add_argument("--timeout", type=float, default=600, help="seconds to wait for one test")
    p.add_argument("--out", type=Path, help="CSV file to write (default: results/benchmark.csv)")
    args = p.parse_args()

    # Stop early with a clear message if an option is out of range.
    if not 1 <= args.runs <= MAX_RUNS:
        p.error(f"--runs must be between 1 and {MAX_RUNS}")
    if args.repeats < 1:
        p.error("--repeats must be at least 1")
    for name, given, allowed in [("--dbs", args.dbs, DATABASES), ("--queries", args.queries, QUERIES),
                                 ("--sizes", args.sizes, SIZES)]:
        unknown = [x for x in given if x not in allowed]
        if unknown:
            p.error(f"{name}: unknown value(s) {unknown}; choose from {allowed}")
    if "kdb" in args.dbs and max(args.clients) > KDB_MAX_CONNECTIONS:
        p.error(f"kdb+ Community Edition allows at most {KDB_MAX_CONNECTIONS} connections; "
                f"lower --clients")
    return args


def call(server, path, timeout):
    """GET a JSON endpoint. Server-side failures come back as {'error': ...}."""
    try:
        with urllib.request.urlopen(server + path, timeout=timeout) as res:
            return json.load(res)
    except urllib.error.HTTPError as err:
        try:
            return json.load(err)
        except ValueError:
            return {"error": f"HTTP {err.code}"}


def main():
    args = parse_args()
    server = args.server.rstrip("/")
    # Check that the server is running before starting.
    try:
        call(server, "/api/health", 10)
    except (urllib.error.URLError, TimeoutError):
        sys.exit(f"Cannot reach the benchmark server at {server}.\n"
                 "Start kdb+ and the server first (see frontend/README.md).")

    out = args.out or ROOT / "results" / "benchmark.csv"
    out.parent.mkdir(parents=True, exist_ok=True)

    # One test for each repeat, data volume, query and number of clients.
    tests = [(repeat, size, query, clients)
             for repeat in range(1, args.repeats + 1)
             for size in args.sizes
             for query in args.queries
             for clients in args.clients]
    total = len(tests) * len(args.dbs)
    print(f"Running {total} tests ({args.runs} runs per client, {args.repeats} repeats). "
          f"Saving to {out}")

    done = failed = 0
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        try:
            for repeat, size, query, clients in tests:
                # Swap which database goes first on every other repeat, so niether
                # one always runs straight after the other.
                dbs = args.dbs if repeat % 2 else args.dbs[::-1]
                for db in dbs:
                    params = urllib.parse.urlencode(
                        {"db": db, "query": query, "size": size, "clients": clients, "runs": args.runs})
                    try:
                        result = call(server, "/api/run?" + params, args.timeout)
                    except (urllib.error.URLError, TimeoutError) as err:
                        sys.exit(f"\nLost contact with the server ({getattr(err, 'reason', err)}). "
                                 f"Results so far are in {out}")

                    # Make one CSV row from the result, and print one progress line.
                    row = {"time": datetime.now().isoformat(timespec="seconds"), "repeat": repeat,
                           "db": db, "query": query, "size": size, "clients": clients,
                           "runs": args.runs, "error": result.get("error", "")}
                    done += 1
                    label = (f"[{done:>{len(str(total))}}/{total}] {db:<8} {query:<13} {size:>7,} rows "
                             f"{clients:>2} client{'s' if clients > 1 else ' '}")
                    if row["error"]:
                        failed += 1
                        print(f"{label}  FAILED: {row['error']}")
                    else:
                        rows_ok = result["rows"] == EXPECTED_ROWS[query]
                        row.update(rows=result["rows"], rows_ok=rows_ok, qps=result["qps"],
                                   **{f"{k}_ms": result[k] for k in ("mean", "p50", "p95", "p99", "max")})
                        warning = "" if rows_ok else f"  WARNING: {result['rows']} rows, expected {EXPECTED_ROWS[query]}"
                        print(f"{label}  p50 {result['p50']:8.3f} ms  {result['qps']:9,.1f} queries/s{warning}")
                    # Write the row to disk now, so a stopped run keeps it.
                    writer.writerow(row)
                    f.flush()
                    time.sleep(args.pause)
        except KeyboardInterrupt:
            print(f"\nStopped. {done} results so far are in {out}")
            return

    print(f"\nSaved {done} results to {out} ({failed} failed).")
    print(f"Make the charts with: python3 bench/make_charts.py \"{out}\"")


if __name__ == "__main__":
    main()
