/ Loads the data and answers queries from server.mjs.
/ Run from this folder, with all_stocks_5yr.csv beside setup.q:
/   q serve.q -p 5001
/ On a plain port q answers one client at a time, so extra clients queue.
/ To let q answer reads in parallel, start it with a negative port and threads:
/   q serve.q -p -5001 -s 4

\l ../kdb-starter/setup.q
\l ../kdb-starter/queries.q

prices:loadKagglePrices["../kdb-starter/all_stocks_5yr.csv"];
ordered:benchmarkOrder prices;

/ One subset per benchmark size, built once so only the queries are timed.
subsets:benchmarkSizes!{(x&count ordered)#ordered} each benchmarkSizes;

-1 "Ready on port ",string system "p";
