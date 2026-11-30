#!/usr/bin/env python3
"""Slide-ready charts from a bench_compare run.

usage: python3 profiling/compare/plot.py RUN_DIR [--peak-gbs 360] [--svg]

RUN_DIR is the folder summarize.py wrote summary_*.csv into (e.g.
generated/compare/<run>/). PNGs (and SVGs with --svg) go to RUN_DIR/plots/:

  01_time_vs_qubits    time per circuit for CPU, CPU+merge, GPU, GPU+merge (log scale; --linear-time for linear)
  02_speedup           speedup over the plain CPU simulator (log scale)
  03_merging           fewer gates, and time saved by merging, on CPU and GPU
  04_gpu_breakdown     where GPU+merge time goes (share of total per phase)
  05_bandwidth         achieved memory bandwidth of the GPU kernels
  06_gpus              GPU+merge time on each GPU (only when the run has several GPUs)

Charts 01-05 are drawn once per GPU and gate set (file name suffix when there are several).
Shaded bands show the min-max range over the circuits of each size.
Needs matplotlib.
"""
import argparse
import csv
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
except ImportError:
    sys.exit("plot.py needs matplotlib (e.g. `conda install matplotlib` or `pip install --user matplotlib`)")

# ---------------------------------------------------------------- style
# Categorical colors (validated for color-vision deficiency, light surface).
# Color = hardware, line style = merging, so each variant reads two ways.
CPU_COLOR, GPU_COLOR = "#257de0", "#f47230"
MERGE_COLOR = "#00b894"
PHASE_COLORS = {                      # stacked-bar order, adjacent pairs validated
    "malloc_ms": "#6a4ce2", "copy_in_ms": "#f2a600", "kernels_ms": "#00b894",
    "copy_out_ms": "#ec4647", "other_ms": "#9c9c9c",
}
PHASE_LABELS = {"malloc_ms": "cudaMalloc", "copy_in_ms": "copy to GPU", "kernels_ms": "gate kernels",
                "copy_out_ms": "copy to host", "other_ms": "other (host)"}
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"

VARIANTS = [  # key, label, color, linestyle
    ("cpu_ms", "CPU", CPU_COLOR, "--"),
    ("cpu_fuse_ms", "CPU + merge", CPU_COLOR, "-"),
    ("gpu_ms", "GPU", GPU_COLOR, "--"),
    ("gpu_fuse_ms", "GPU + merge", GPU_COLOR, "-"),
]

plt.rcParams.update({
    "figure.figsize": (10, 5.625), "figure.dpi": 100, "savefig.dpi": 200,
    "font.size": 14, "axes.titlesize": 18, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.labelsize": 14, "axes.labelcolor": TEXT2, "axes.edgecolor": "#bbbbbb",
    "axes.spines.top": False, "axes.spines.right": False,
    "xtick.color": TEXT2, "ytick.color": TEXT2, "text.color": TEXT,
    "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 1,
    "legend.frameon": False, "legend.fontsize": 12,
    "lines.linewidth": 2.2, "lines.markersize": 6,
})


# ---------------------------------------------------------------- data
def read_csv(path):
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def num(x):
    try:
        return float(x) if x not in ("", None, "None") else None
    except ValueError:
        return None


def by_key(rows):
    """Group rows by (gpu, gate set), each group sorted by qubit count."""
    out = defaultdict(list)
    for r in rows:
        out[(r["gpu"], r["gate_set"])].append(r)
    for k in out:
        out[k].sort(key=lambda r: int(r["n"]))
    return out


def slug(parts):
    return "".join("_" + re.sub(r"[^a-z0-9]+", "-", p.lower()).strip("-") for p in parts)


def band(ax, rows, lo_key, hi_key, color):
    """Shaded min-max range across circuits, when the summary has one."""
    pts = [(int(r["n"]), num(r.get(lo_key)), num(r.get(hi_key))) for r in rows]
    pts = [p for p in pts if p[1] is not None and p[2] is not None]
    if pts and any(hi > lo * 1.001 for _, lo, hi in pts):
        xs, los, his = zip(*pts)
        ax.fill_between(xs, los, his, color=color, alpha=0.15, linewidth=0)


