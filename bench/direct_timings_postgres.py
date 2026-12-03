"""Direct query timings for PostgreSQL

For each data volume, the script prepares the 3 queries from
postgresSQL/queries.sql against the bench_subset_N table, runs each one once as a
warm-up, and then runs it 10 times with EXPLAIN (ANALYZE, FORMAT JSON). It
records the Execution Time and Planning Time that PostgreSQL reports, and how
many runs used a paralell plan or a generic plan. PostgreSQL can change from a
custom plan to a generic plan after 5 runs of a prepared statement; the
benchmark server prepares its statements in the same way.
Writes results/direct_postgres.csv.
"""
import argparse
import csv
import re
import statistics
import sys
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parent.parent
SIZES = [10000, 50000, 100000, 250000, 619040]
# Each PREPARE name in postgresSQL/queries.sql, with the query name the benchmark
# uses for it and the parameters the benchmark sends.
QUERIES = {
    "stock_prices_range": ("stockPrices", ["AAPL", "2018-01-29", "2018-02-07"]),
    "daily_volume": ("dailyVolume", ["2018-01-29", "2018-02-07"]),
    "closing_prices": ("closingPrices", ["2018-02-07"]),
}
# Every query returns the same number of rows at every size.
EXPECTED_ROWS = {"stockPrices": 8, "dailyVolume": 4040, "closingPrices": 505}
FIELDS = ["time", "query", "size", "runs", "rows", "rows_ok", "mean_exec_ms", "median_exec_ms",
          "min_exec_ms", "max_exec_ms", "mean_plan_ms", "parallel_runs", "generic_plan_runs",
          "jit_runs", "plans"]


def read_prepares():
    """Read the PREPARE statements from postgresSQL/queries.sql.

    Returns a dict from each statement name to the rest of its text, which starts
    with the parameter types and the word AS.
    """
    # Drop the SQL coments first, so they cannot confuse the search.
    text = re.sub(r"--[^\n]*", "", (ROOT / "postgresSQL" / "queries.sql").read_text(encoding="utf-8"))
    found = dict(re.findall(r"PREPARE\s+(\w+)\s*(\(.*?\)\s+AS\s+.*?);", text, re.S))
    missing = set(QUERIES) - set(found)
    if missing:
        sys.exit(f"postgresSQL/queries.sql has no PREPARE for {sorted(missing)}")
    return found


def nodes(plan):
    """Give every node of a plan tree, starting at the top."""
    yield plan
    for child in plan.get("Plans", []):
        yield from nodes(child)


def shape(plan):
    """Short plan description, for example Sort > Gather > Parallel Seq Scan."""
    names = [("Parallel " if n.get("Parallel Aware") else "") + n["Node Type"] for n in nodes(plan)]
    return " > ".join(names)


def is_generic(plan):
    """A generic plan shows the parameters as $1, $2 and so on, not the values."""
    return any(re.search(r"\$\d", str(v)) for n in nodes(plan) for v in n.values() if isinstance(v, str))


def ensure_subset(conn, size):
    """Make bench_subset_N the same way as frontend/server.mjs, if it does not exist yet."""
    if conn.execute("SELECT to_regclass(%s)", [f"bench_subset_{size}"]).fetchone()[0] is None:
        print(f"Making bench_subset_{size}")
        conn.execute(f'CREATE TABLE IF NOT EXISTS bench_subset_{size} AS SELECT * FROM stock_prices '
                     f'ORDER BY trade_date DESC, symbol COLLATE "C" ASC LIMIT {size}')
        conn.execute(f"ANALYZE bench_subset_{size}")


def main():
    p = argparse.ArgumentParser(description="Time the benchmark queries inside PostgreSQL.")
    p.add_argument("--runs", type=int, default=10, help="timed EXPLAIN ANALYZE runs per query")
    p.add_argument("--out", type=Path, help="CSV file (default: results/direct_postgres.csv)")
    args = p.parse_args()
    out = args.out or ROOT / "results" / "direct_postgres.csv"

    prepares = read_prepares()
    results = []
    with psycopg.connect(autocommit=True) as conn:
        # Print the settings that can change the plans, so the output shows them.
        settings = ["server_version", "max_parallel_workers_per_gather", "jit", "plan_cache_mode",
                    "shared_buffers", "work_mem"]
        print(", ".join(f"{s}={conn.execute(f'SHOW {s}').fetchone()[0]}" for s in settings))
        for size in SIZES:
            ensure_subset(conn, size)
            for name, (query, params) in QUERIES.items():
                # Prepare the query against the subset table instead of stock_prices.
                stmt = f"{name}_{size}"
                body = prepares[name]
                if body.count("FROM stock_prices") != 1:
                    sys.exit(f"Cannot find 'FROM stock_prices' in PREPARE {name}")
                conn.execute(f"PREPARE {stmt} " + body.replace("FROM stock_prices", f"FROM bench_subset_{size}"))
                execute = sql.SQL("EXECUTE {}({})").format(
                    sql.Identifier(stmt), sql.SQL(", ").join(sql.Literal(v) for v in params))

                # One warm-up run, which also checks the row count.
                rows = len(conn.execute(execute).fetchall())
                # The timed runs. Each one returns the plan as JSON with the times in it.
                runs = [conn.execute(sql.SQL("EXPLAIN (ANALYZE, FORMAT JSON) ") + execute).fetchone()[0][0]
                        for _ in range(args.runs)]

                exec_ms = [r["Execution Time"] for r in runs]
                plans = [shape(r["Plan"]) for r in runs]
                result = {
                    "time": datetime.now().isoformat(timespec="seconds"), "query": query, "size": size,
                    "runs": args.runs, "rows": rows, "rows_ok": rows == EXPECTED_ROWS[query],
                    "mean_exec_ms": statistics.mean(exec_ms), "median_exec_ms": statistics.median(exec_ms),
                    "min_exec_ms": min(exec_ms), "max_exec_ms": max(exec_ms),
                    "mean_plan_ms": statistics.mean(r["Planning Time"] for r in runs),
                    "parallel_runs": sum("Parallel" in s or "Gather" in s for s in plans),
                    "generic_plan_runs": sum(is_generic(r["Plan"]) for r in runs),
                    "jit_runs": sum("JIT" in r for r in runs),
                    # Each different plan shape, with how many runs used it.
                    "plans": " | ".join(f"{s} (x{plans.count(s)})" for s in dict.fromkeys(plans)),
                }
                results.append(result)
                warning = "" if result["rows_ok"] else f"  WARNING: {rows} rows, expected {EXPECTED_ROWS[query]}"
                print(f"{query:<13} {size:>7,} rows  mean {result['mean_exec_ms']:8.3f} ms  "
                      f"parallel {result['parallel_runs']}/{args.runs}  generic {result['generic_plan_runs']}/{args.runs}"
                      f"{warning}")
                conn.execute(f"DEALLOCATE {stmt}")

    # Save all the results in one CSV file.
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        writer.writerows(results)
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
