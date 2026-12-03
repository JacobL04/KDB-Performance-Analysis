"""Make the report's result figures and the latency table from benchmark results.

Note: needs matplotlib (on Ubuntu: sudo apt install python3-matplotlib).
Writes to Final_Report/generated/:
1. latency_vs_size.pdf (Figure: median latency against data volume)
2. throughput_vs_clients.pdf (Figure: throughput against number of clients)
3. tail_vs_clients.pdf (Figure: p95 and p99 latency against number of clients)
4. latency_full_table.tex (Table: latency and throughput at the largest data volume
plus a PNG copy of each figure for the slides. The report picks these files up
automatically the next time it is compiled.)

When a test was repeated, each point is the median of the repeats and the shaded
band shows the lowest and hightest repeat.
"""
import argparse
import csv
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402  (backend must be set first)
from matplotlib.ticker import FixedLocator, FuncFormatter, LogLocator, NullFormatter  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
QUERIES = ["stockPrices", "dailyVolume", "closingPrices"]
# name, colour, marker. A blue and an orange that colour-blind readers can tell
# apart; the marker shape is a second cue, so the charts also read in greyscale print.
SYSTEMS = {"kdb": ("kdb+", "#257de0", "o"), "postgres": ("PostgreSQL", "#f47230", "s")}
# Colours for text, grid lines, axes and the background.
INK, INK_2, GRID, AXIS, SURFACE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"
# The result columns that are combined over the repeats.
METRICS = ["mean_ms", "p50_ms", "p95_ms", "p99_ms", "max_ms", "qps"]

# One plain style for all figures: small fonts, light grid, no top or rigth axis line.
plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Segoe UI", "Helvetica", "Arial", "DejaVu Sans"],
    "font.size": 8,
    "axes.edgecolor": AXIS,
    "axes.linewidth": 0.75,
    "axes.labelcolor": INK_2,
    "axes.titlesize": 9,
    "axes.titlecolor": INK,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "axes.grid.axis": "y",
    "grid.color": GRID,
    "grid.linewidth": 0.75,
    "xtick.color": INK_2,
    "ytick.color": INK_2,
    "xtick.major.size": 0,
    "ytick.major.size": 0,
    "xtick.minor.size": 0,
    "ytick.minor.size": 0,
    "legend.frameon": False,
    "pdf.fonttype": 42,  # keep text as text in the PDF
    "savefig.facecolor": SURFACE,
})


def fmt_ms(v):
    """Same rounding as the web page: 3 decimals below 1 ms, otherwise 2."""
    return f"{v:.3f}" if v < 1 else f"{v:,.2f}"


def fmt_qps(v):
    """Throughput with no decimals, or 1 decimal below 10 queries/s."""
    return f"{v:,.0f}" if v >= 10 else f"{v:.1f}"


def fmt_short(v):
    """Compact value for a label at the end of a line."""
    if v >= 100:
        return f"{v:,.0f}"
    return f"{v:.1f}" if v >= 10 else f"{v:.2f}" if v >= 1 else f"{v:.3f}"


def fmt_tick(v, _pos=None):
    """Axis label for a log scale: whole numbers from 1 up, short decimals below 1."""
    return f"{v:,.0f}" if v >= 1 else f"{v:g}"


def fmt_rows(v, _pos=None):
    """Number of rows in thousands, for the data volume axis."""
    return f"{v / 1000:,.0f}"


def load(paths):
    """Read the results files and keep only the tests that passed."""
    rows, failed, wrong_rows = [], 0, 0
    for path in paths:
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["error"]:
                    failed += 1
                elif r["rows_ok"] != "True":
                    wrong_rows += 1
                else:
                    rows.append(r)
    if failed:
        print(f"Left out {failed} failed tests.")
    if wrong_rows:
        print(f"Left out {wrong_rows} tests that returned the wrong number of rows.")
    if not rows:
        sys.exit("No usable results in the CSV file(s).")
    return rows