def short_gpu(gpu):
    return gpu.replace("NVIDIA ", "").replace(" Generation", "")


# ---------------------------------------------------------------- formatting
def fmt_time(ms):
    if ms >= 60_000:
        return f"{ms / 60_000:g} min"
    if ms >= 1000:
        return f"{ms / 1000:g} s"
    if ms >= 1:
        return f"{ms:g} ms"
    return f"{ms * 1000:g} µs"


def time_axis(ax, values):
    """Log y-axis with ticks at 1/10/100 of µs, ms, s, plus minutes."""
    lo, hi = min(values), max(values)
    ticks = [10.0 ** e for e in range(math.floor(math.log10(lo)), math.ceil(math.log10(hi)) + 1)]
    ticks = [t for t in ticks if t < 60_000] + [t for t in (60_000, 600_000) if lo <= t <= hi * 1.5]
    ax.set_yscale("log")
    ax.yaxis.set_major_locator(FixedLocator(ticks))
    ax.yaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: fmt_time(v)))
    ax.set_ylim(lo / 2, hi * 2)


def qubit_axis(ax, ns):
    ax.set_xticks(ns)
    ax.set_xlabel("qubits")
    ax.set_xlim(min(ns) - 1, max(ns) + 3.2)   # room for end labels


def end_labels(ax, items, min_gap_decades=0.12, linear_gap=None):
    """Direct labels at the right end of each line, nudged apart if they collide.
    Log axes use a gap in decades; linear axes pass linear_gap in data units."""
    items = sorted(items, key=lambda it: it[1])          # (x, y, text, color)
    placed = []
    for x, y, text, color in items:
        ly = y if linear_gap else math.log10(y)
        gap = linear_gap or min_gap_decades
        if placed and ly - placed[-1] < gap:
            ly = placed[-1] + gap
        placed.append(ly)
        ty = ly if linear_gap else 10 ** ly
        moved = abs(ty - y) > (0.02 * linear_gap * 20 if linear_gap else 0.05 * y)
        ax.annotate(text, (x, y), xytext=(x + 0.35, ty), textcoords="data",
                    va="center", ha="left", fontsize=12, color=TEXT,
                    arrowprops=dict(arrowstyle="-", color=color, lw=1) if moved else None)


def footer(fig, text):
    fig.text(0.01, -0.035, text, fontsize=10, color=TEXT2, ha="left", va="top")


def save(fig, out_dir, name, svg):
    fig.savefig(out_dir / f"{name}.png", bbox_inches="tight", facecolor="white")
    if svg:
        fig.savefig(out_dir / f"{name}.svg", bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"  {name}.png")


# ---------------------------------------------------------------- charts
def chart_time(rows, gpu, note, out_dir, sfx, svg, log_scale=False):
    fig, ax = plt.subplots()
    ns = [int(r["n"]) for r in rows]
    labels, allv = [], []
    for key, label, color, ls in VARIANTS:
        pts = [(int(r["n"]), num(r.get(key))) for r in rows if num(r.get(key))]
        if not pts:
            continue
        xs, ys = zip(*pts)
        allv += ys
        ax.plot(xs, ys, ls, color=color, marker="o", label=label)
        band(ax, rows, key[:-3] + "_min_ms", key[:-3] + "_max_ms", color)   # cpu_ms -> cpu_min_ms
        labels.append((xs[-1], ys[-1], label, color))
    if not allv:
        plt.close(fig)
        return
    qubit_axis(ax, ns)
    if log_scale:
        time_axis(ax, allv)
        end_labels(ax, labels)
        ax.set_ylabel("time per circuit")
    else:
        # Linear seconds: shows how fast the cost grows; small circuits sit at ~0.
        top = max(allv) / 1000
        ax.set_ylim(0, max(allv) * 1.08)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v / 1000:g} s"))
        step = next(st for st in (1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000) if top / st <= 7)
        ax.yaxis.set_major_locator(FixedLocator([k * step * 1000 for k in range(int(top / step) + 2)]))
        end_labels(ax, labels, linear_gap=0.045 * max(allv))
        ax.set_ylabel("time per circuit (seconds)")
    ax.set_title("Simulation time vs circuit size")
    ax.legend(loc="upper left")
    footer(fig, note)
    save(fig, out_dir, f"01_time_vs_qubits{sfx}", svg)


