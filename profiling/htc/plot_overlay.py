#!/usr/bin/env python3
"""Gate-scaling: QCEC default overlaid with qcanopy, time against gate count.

    python profiling/htc/plot_overlay.py results/20261205-htc/gate-scaling/median

One panel per qubit count, shared log axes. Each point is the median time over the pairs
a system decided correctly at that (qubits, gates) point. A hollow marker means it decided
only some of the point's 4 pairs, and a line stops where it decided none. QCEC time is
loading + verify(), and qcanopy time is the whole `qcanopy check` process, as in compare.md.
Writes time_vs_gates_overlay.png into MEDIAN/qcanopy.
"""
import argparse
import collections
import json
import statistics
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

# Okabe-Ito hues (colorblind-safe), plus a different marker and dash per system.
SYSTEMS = [  # key, label, color, marker, dashes
    ("qcec:default", "QCEC default", "#D55E00", "s", (None, None)),
    ("cpu-1t", "qcanopy CPU 1 thread", "#56B4E9", "o", (4, 2)),
    ("cpu-omp", "qcanopy CPU OpenMP", "#0072B2", "^", (None, None)),
    ("gpu", "qcanopy CPU+GPU", "#009E73", "D", (None, None)),
]


def load(median):
    t = collections.defaultdict(lambda: collections.defaultdict(list))   # system -> (q, g) -> [s]
    n = collections.Counter()                                             # (q, g) -> pairs
    for line in open(median / "qcec" / "results.jsonl"):
        r = json.loads(line)
        if r["strategy"] != "default":
            continue
        n[(r["qubits"], r["gates"])] += 1
        if r["outcome"] == "correct":
            t["qcec:default"][(r["qubits"], r["gates"])].append(r["wall_s"] + (r.get("load_s") or 0))
    for line in open(median / "qcanopy" / "results.jsonl"):
        r = json.loads(line)
        if r["outcome"] == "correct":
            t[r["config"]][(r["qubits"], r["gates"])].append(r["wall_s"])
    return t, n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("median", type=Path, help="merged gate-scaling median directory")
    args = ap.parse_args()
    t, n = load(args.median)
    qs = sorted({q for q, _ in n})
    gs = sorted({g for _, g in n})

    fig, axes = plt.subplots(2, 4, figsize=(15, 7.4), sharex=True, sharey=True)
    for ax, q in zip(axes.flat, qs):
        for key, label, color, marker, dashes in SYSTEMS:
            pts = [(g, statistics.median(t[key][(q, g)]), len(t[key][(q, g)]) < n[(q, g)])
                   for g in gs if t[key].get((q, g))]
            if not pts:
                continue
            xs, ys, partial = zip(*pts)
            line, = ax.plot(xs, ys, color=color, lw=2, zorder=2)
            if dashes[0]:
                line.set_dashes(dashes)
            for x, y, p in pts:
                ax.plot(x, y, marker=marker, ms=7, mew=1.5, zorder=3, ls="none",
                        mfc="white" if p else color, mec=color if p else "white")
        ax.set(xscale="log", yscale="log")
        ax.set_title(f"{q} qubits", fontsize=10, color="#222")
        ax.grid(True, which="major", color="#eee", lw=0.8)
        ax.tick_params(colors="#555", labelsize=8)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        ax.spines["left"].set_color("#aaa")
        ax.spines["bottom"].set_color("#aaa")
    axes[1, 3].text(0.97, 0.03, "qcanopy: equivalent pairs only;\nthe non-equivalent ones need\na 64 GiB state and run out of memory",
                    transform=axes[1, 3].transAxes, va="bottom", ha="right", fontsize=7.5, color="#555")
    for ax in axes[-1]:
        ax.set_xlabel("gates per circuit", color="#333")
    for ax in axes[:, 0]:
        ax.set_ylabel("median seconds per pair", color="#333")

    handles = []
    for _, label, color, marker, dashes in SYSTEMS:
        h = Line2D([], [], color=color, lw=2, marker=marker, ms=7, mec="white", label=label)
        if dashes[0]:
            h.set_dashes(dashes)
        handles.append(h)
    handles.append(Line2D([], [], color="#888", lw=0, marker="o", ms=7, mfc="white", mec="#888",
                          label="decided only some of the 4 pairs"))
    fig.legend(handles=handles, loc="upper center", ncol=5, frameon=False, fontsize=9,
               bbox_to_anchor=(0.5, 0.955))
    fig.suptitle("Random circuits: QCEC default vs qcanopy, median time per pair (1 h limit, CHTC)",
                 fontsize=12, y=0.995)
    fig.tight_layout(rect=(0, 0, 1, 0.935))
    out = args.median / "qcanopy" / "time_vs_gates_overlay.png"
    fig.savefig(out, dpi=150)
    print("wrote", out)


if __name__ == "__main__":
    main()
