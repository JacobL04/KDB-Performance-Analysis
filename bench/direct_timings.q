/ Direct query timings for kdb+, without the network or Node.js.
/ Run from frontend/, because serve.q uses ../kdb-starter/ paths.
/ Run it in its own q process, and not while a benchmark is running:
/   cd frontend && q ../bench/direct_timings.q
/ For each data volume and query, \t:n runs the query n times and gives the
/ total time in ms. Each timing is done 3 times. The result is the median
/ total divided by n. Writes ../results/direct_kdb.csv.

/ load the data and build the same subsets as the benchmark server
\l serve.q

/ number of runs for each timing. \t gives the total in whole ms, so a large n keeps the error small
n:10000;
/ number of timings for each query and size
repeats:3;

/ the same query expresions as frontend/server.mjs
exprs:`stockPrices`dailyVolume`closingPrices!(
  {"stockPrices[subsets ",string[x],";`AAPL;2018.01.29 2018.02.07]"};
  {"0!dailyVolume[subsets ",string[x],";2018.01.29 2018.02.07]"};
  {"closingPrices[subsets ",string[x],";2018.02.07]"});

/ time one query at one size and return one row of the results table
time1:{[q;size]
  e:exprs[q] size;
  / run the timing 3 times and keep the totals
  totals:{[e;i] system "t:",string[n]," ",e}[e] each til repeats;
  m:med totals;
  -1 (string q)," ",(string size)," rows: totals ",(" " sv string totals)," ms, so ",(string m%n)," ms per run";
  `query`size`rows`runs_per_timing`totals_ms`median_total_ms`ms_per_run!(q;size;count value e;n;";" sv string totals;m;m%n)
  };

/ print the version so the output shows what was measured
-1 "KDB-X .z.K=",(string .z.K)," .z.k=",(string .z.k),", secondary threads: ",string system "s";

/ time every query at every size
t:raze {[s] time1[;s] each key exprs} each benchmarkSizes;

/ save the table as a CSV file
f:"../results/direct_kdb.csv";
(hsym `$f) 0: csv 0: t;
-1 "Saved ",f;
\\
