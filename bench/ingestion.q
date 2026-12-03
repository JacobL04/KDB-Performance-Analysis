/ Bulk ingestion into kdb+, from a CSV file into a table in memory.
/ bench/ingestion.py starts this script in a new q process, from the repository root:
/   q bench/ingestion.q -dir /tmp/ingest -reps 5 -sizes 10000 50000 100000 250000 619040
/ For each size it loads <dir>/sub_<size>.csv with loadKagglePrices, <reps> times.
/ It prints one line per load: kdb,<size>,<run>,<ms>

/ the CSV loader from kdb-starter/setup.q
\l kdb-starter/setup.q

/ read the command line options
o:.Q.opt .z.x;
dir:first o`dir;
reps:"J"$first o`reps;
sizes:"J"$o`sizes;

/ load one file one time and print how long it took
load1:{[size;i]
  f:dir,"/sub_",(string size),".csv";
  / free the memory of the last table first, this is not timed
  .Q.gc[];
  t0:.z.p;
  t:loadKagglePrices f;
  / .z.p has nanosecond resoluton, \t has only whole ms
  ms:1e-6*`long$.z.p-t0;
  / stop if the table does not have the expected number of rows
  if[size<>count t;'"wrong row count in ",f];
  -1 "kdb,",(string size),",",(string i+1),",",string ms;
  };

/ load each size the given number of times, then quit
{[s] load1[s] each til reps} each sizes;
\\