def chart_speedup(rows, gpu, note, out_dir, sfx, svg):
    series = [("speedup_merge_cpu", "CPU + merge", CPU_COLOR, "-"),
              ("speedup_gpu_vs_cpu", "GPU", GPU_COLOR, "--"),
              ("speedup_gpu_merge_vs_cpu", "GPU + merge", GPU_COLOR, "-")]
    fig, ax = plt.subplots()
    ns = [int(r["n"]) for r in rows]
    labels, allv = [], []
    best = None
    for key, label, color, ls in series:
        pts = [(int(r["n"]), num(r.get(key))) for r in rows if num(r.get(key))]
        if not pts:
            continue
        xs, ys = zip(*pts)
        allv += ys
        ax.plot(xs, ys, ls, color=color, marker="o", label=label)
        band(ax, rows, key + "_min", key + "_max", color)
        allv += [v for r in rows for v in (num(r.get(key + "_min")), num(r.get(key + "_max"))) if v]
        labels.append((xs[-1], ys[-1], label, color))
        if key == "speedup_gpu_merge_vs_cpu":
            best = max(pts, key=lambda p: p[1])
    if not allv:
        plt.close(fig)
        return
    ax.set_yscale("log")
    lo, hi = min(allv + [1]), max(allv + [1])
    ticks = [t for t in (0.01, 0.03, 0.1, 0.3, 1, 3, 10, 30, 100, 300) if lo / 1.5 <= t <= hi * 1.5]
    ax.yaxis.set_major_locator(FixedLocator(ticks))
    ax.yaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}×"))
    ax.set_ylim(lo / 1.8, hi * 2)
    ax.axhline(1, color=TEXT2, lw=1.2, ls=":")
    ax.text(max(ns) + 3.1, 0.92, "same speed as CPU", color=TEXT2, fontsize=11, va="top", ha="right")
    qubit_axis(ax, ns)
    end_labels(ax, labels)
    if best:
        ax.annotate(f"{best[1]:.0f}× at {best[0]} qubits", best, xytext=(0, 16), textcoords="offset points",
                    ha="center", fontsize=12, fontweight="bold", color=TEXT)
    ax.set_ylabel("speedup over plain CPU")
    ax.set_title("Speedup over the sequential CPU simulator")
    ax.legend(loc="upper left")
    footer(fig, note)
    save(fig, out_dir, f"02_speedup{sfx}", svg)


def chart_merging(rows, gpu, note, out_dir, sfx, svg):
    if not rows:
        return
    ns = [int(r["n"]) for r in rows]
    bars = [("gate_reduction", "fewer gates", MERGE_COLOR),
            ("cpu_time_saved", "CPU time saved", CPU_COLOR),
            ("gpu_time_saved", "GPU time saved", GPU_COLOR)]
    bars = [b for b in bars if any(num(r.get(b[0])) is not None for r in rows)]
    fig, ax = plt.subplots()
    width = 0.8 / len(bars)
    for i, (key, label, color) in enumerate(bars):
        xs = [k + (i - (len(bars) - 1) / 2) * width for k in range(len(ns))]
        ys = [100 * (num(r.get(key)) or 0) for r in rows]
        ax.bar(xs, ys, width * 0.88, color=color, label=label)
    ax.set_xticks(range(len(ns)), [str(n) for n in ns])
    ax.set_xlabel("qubits")
    ax.set_ylim(0, 100)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    avg_cut = sum(100 * num(r["gate_reduction"]) for r in rows) / len(rows)
    gates0 = num(rows[0]["gates"])
    ax.set_title("Gate merging: fewer gates, less time", pad=30)
    ax.text(0, 1.03, f"{gates0:.0f} gates per circuit → about {gates0 * (1 - avg_cut / 100):.0f} after merging",
            transform=ax.transAxes, ha="left", va="bottom", fontsize=13, color=TEXT2)
    ax.legend(loc="upper left", ncol=len(bars))
    footer(fig, note)
    save(fig, out_dir, f"03_merging{sfx}", svg)