def aggregate(rows):
    """Group the tests by database, query, data volume and number of clients.

    For each group and each metric, give the median, the lowest and the highest
    value over the repeats.
    """
    groups = defaultdict(list)
    for r in rows:
        groups[(r["db"], r["query"], int(r["size"]), int(r["clients"]))].append(r)
    stats = {}
    for key, group in groups.items():
        stats[key] = {}
        for metric in METRICS:
            values = [float(r[metric]) for r in group]
            stats[key][metric] = (statistics.median(values), min(values), max(values))
    return stats


def style_log_y(ax):
    """Log y axis with readable tick labels."""
    ax.set_yscale("log")
    ax.autoscale_view()
    low, high = ax.get_ylim()
    # Ticks at 1, 2 and 5 of each decade for narow ranges; one per decade for wide ones.
    subs = (1.0,) if high / low > 300 else (1.0, 2.0, 5.0)
    ax.yaxis.set_major_locator(LogLocator(base=10, subs=subs))
    ax.yaxis.set_major_formatter(FuncFormatter(fmt_tick))
    ax.yaxis.set_minor_formatter(NullFormatter())


def style_x(ax, ticks, formatter, right_room):
    """Log x axis with a tick at each tested value and room on the right for end labels."""
    ax.set_xscale("log")
    ax.xaxis.set_major_locator(FixedLocator(ticks))
    ax.xaxis.set_major_formatter(FuncFormatter(formatter))
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.set_xlim(ticks[0] / 1.3, ticks[-1] * right_room)


def plot_panel(ax, stats, query, xs_for, point_key, metric):
    """Draw one line per system; label the line ends unless they are too close to read."""
    ends = {}
    for db, (name, color, marker) in SYSTEMS.items():
        xs = [x for x in xs_for if point_key(db, x) in stats]
        if not xs:
            continue
        med, lo, hi = zip(*(stats[point_key(db, x)][metric] for x in xs))
        ax.fill_between(xs, lo, hi, color=color, alpha=0.10, linewidth=0)
        ax.plot(xs, med, color=color, linewidth=1.5, marker=marker, markersize=6,
                markeredgecolor=SURFACE, markeredgewidth=1.2, solid_capstyle="round",
                solid_joinstyle="round", label=name, zorder=3)
        ends[db] = (xs[-1], med[-1])
    values = [y for _, y in ends.values()]
    too_close = len(values) == 2 and max(values) / min(values) < 1.4
    if not too_close:
        for x, y in ends.values():
            ax.annotate(fmt_short(y), (x, y), xytext=(6, 0), textcoords="offset points",
                        va="center", fontsize=7, color=INK)
    ax.set_title(query, loc="left")


def finish(fig, axes, xlabel, out_dir, name):
    """Add the legend and the x label, then save the figure as PDF and PNG."""
    handles, labels = axes.flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper right", ncol=len(labels), handlelength=2.2,
               bbox_to_anchor=(1, 1.0), labelcolor=INK_2)
    fig.supxlabel(xlabel, color=INK_2, fontsize=8)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    paths = [out_dir / f"{name}.pdf", out_dir / f"{name}.png"]
    fig.savefig(paths[0])
    fig.savefig(paths[1], dpi=200)
    plt.close(fig)
    return paths


def latency_vs_size(stats, sizes, clients, out_dir):
    """Figure: median latency against data volume, one panel for each query."""
    fig, axes = plt.subplots(1, 3, figsize=(5.8, 2.4), sharey=True)
    for ax, query in zip(axes, QUERIES):
        plot_panel(ax, stats, query, sizes, lambda db, s: (db, query, s, clients), "p50_ms")
        style_x(ax, sizes, fmt_rows, right_room=2.6)
    style_log_y(axes[0])
    axes[0].set_ylabel("Median latency (ms)")
    return finish(fig, axes, "Rows in table (thousands)", out_dir, "latency_vs_size")


