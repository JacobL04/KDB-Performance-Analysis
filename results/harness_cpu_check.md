# Harness CPU check (3 December 2026)

A diagnostic run after the full benchmark (`benchmark.csv`), to find
which process limits the throughput at 16 clients. It is not a benchmark result.

## Method

- Each check is one call to the benchmark server's `/api/run` endpoint, as the
  benchmark runner makes it.
- `top -b -d 0.5` ran during each call. The table gives the mean `%CPU` of each
  process over the samples in which the test was running.
- 100% is one full CPU thread. WSL sees 16 threads.
- The Node.js server is one process. It shows more than 100% because Node.js also
  uses helper threads, for example for garbage collection.
- The PostgreSQL value is the sum of all `postgres` processes: the backends and the
  parallel workers.

## Results (16 clients)

| Test | Rows | Throughput (queries/s) | Node.js | q | PostgreSQL |
|---|---|---|---|---|---|
| postgres dailyVolume | 10,000 | 342 | 114% | - | 86% |
| postgres dailyVolume | 619,040 | 213 | 110% | - | 347% |
| postgres stockPrices | 619,040 | 326 | 10% | - | 1,047% |
| kdb dailyVolume | 619,040 | 1,291 | 92% | 38% | - |
| kdb stockPrices | 619,040 | 7,021 | 40% | 83% | - |
| kdb closingPrices | 619,040 | 11,310 | 82% | 69% | - |

The kdb+ stockPrices and closingPrices tests were short (500 runs per client), so
they have only 1 or 2 samples.

## What it shows

- **dailyVolume (4,040 rows per result):** for both databases, the Node.js server
  uses a full CPU thread, and the database does not. The server decodes each
  result in a single JavaScript thread, so it limits the throughput. The
  dailyVolume throughput values in the benchmark are therefore limits of the
  benchmark server, not of kdb+ or PostgreSQL.
  - PostgreSQL results cost more to decode in Node.js (`pg`, text format, one
    JavaScript `Date` for each row) than kdb+ results (`node-q`, binary format).
    So the limit is lower for PostgreSQL (about 340 queries/s) than for kdb+
    (about 1,300 queries/s).
- **stockPrices (8 rows per result):**
  - PostgreSQL uses about 10.5 CPU threads, and Node.js uses 10%, so PostgreSQL
    itself is the limit.
  - kdb+'s single main thread is at about 83%, so q is close to its own limit.
- Note: PostgreSQL's `max_worker_processes` is 8 (the default). So all queries
  together can use at most 8 parallel workers.