def chart_breakdown(rows, gpu, note, out_dir, sfx, svg, variant="gpu_fuse"):
    rows = [r for r in rows if r["variant"] == variant]
    if not rows:
        return
    ns = [int(r["n"]) for r in rows]
    fig, ax = plt.subplots()
    bottom = [0.0] * len(rows)
    for key, color in PHASE_COLORS.items():
        share = [100 * num(r[key]) / sum(num(r[k]) for k in PHASE_COLORS) for r in rows]
        ax.bar(range(len(ns)), share, 0.78, bottom=bottom, color=color, label=PHASE_LABELS[key],
               edgecolor="white", linewidth=1.5)
        bottom = [b + s for b, s in zip(bottom, share)]
    for i, r in enumerate(rows):   # total time above each bar
        ax.text(i, 101.5, fmt_time(float(f"{num(r['total_ms']):.2g}")), ha="center", va="bottom",
                fontsize=9.5, color=TEXT2)
    ax.set_xticks(range(len(ns)), [str(n) for n in ns])
    ax.set_xlabel("qubits")
    ax.set_ylim(0, 110)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.set_ylabel("share of GPU time")
    ax.set_title(f"Where the GPU time goes ({'GPU + merge' if variant == 'gpu_fuse' else 'GPU'})")
    ax.legend(loc="upper left", bbox_to_anchor=(1.0, 1.0))
    footer(fig, note + "   ·   numbers above bars: total time per circuit")
    save(fig, out_dir, f"04_gpu_breakdown{sfx}", svg)


def chart_bandwidth(brk, merge, gpu, note, out_dir, sfx, svg, peak):
    gates = {int(r["n"]): (num(r["gates"]), num(r["gates_merged"])) for r in merge}
    series = []
    for variant, label, ls in (("gpu", "GPU", "--"), ("gpu_fuse", "GPU + merge", "-")):
        pts = []
        for r in brk:
            n = int(r["n"])
            if r["variant"] != variant or n not in gates or not num(r["kernels_ms"]):
                continue
            g = gates[n][0] if variant == "gpu" else gates[n][1]
            bytes_moved = 2 * 16 * 2 ** n * g          # each gate reads + writes every amplitude
            pts.append((n, bytes_moved / (num(r["kernels_ms"]) / 1000) / 1e9))
        if pts:
            series.append((label, ls, sorted(pts)))
    if not series:
        return
    fig, ax = plt.subplots()
    ns = sorted({n for _, _, pts in series for n, _ in pts})
    labels, top = [], 0
    for label, ls, pts in series:
        xs, ys = zip(*pts)
        top = max(top, max(ys))
        ax.plot(xs, ys, ls, color=GPU_COLOR, marker="o", label=label)
        labels.append((xs[-1], ys[-1], label, GPU_COLOR))
    if peak:
        ax.axhline(peak, color=TEXT2, lw=1.2, ls=":")
        ax.text(min(ns) - 0.8, peak * 1.02, f"peak memory bandwidth ({peak:g} GB/s)", color=TEXT2,
                fontsize=11, va="bottom")
        top = max(top, peak)
    ax.set_ylim(0, top * 1.15)
    qubit_axis(ax, ns)
    labels.sort(key=lambda it: it[1])
    for i, (x, y, text, color) in enumerate(labels):
        dy = 0
        if len(labels) == 2 and abs(labels[1][1] - labels[0][1]) < 0.06 * top:
            dy = -10 if i == 0 else 10          # nearly equal: one label below, one above
        ax.annotate(text, (x, y), xytext=(8, dy), textcoords="offset points", va="center", fontsize=12)
    if peak:
        above = [(n, v) for _, _, pts in series for n, v in pts if v > peak * 1.02]
        if above:
            n0, v0 = max(above, key=lambda p: p[1])
            ax.annotate("above peak: the state fits\nin the GPU's L2 cache", (n0, v0), xytext=(14, -6),
                        textcoords="offset points", ha="left", va="top", fontsize=11, color=TEXT2)
    ax.set_ylabel("GB/s (gate kernels only)")
    ax.set_title("Achieved memory bandwidth of the GPU kernels")
    ax.legend(loc="upper left")
    footer(fig, note + "   ·   bandwidth = 32 bytes × 2^n per gate / kernel time")
    save(fig, out_dir, f"05_bandwidth{sfx}", svg)


