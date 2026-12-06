#!/usr/bin/env python3
"""QCEC default overlaid with qcanopy: median time per pair against gate count.

    python profiling/htc/plot_overlay.py MEDIAN [MEDIAN ...] [--title T] [--out FILE] [--note N]

MEDIAN is a merged median directory (KIND/median, with qcec/ and qcanopy/); several are
combined, e.g. the gate-scaling run and the stress test's deep pairs for 100-100,000 gates.

One panel per qubit count, shared log axes. Each point is the median time over the pairs a
system decided correctly at that (qubits, gates) point; a hollow marker means it decided only
some of them. A cross on the dashed 1 h line means the system ran there and decided none of
the point's pairs (timeouts, out of memory, no verdict). A system missing at a point wasn't
run there. QCEC time is loading + verify(), qcanopy time the whole `qcanopy check` process,
as in compare.md. Default output: FIRST_MEDIAN/qcanopy/time_vs_gates_overlay.png.
"""
import argparse
import collections
import json
import math
import statistics
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

# Okabe-Ito hues (colorblind-safe), plus a different marker and dash per system.
SYSTEMS = [  # key, label, color, marker, dashes
    ("qcec:default", "QCEC default", "#D55E00", "s", None),
    ("qcec:simulation", "QCEC simulation checker", "#CC79A7", "v", (5, 2)),
    ("cpu-1t", "qcanopy CPU 1 thread", "#56B4E9", "o", (4, 2)),
    ("cpu-omp", "qcanopy CPU OpenMP", "#0072B2", "^", None),
    ("gpu", "qcanopy CPU+GPU", "#009E73", "D", None),
]
LIMIT_S = 3600.0