def throughput_vs_clients(stats, size, clients, out_dir):
    """Figure: throughput against number of clients, one panel for each query."""
    fig, axes = plt.subplots(1, 3, figsize=(5.8, 2.4), sharey=True)
    for ax, query in zip(axes, QUERIES):
        plot_panel(ax, stats, query, clients, lambda db, c: (db, query, size, c), "qps")
        style_x(ax, clients, lambda v, _p=None: f"{v:g}", right_room=2.4)
    style_log_y(axes[0])
    axes[0].set_ylabel("Throughput (queries/s)")
    return finish(fig, axes, "Concurrent clients", out_dir, "throughput_vs_clients")


def tail_vs_clients(stats, size, clients, out_dir):
    """Figure: p95 latency (top row) and p99 latency (bottom row) against number of clients."""
    fig, axes = plt.subplots(2, 3, figsize=(5.8, 4.2), sharex=True, sharey=True)
    for row, (metric, label) in enumerate([("p95_ms", "p95 latency (ms)"), ("p99_ms", "p99 latency (ms)")]):
        for ax, query in zip(axes[row], QUERIES):
            plot_panel(ax, stats, query, clients, lambda db, c: (db, query, size, c), metric)
            style_x(ax, clients, lambda v, _p=None: f"{v:g}", right_room=2.4)
            if row:
                ax.set_title("")
        axes[row][0].set_ylabel(label)
    style_log_y(axes[0][0])
    return finish(fig, axes, "Concurrent clients", out_dir, "tail_vs_clients")


def results_table(stats, size, clients, sources, out_dir):
    """The latency table as a LaTeX file: p50, p95 and throughput at the largest data volume."""
    lines = [f"% Made by bench/make_charts.py from {', '.join(sources)}. Do not edit by hand.",
             r"\begin{tabular}{@{}llrrr@{}}", r"\toprule",
             r"Query & System & p50 (ms) & p95 (ms) & Throughput (queries/s) \\", r"\midrule"]
    for query in QUERIES:
        first = True
        for db, (name, _, _) in SYSTEMS.items():
            s = stats.get((db, query, size, clients))
            cells = [fmt_ms(s["p50_ms"][0]), fmt_ms(s["p95_ms"][0]), fmt_qps(s["qps"][0])] if s else ["--"] * 3
            lines.append(f"{query if first else '':<13} & {name:<10} & " + " & ".join(cells) + r" \\")
            first = False
    lines += [r"\bottomrule", r"\end{tabular}", ""]
    path = out_dir / "latency_full_table.tex"
    path.write_text("\n".join(lines), encoding="utf-8")
    return [path]


def main():
    p = argparse.ArgumentParser(description="Make the report figures and the latency table from benchmark CSV files.")
    p.add_argument("csv", nargs="*", type=Path, help="results CSV file(s); default: results/benchmark.csv")
    p.add_argument("--out-dir", type=Path, default=ROOT / "Final_Report" / "generated")
    args = p.parse_args()

    # Use results/benchmark.csv if no file is given.
    paths = args.csv or [ROOT / "results" / "benchmark.csv"]
    for f in paths:
        if not f.exists():
            sys.exit(f"Cannot find {f}. Run bench/run_benchmarks.py first.")
    print("Reading " + ", ".join(str(f) for f in paths))

    stats = aggregate(load(paths))
    sizes = sorted({k[2] for k in stats})
    clients = sorted({k[3] for k in stats})
    # The report's captions assume 1 client for latency against size, and the full
    # 619,040 rows for the concurrency figures. Use the closest availible values.
    base_clients, full_size = clients[0], sizes[-1]
    if base_clients != 1 or full_size != 619040:
        print(f"Note: using {base_clients} client(s) and {full_size:,} rows; "
              "update the figure captions in the report to match.")

    # Make the 3 figures and the table, and list the files.
    args.out_dir.mkdir(parents=True, exist_ok=True)
    written = (latency_vs_size(stats, sizes, base_clients, args.out_dir)
               + throughput_vs_clients(stats, full_size, clients, args.out_dir)
               + tail_vs_clients(stats, full_size, clients, args.out_dir)
               + results_table(stats, full_size, base_clients, [f.name for f in paths], args.out_dir))
    print("Wrote:\n  " + "\n  ".join(str(f) for f in written))


if __name__ == "__main__":
    main()
