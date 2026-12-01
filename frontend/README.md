# Live query page

Runs the benchmark queries live against kdb+ and PostgreSQL.

You need kdb+ and PostgreSQL set up as in `kdb-starter/` and `postgresSQL/`, plus [Node.js](https://nodejs.org)
Put `all_stocks_5yr.csv` in `kdb-starter/`.

## Run

1. Install the packages (once). In PowerShell, from this `frontend` folder:

   ```powershell
   npm install
   ```

2. Start kdb+. In Ubuntu (WSL), from this `frontend` folder, and leave it open:

   ```bash
   q serve.q -p 5001
   ```

3. Start the server. In PowerShell, from this `frontend` folder, and leave it open:

   ```powershell
   $env:PGUSER="postgres"; $env:PGDATABASE="stock_market_benchmark"; $env:PGPASSWORD="your-password"; npm start
   ```

4. Double-click `public/index.html`, or go to http://localhost:3000.