def load(medians):
    t = collections.defaultdict(lambda: collections.defaultdict(list))   # system -> (q, g) -> [s]
    ran = collections.defaultdict(collections.Counter)                    # system -> (q, g) -> checks
    n = collections.Counter()                                             # (q, g) -> pairs
    for m in medians:
        for line in open(m / "qcec" / "results.jsonl"):
            r = json.loads(line)
            key = "qcec:" + r["strategy"]
            k = (r["qubits"], r["gates"])
            if r["strategy"] == "default":
                n[k] += 1
            ran[key][k] += 1
            # The simulation checker never proves equivalence: its matching "probably" counts.
            ok = ("correct", "probable") if r["strategy"] == "simulation" else ("correct",)
            if r["outcome"] in ok:
                t[key][k].append(r["wall_s"] + (r.get("load_s") or 0))
        for line in open(m / "qcanopy" / "results.jsonl"):
            r = json.loads(line)
            k = (r["qubits"], r["gates"])
            if r["outcome"] in ("skipped", "unsupported"):
                continue
            ran[r["config"]][k] += 1
            if r["outcome"] == "correct":
                t[r["config"]][k].append(r["wall_s"])
    return t, ran, n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("median", type=Path, nargs="+", help="merged median directories (KIND/median)")
    ap.add_argument("--title", default="QCEC default vs qcanopy: median time per pair (1 h limit, CHTC)")
    ap.add_argument("--note", help="a footnote under the panels")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--systems", help="comma-separated subset, e.g. qcec:default,qcec:simulation,cpu-omp,gpu")
    args = ap.parse_args()
    t, ran, n = load(args.median)
    qs = sorted({q for q, _ in n})
    gs = sorted({g for _, g in n})
    systems = [s for s in SYSTEMS if s[0] in ran and (not args.systems or s[0] in args.systems.split(","))]

    cols = 4 if len(qs) > 6 else 3 if len(qs) > 4 else len(qs)
    rows = math.ceil(len(qs) / cols)
    fig, axes = plt.subplots(rows, cols, figsize=(max(3.8 * cols, 12.5), 3.5 * rows + 1.0), sharex=True, sharey=True,
                             squeeze=False)
    for ax in axes.flat[len(qs):]:
        ax.set_visible(False)
    for ax, q in zip(axes.flat, qs):
        ax.axhline(LIMIT_S, color="#999", lw=1, ls=(0, (4, 3)), zorder=1)
        for key, label, color, marker, dashes in systems:
            pts = [(g, statistics.median(t[key][(q, g)]), len(t[key][(q, g)]) < n[(q, g)])
                   for g in gs if t[key].get((q, g))]
            if pts:
                xs, ys, _ = zip(*pts)
                line, = ax.plot(xs, ys, color=color, lw=2, zorder=2)
                if dashes:
                    line.set_dashes(dashes)
                for x, y, partial in pts:
                    ax.plot(x, y, marker=marker, ms=7, mew=1.5, zorder=3, ls="none",
                            mfc="white" if partial else color, mec=color if partial else "white")
            failed = [g for g in gs if ran[key].get((q, g)) and not t[key].get((q, g))]
            if failed:
                ax.plot(failed, [LIMIT_S] * len(failed), marker="x", ms=8, mew=2.2, color=color, ls="none",
                        zorder=4, clip_on=False)
        ax.set(xscale="log", yscale="log")
        ax.set_title(f"{q} qubits", fontsize=10, color="#222")
        ax.grid(True, which="major", color="#eee", lw=0.8)
        ax.tick_params(colors="#555", labelsize=8)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        ax.spines["left"].set_color("#aaa")
        ax.spines["bottom"].set_color("#aaa")
        if q == 32:
            ax.text(0.97, 0.03, "qcanopy: equivalent pairs only;\nthe non-equivalent ones need\n"
                    "a 64 GiB state and run out of memory", transform=ax.transAxes, va="bottom", ha="right",
                    fontsize=7, color="#555")
    lo = min(min(v) for key, s in t.items() if key in {x[0] for x in systems} for v in s.values())
    axes.flat[0].set_ylim(lo / 2, LIMIT_S * 2.5)
    axes.flat[0].text(gs[0], LIMIT_S * 1.25, "1 h limit", fontsize=7, color="#777", va="bottom")
    for c in range(cols):   # x labels under the lowest visible panel of each column
        col = [axes[r, c] for r in range(rows) if r * cols + c < len(qs)]
        if col:
            col[-1].set_xlabel("gates per circuit", color="#333")
            col[-1].xaxis.set_tick_params(labelbottom=True)
    for ax in axes[:, 0]:
        ax.set_ylabel("median seconds per pair", color="#333")

    handles = []
    for _, label, color, marker, dashes in systems:
        h = Line2D([], [], color=color, lw=2, marker=marker, ms=7, mec="white", label=label)
        if dashes:
            h.set_dashes(dashes)
        handles.append(h)
    handles.append(Line2D([], [], color="#888", lw=0, marker="o", ms=7, mfc="white", mec="#888",
                          label="decided only some pairs"))
    handles.append(Line2D([], [], color="#888", lw=0, marker="x", ms=8, mew=2.2,
                          label="decided none (timeout, out of memory, no verdict)"))
    H = fig.get_figheight()
    fig.legend(handles=handles, loc="upper center", ncol=len(handles), frameon=False, fontsize=8.5,
               bbox_to_anchor=(0.5, 1 - 0.5 / H), handletextpad=0.4, columnspacing=1.2)
    fig.suptitle(args.title, fontsize=12, y=1 - 0.1 / H)
    bottom = 0.0
    if args.note:
        fig.text(0.01, 0.005, args.note, fontsize=8, color="#555", va="bottom", ha="left")
        bottom = 0.3 / H
    fig.tight_layout(rect=(0, bottom, 1, 1 - 0.8 / H))
    out = args.out or args.median[0] / "qcanopy" / "time_vs_gates_overlay.png"
    fig.savefig(out, dpi=150)
    print("wrote", out)


if __name__ == "__main__":
    main()
