// Serves index.html and runs the benchmark queries live against kdb+ and PostgreSQL.
// Before starting:
//   1. In kdb-starter/: q serve.q -p 5001
//   2. PostgreSQL running with stock_prices loaded. Connection comes from the usual
//      PGHOST / PGPORT / PGUSER / PGPASSWORD / PGDATABASE environment variables.
// Start from the repository root:
//   npm install
//   PGUSER=postgres PGDATABASE=stock_market_benchmark node server.mjs
// Then open public/index.html (double-click works) or http://localhost:3000.
import express from "express";
import nodeq from "node-q";
import pg from "pg";

const SIZES = [10000, 50000, 100000, 250000, 619040];
const KDB_PORT = Number(process.env.KDB_PORT ?? 5001);


const kdbQueries = {
  stockPrices: (size) => `stockPrices[subsets ${size};\`AAPL;2018.01.29 2018.02.07]`,
  dailyVolume: (size) => `0!dailyVolume[subsets ${size};2018.01.29 2018.02.07]`,
  closingPrices: (size) => `closingPrices[subsets ${size};2018.02.07]`,
};
//postgreSQL uses one table per size created on start.
const pgQueries = {
  stockPrices: (size) => ({
    text: `SELECT trade_date AS date, close_price AS close FROM bench_subset_${size}
           WHERE symbol = $1 AND trade_date BETWEEN $2 AND $3 ORDER BY trade_date ASC`,
    values: ["AAPL", "2018-01-29", "2018-02-07"],
  }),
  dailyVolume: (size) => ({
    text: `SELECT trade_date AS date, symbol, SUM(volume) AS "totalVolume" FROM bench_subset_${size}
           WHERE trade_date BETWEEN $1 AND $2 GROUP BY trade_date, symbol
           ORDER BY trade_date ASC, symbol COLLATE "C" ASC`,
    values: ["2018-01-29", "2018-02-07"],
  }),
  closingPrices: (size) => ({
    text: `SELECT symbol, close_price AS close FROM bench_subset_${size}
           WHERE trade_date = $1 ORDER BY symbol COLLATE "C" ASC`,
    values: ["2018-02-07"],
  }),
};


const dbs = {
  kdb: {
    open: () =>
      new Promise((resolve, reject) =>
        nodeq.connect({ host: "localhost", port: KDB_PORT }, (err, con) => (err ? reject(err) : resolve(con)))
      ),
    run: (con, query, size) =>
      new Promise((resolve, reject) =>
        con.k(kdbQueries[query](size), (err, rows) => (err ? reject(err) : resolve(rows)))
      ),
    close: (con) => con.close(),
  },
  postgres: {
    open: async () => {
      const client = new pg.Client();
      await client.connect();
      return client;
    },
    //a named query is prepared once per connection
    run: async (client, query, size) =>
      (await client.query({ name: `${query}_${size}`, ...pgQueries[query](size) })).rows,
    close: (client) => client.end(),
  },
};

//builds one PostgreSQL table per size with the same subset rule as kdb

async function preparePostgres() {
  const client = await dbs.postgres.open();
  try {
    for (const size of SIZES) {
      await client.query(
        `CREATE TABLE IF NOT EXISTS bench_subset_${size} AS SELECT * FROM stock_prices
         ORDER BY trade_date DESC, symbol COLLATE "C" ASC LIMIT ${size}`
      );
      await client.query(`ANALYZE bench_subset_${size}`);
    }
  } finally {
    await client.end();
  }
}


const pct = (sorted, p) => sorted[Math.max(0, Math.ceil(p * sorted.length) - 1)];


async function measure(db, query, size, clients, runs) {
  const cons = await Promise.all(Array.from({ length: clients }, () => db.open()));
  try {
    const rows = await db.run(cons[0], query, size);
    await Promise.all(cons.slice(1).map((c) => db.run(c, query, size)));
    const times = [];
    const start = performance.now();
    await Promise.all(
      cons.map(async (c) => {
        for (let i = 0; i < runs; i++) {
          const t0 = performance.now();
          await db.run(c, query, size);
          times.push(performance.now() - t0);
        }
      })
    );
    const seconds = (performance.now() - start) / 1000;
    times.sort((a, b) => a - b);
    return {
      rows: rows.length,
      mean: times.reduce((sum, t) => sum + t, 0) / times.length,
      p50: pct(times, 0.5),
      p95: pct(times, 0.95),
      p99: pct(times, 0.99),
      max: times[times.length - 1],
      qps: times.length / seconds,
    };
  } finally {
    await Promise.all(cons.map((c) => db.close(c)));
  }
}

try {
  await preparePostgres();
} catch (err) {
  console.warn(`PostgreSQL not ready, its queries will fail: ${err.message}`);
}

const app = express();
app.use(express.static("public"));


app.use((req, res, next) => {
  if (req.headers.origin === "null") res.set("Access-Control-Allow-Origin", "null");
  next();
});

//check the server is running.
app.get("/api/health", (req, res) => res.json({ ok: true }));


app.get("/api/run", async (req, res) => {
  const { db, query } = req.query;
  const size = Number(req.query.size);
  const clients = Number(req.query.clients ?? 1);
  const runs = Number(req.query.runs ?? 20);
  if (!dbs[db]) return res.status(400).json({ error: `Unknown database: ${db}` });
  if (!kdbQueries[query]) return res.status(400).json({ error: `Unknown query: ${query}` });
  if (!SIZES.includes(size)) return res.status(400).json({ error: `Unknown size: ${req.query.size}` });
  if (!(clients >= 1 && clients <= 32)) return res.status(400).json({ error: "clients must be 1 to 32" });
  if (!(runs >= 1 && runs <= 500)) return res.status(400).json({ error: "runs must be 1 to 500" });
  try {
    res.json(await measure(dbs[db], query, size, clients, runs));
  } catch (err) {
    res.status(502).json({ error: `${db} failed: ${err.message || err.code || err}` });
  }
});

app.listen(3000, () => console.log("Open http://localhost:3000"));