def chart_gpus(times, out_dir, svg, sfx=""):
    gpus = sorted({r["gpu"] for r in times})
    if len(gpus) < 2:
        return
    palette = [GPU_COLOR, MERGE_COLOR, "#f2a600"][: len(gpus)]
    fig, ax = plt.subplots()
    labels, allv = [], []
    for gpu, color in zip(gpus, palette):
        pts = sorted((int(r["n"]), num(r["gpu_fuse_ms"])) for r in times if r["gpu"] == gpu and num(r.get("gpu_fuse_ms")))
        if not pts:
            continue
        xs, ys = zip(*pts)
        allv += ys
        ax.plot(xs, ys, "-", color=color, marker="o", label=short_gpu(gpu))
        labels.append((xs[-1], ys[-1], short_gpu(gpu), color))
    cpu = sorted((int(r["n"]), num(r["cpu_ms"])) for r in times if r["gpu"] == gpus[0] and num(r.get("cpu_ms")))
    if cpu:
        xs, ys = zip(*cpu)
        allv += ys
        ax.plot(xs, ys, "--", color=CPU_COLOR, marker="o", label="CPU (one core)")
        labels.append((xs[-1], ys[-1], "CPU", CPU_COLOR))
    time_axis(ax, allv)
    qubit_axis(ax, sorted({int(r["n"]) for r in times}))
    end_labels(ax, labels)
    ax.set_ylabel("time per circuit")
    ax.set_title("GPU + merge on different GPUs")
    ax.legend(loc="upper left")
    save(fig, out_dir, f"06_gpus{sfx}", svg)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--peak-gbs", type=float, default=None,
                    help="GPU peak memory bandwidth to draw on the bandwidth chart (e.g. 360 for RTX 4000 Ada)")
    ap.add_argument("--svg", action="store_true", help="also write SVG files")
    ap.add_argument("--linear-time", action="store_true",
                    help="linear y axis in seconds on the time chart (default: log scale)")
    a = ap.parse_args()

    times = read_csv(a.run_dir / "summary_times.csv")
    merge = read_csv(a.run_dir / "summary_merging.csv")
    brk = read_csv(a.run_dir / "summary_gpu_breakdown.csv")
    if not times:
        sys.exit(f"no summary_times.csv in {a.run_dir}: run summarize.py on the run's results.csv first")

    out_dir = a.run_dir / "plots"
    out_dir.mkdir(exist_ok=True)
    print(f"writing charts to {out_dir}/")

    t_by, m_by, b_by = by_key(times), by_key(merge), by_key(brk)
    multi_gpu = len({g for g, _ in t_by}) > 1
    multi_set = len({s for _, s in t_by}) > 1
    for (gpu, gate_set), rows in t_by.items():
        k = (gpu, gate_set)
        gates = num(m_by[k][0]["gates"]) if m_by.get(k) else None
        circuits = rows[0].get("circuits")
        note = (f"{short_gpu(gpu)} vs one CPU core  ·  generator circuits ({gate_set}"
                f"{f', {gates:.0f} gates' if gates else ''}"
                f"{f', {circuits} per size' if circuits else ''})  ·  GPU times include copies")
        sfx = slug(([gpu] if multi_gpu else []) + ([gate_set] if multi_set else []))
        chart_time(rows, gpu, note, out_dir, sfx, a.svg, log_scale=not a.linear_time)
        chart_speedup(rows, gpu, note, out_dir, sfx, a.svg)
        chart_merging(m_by.get(k, []), gpu, note, out_dir, sfx, a.svg)
        chart_breakdown(b_by.get(k, []), gpu, note, out_dir, sfx, a.svg)
        chart_bandwidth(b_by.get(k, []), m_by.get(k, []), gpu, note, out_dir, sfx, a.svg, a.peak_gbs)
    for gate_set in sorted({s for _, s in t_by}):
        chart_gpus([r for r in times if r["gate_set"] == gate_set], out_dir, a.svg,
                   slug([gate_set]) if multi_set else "")


if __name__ == "__main__":
    main()
