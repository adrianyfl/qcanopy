#!/usr/bin/env python3
"""Charts that compare QCEC and qcanopy on every pair, including the ones a tool can't decide.

    python profiling/htc/plot_fair.py [--main results/20261205-htc] [--stress results/20261206-stress]
                                      [--out DIR]

Median and speed-up tables can only use pairs both tools decided. These charts keep the rest:

  decided_vs_time.png   for every time budget t, how many pairs each system decided correctly
                        within t ("cactus" plot); a pair a system never decides never counts
  head_to_head.png      one dot per pair, QCEC default time against qcanopy OpenMP time; pairs a
                        tool didn't decide sit in the band past its limit
  coverage_qubits.png   structured circuits by qubit count: decided by both tools, only one,
                        or neither, and why qcanopy didn't (over 32 qubits, out of memory)

qcanopy OpenMP is the comparison configuration: same machines and 16 cores as QCEC, and the only
one in every run. "Decided" means a correct verdict: exact for QCEC default, exact or 2 random
states for qcanopy. Times: QCEC loading + verify(); qcanopy the whole `qcanopy check` process.
"""
import argparse
import collections
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

HERE = Path(__file__).resolve().parent
QCEC_C, ONE_C, OMP_C, GPU_C = "#D55E00", "#56B4E9", "#0072B2", "#009E73"
BOTH_C, ONLY_Q_C, ONLY_C_C, NEITHER_C = "#9A9A9A", QCEC_C, OMP_C, "#E3E3E3"
KINDS = [  # (title, dir key, kind, limit s)
    ("Structured: compiled benchmark circuits", "main", "structured", 300.0),
    ("Random pairs (gate-scaling)", "main", "gate-scaling", 3600.0),
    ("Bug inside the circuit (midbug)", "stress", "midbug", 3600.0),
    ("B compiled by Qiskit (compiled)", "stress", "compiled", 3600.0),
    ("Random pairs, 30k-100k gates (deep)", "stress", "deep", 3600.0),
]
SYSTEMS = [  # (key, label, color, dashes)
    ("qcec:default", "QCEC default", QCEC_C, None),
    ("qcec:simulation", "QCEC simulation checker", "#CC79A7", (5, 2)),
    ("qcec:no_zx", "QCEC without ZX", "#E69F00", (1.5, 1.5)),
    ("cpu-1t", "qcanopy CPU 1 thread", ONE_C, (4, 2)),
    ("cpu-omp", "qcanopy CPU OpenMP", OMP_C, None),
    ("gpu", "qcanopy CPU+GPU", GPU_C, None),
]


def load(median):
    """{system: {pair: (decided, time, outcome)}}, {pair: qubits}."""
    out = collections.defaultdict(dict)
    qubits = {}
    for l in open(median / "qcec" / "results.jsonl"):
        r = json.loads(l)
        k = (r["dataset"], r["case_id"])
        if r["strategy"] == "default":
            qubits[k] = r["qubits"]
        t = (r.get("wall_s") or 0) + (r.get("load_s") or 0)
        ok = ("correct", "probable") if r["strategy"] == "simulation" else ("correct",)
        out["qcec:" + r["strategy"]][k] = (r["outcome"] in ok, t, r["outcome"])
    for l in open(median / "qcanopy" / "results.jsonl"):
        r = json.loads(l)
        k = (r["dataset"], r["case_id"])
        qubits.setdefault(k, r["qubits"])
        out[r["config"]][k] = (r["outcome"] == "correct", r.get("wall_s") or 0, r["outcome"])
    return out, qubits


def style(ax):
    ax.grid(True, which="major", color="#eee", lw=0.8)
    ax.tick_params(colors="#555", labelsize=8)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#aaa")


def cactus_lines(ax, sysd, n, limit, keys):
    ends = []
    for key, label, color, dashes in [x for x in SYSTEMS if x[0] in keys]:
        recs = sysd.get(key)
        if not recs:
            continue
        ts = sorted(max(t, 1e-3) for ok, t, _ in recs.values() if ok)
        xs, ys = [1e-3], [0]
        for i, t in enumerate(ts, 1):
            xs += [t, t]
            ys += [i - 1, i]
        xs.append(limit)
        ys.append(len(ts))
        line, = ax.plot(xs, ys, color=color, lw=2.2, label=label)
        if dashes:
            line.set_dashes(dashes)
        ends.append((len(ts), color))
    placed = []
    for v, color in sorted(ends):
        y = max(v, placed[-1] + 0.05 * n) if placed else v
        placed.append(y)
        ax.annotate(str(v), (limit, y), xytext=(4, 0), textcoords="offset points", va="center", fontsize=9,
                    color=color, fontweight="bold", annotation_clip=False)
    ax.axhline(n, color="#bbb", lw=1, ls=(0, (2, 2)))
    ax.text(1.2e-3, n, f"all {n} pairs", fontsize=8, color="#777", va="bottom")
    ax.axvline(limit, color="#bbb", lw=1, ls=(0, (2, 2)))
    ax.set(xscale="log", xlim=(1e-3, limit * 1.05), ylim=(0, n * 1.1))
    ax.set_xlabel("time budget per pair (s)", color="#333")
    ax.set_ylabel("pairs decided correctly", color="#333")
    style(ax)


def overlay_cactus(data, out):
    """Structured and random pairs: every QCEC configuration run there, qcanopy CPU and GPU."""
    keys = ("qcec:default", "qcec:simulation", "cpu-omp", "gpu")
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.8))
    for ax, (title, sysd, qubits, limit) in zip(axes, data[:2]):
        cactus_lines(ax, sysd, len(qubits), limit, keys)
        ax.set_title(title, fontsize=11, color="#222")
    if "qcec:simulation" not in data[0][1]:
        axes[0].text(0.99, 0.03, "QCEC simulation checker: not run on these pairs", transform=axes[0].transAxes,
                     ha="right", fontsize=8, color="#777")
    else:
        axes[0].text(0.99, 0.03, "QCEC simulation checker: separate CHTC run, same CPU model,\n16 cores, "
                     "300 s limit, 1 repeat", transform=axes[0].transAxes, ha="right", fontsize=8, color="#777")
    handles, labels = [], []
    for ax in axes:
        for h, l in zip(*ax.get_legend_handles_labels()):
            if l not in labels:
                handles.append(h)
                labels.append(l)
    order = [x[1] for x in SYSTEMS]
    pairs = sorted(zip(handles, labels), key=lambda hl: order.index(hl[1]))
    fig.legend([h for h, _ in pairs], [l for _, l in pairs], loc="upper center", ncol=len(pairs), frameon=False,
               fontsize=9.5, bbox_to_anchor=(0.5, 0.93))
    fig.suptitle("Pairs decided correctly within a time budget (CHTC, 16 cores; qcanopy CPU = OpenMP, GPU = L40S)",
                 fontsize=12)
    fig.text(0.01, 0.01, "Structured: 1,134 pairs of compiled benchmark circuits, 300 s limit; qcanopy can't take "
             "circuits over 32 qubits (330 pairs). Random: 160 generator pairs, 1 h limit.\nQCEC simulation checker: "
             "matching \"probably\" verdicts count (it never proves equivalence); \"probably equivalent\" on a "
             "non-equivalent pair counts as not decided.", fontsize=8, color="#555")
    fig.tight_layout(rect=(0, 0.05, 1, 0.88))
    fig.savefig(out, dpi=150)
    plt.close(fig)


def decided_vs_time(data, out):
    keys = ("qcec:default", "cpu-1t", "cpu-omp", "gpu")
    fig, axes = plt.subplots(2, 3, figsize=(14, 8.2))
    for ax, (title, sysd, qubits, limit) in zip(axes.flat, data):
        n = len(qubits)
        ends = []
        for key, label, color, dashes in [x for x in SYSTEMS if x[0] in keys]:
            recs = sysd.get(key)
            if not recs:
                continue
            ts = sorted(max(t, 1e-3) for ok, t, _ in recs.values() if ok)
            xs, ys = [1e-3], [0]
            for i, t in enumerate(ts, 1):
                xs += [t, t]
                ys += [i - 1, i]
            xs.append(limit)
            ys.append(len(ts))
            line, = ax.plot(xs, ys, color=color, lw=2)
            if dashes:
                line.set_dashes(dashes)
            ends.append((len(ts), color))
        placed = []   # end labels, spread apart where lines finish close together
        for v, color in sorted(ends):
            y = max(v, placed[-1] + 0.055 * n) if placed else v
            placed.append(y)
            ax.annotate(str(v), (limit, y), xytext=(4, 0), textcoords="offset points",
                        va="center", fontsize=8, color=color, fontweight="bold", annotation_clip=False)
        ax.axhline(n, color="#bbb", lw=1, ls=(0, (2, 2)))
        ax.text(1.2e-3, n, f"all {n} pairs", fontsize=7.5, color="#777", va="bottom")
        ax.axvline(limit, color="#bbb", lw=1, ls=(0, (2, 2)))
        ax.set(xscale="log", xlim=(1e-3, limit * 1.05), ylim=(0, n * 1.08))
        ax.set_title(title, fontsize=10, color="#222")
        ax.set_xlabel("time budget per pair (s)", color="#333", fontsize=9)
        ax.set_ylabel("pairs decided correctly", color="#333", fontsize=9)
        style(ax)
    ax = axes.flat[-1]
    ax.axis("off")
    handles = []
    for _, label, color, dashes in [x for x in SYSTEMS if x[0] in keys]:
        h = Line2D([], [], color=color, lw=2.2, label=label)
        if dashes:
            h.set_dashes(dashes)
        handles.append(h)
    ax.legend(handles=handles, loc="upper left", frameon=False, fontsize=10)
    ax.text(0.0, 0.42, "How to read: at a given time budget, the higher line has decided more\n"
            "pairs. The number at the right end is the total within the limit (300 s\n"
            "structured, 1 h the rest). A pair a tool can't run never counts for it.\n\n"
            "Stress test (midbug, compiled, deep): 32 GB cap, no GPU results.\n"
            "qcanopy 1 thread not run at 28 qubits in the stress test.",
            transform=ax.transAxes, fontsize=8.5, color="#444", va="top")
    fig.suptitle("Pairs decided correctly within a time budget: QCEC default vs qcanopy (CHTC, 16 cores)",
                 fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(out, dpi=150)
    plt.close(fig)


def head_to_head(data, out):
    fig, axes = plt.subplots(2, 3, figsize=(14, 9.6))
    for ax, (title, sysd, qubits, limit) in zip(axes.flat, data):
        qc, om = sysd["qcec:default"], sysd["cpu-omp"]
        band = limit * 4           # where pairs a tool didn't decide are drawn
        lo = 1e-3
        cats = collections.Counter()
        pts = collections.defaultdict(list)
        for k in qubits:
            a, b = qc.get(k), om.get(k)
            if a is None or b is None:
                continue
            x = max(a[1], lo) if a[0] else band
            y = max(b[1], lo) if b[0] else band
            if a[0] and b[0]:
                c = "qcanopy faster" if b[1] < a[1] else "QCEC faster"
            elif b[0]:
                c = "only qcanopy decided"
            elif a[0]:
                c = "only QCEC decided"
            else:
                c = "neither decided"
            cats[c] += 1
            pts[c].append((x, y))
        colors = {"qcanopy faster": OMP_C, "QCEC faster": QCEC_C, "only qcanopy decided": OMP_C,
                  "only QCEC decided": QCEC_C, "neither decided": "#888"}
        markers = {"qcanopy faster": "o", "QCEC faster": "o", "only qcanopy decided": "D",
                   "only QCEC decided": "D", "neither decided": "x"}
        for c, p in pts.items():
            xs, ys = zip(*p)
            ax.scatter(xs, ys, s=16 if markers[c] != "x" else 22, c=colors[c], marker=markers[c],
                       alpha=0.65, linewidths=0.6 if markers[c] == "x" else 0.3,
                       edgecolors="white" if markers[c] != "x" else None, zorder=3)
        ax.plot([lo, limit], [lo, limit], color="#999", lw=1, ls="--", zorder=1)
        for v in (limit * 1.6,):
            ax.axvline(v, color="#ccc", lw=0.8)
            ax.axhline(v, color="#ccc", lw=0.8)
        ax.set(xscale="log", yscale="log", xlim=(lo / 1.5, band * 2.2), ylim=(lo / 1.5, band * 2.2))
        ticks = [t for t in (1e-3, 1e-2, 1e-1, 1, 10, 100, 1000) if t <= limit]
        ax.set_xticks(ticks + [band])
        ax.set_yticks(ticks + [band])
        lab = [f"{t:g}" for t in ticks] + ["not\ndecided"]
        ax.set_xticklabels(lab, fontsize=7.5)
        ax.set_yticklabels([l.replace("\n", " ") for l in lab], fontsize=7.5)
        ax.set_xlabel("QCEC default (s)", color="#333", fontsize=9)
        ax.set_ylabel("qcanopy CPU OpenMP (s)", color="#333", fontsize=9)
        ax.set_title(title, fontsize=10, color="#222")
        ax.set_title(f"{title}\n\n", fontsize=10, color="#222")
        ax.text(0.5, 1.015, f"both decided: qcanopy faster {cats['qcanopy faster']}, QCEC faster {cats['QCEC faster']}\n"
                f"only qcanopy {cats['only qcanopy decided']}  ·  only QCEC {cats['only QCEC decided']}  ·  "
                f"neither {cats['neither decided']}", transform=ax.transAxes, ha="center", va="bottom",
                fontsize=7.5, color="#444", linespacing=1.4)
        style(ax)
    ax = axes.flat[-1]
    ax.axis("off")
    handles = [Line2D([], [], color=OMP_C, marker="o", lw=0, ms=6, label="qcanopy faster (below diagonal)"),
               Line2D([], [], color=QCEC_C, marker="o", lw=0, ms=6, label="QCEC faster (above diagonal)"),
               Line2D([], [], color=OMP_C, marker="D", lw=0, ms=6, label="only qcanopy decided (right band)"),
               Line2D([], [], color=QCEC_C, marker="D", lw=0, ms=6, label="only QCEC decided (top band)"),
               Line2D([], [], color="#888", marker="x", lw=0, ms=7, mew=1.5, label="neither decided (corner)")]
    ax.legend(handles=handles, loc="upper left", frameon=False, fontsize=9.5)
    ax.text(0.0, 0.42, "One dot per pair. Not decided: timeout, out of\n"
            "memory, no verdict, or over qcanopy's 32-qubit\n"
            "limit. Limits: 300 s structured, 1 h the rest.\n"
            "qcanopy OpenMP runs on the same machines and\n16 cores as QCEC.",
            transform=ax.transAxes, fontsize=8.5, color="#444", va="top")
    fig.suptitle("Every pair, head to head: QCEC default vs qcanopy CPU OpenMP (CHTC)", fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(out, dpi=150)
    plt.close(fig)


def coverage(sysd, qubits, out):
    bins = [(2, 8), (9, 16), (17, 24), (25, 28), (29, 32), (33, 64), (65, 128), (129, 384)]
    qc, om = sysd["qcec:default"], sysd["cpu-omp"]
    rows = []
    for lo, hi in bins:
        ks = [k for k, q in qubits.items() if lo <= q <= hi and k in qc and k in om]
        c = collections.Counter()
        why = collections.Counter()
        for k in ks:
            a, b = qc[k][0], om[k][0]
            c["both" if a and b else "only QCEC" if a else "only qcanopy" if b else "neither"] += 1
            if not b:
                why[om[k][2]] += 1
        rows.append((f"{lo}-{hi}", len(ks), c, why))
    fig, ax = plt.subplots(figsize=(12, 6.2))
    order = [("both", "decided by both", BOTH_C), ("only qcanopy", "only qcanopy", ONLY_C_C),
             ("only QCEC", "only QCEC", ONLY_Q_C), ("neither", "neither", NEITHER_C)]
    x = range(len(rows))
    bottom = [0] * len(rows)
    for key, label, color in order:
        vals = [r[2][key] for r in rows]
        ax.bar(x, vals, bottom=bottom, color=color, width=0.72, edgecolor="white", linewidth=1.5, label=label)
        for i, v in enumerate(vals):
            if v >= 8:
                ax.text(i, bottom[i] + v / 2, str(v), ha="center", va="center", fontsize=8,
                        color="white" if key in ("only qcanopy", "only QCEC", "both") else "#444")
        bottom = [b + v for b, v in zip(bottom, vals)]
    for i, (name, n, c, why) in enumerate(rows):
        reasons = []
        if why.get("unsupported"):
            reasons.append("all over\n32 qubits" if why["unsupported"] == n else f"{why['unsupported']} over 32 q")
        if why.get("out_of_memory"):
            reasons.append(f"{why['out_of_memory']} out of\nmemory")
        if why.get("timeout"):
            reasons.append(f"{why['timeout']} timeout")
        label = f"n={n}" + ("\nqcanopy fails:\n" + "\n".join(reasons) if reasons else "")
        ax.text(i, n + max(bottom) * 0.015, label, ha="center", va="bottom", fontsize=7.2, color="#555")
    ax.set_xticks(list(x))
    ax.set_xticklabels([r[0] for r in rows], fontsize=9)
    ax.set_xlabel("qubits", color="#333")
    ax.set_ylabel("pairs (3 per circuit: 1 equivalent, 2 not)", color="#333")
    ax.set_ylim(0, max(bottom) * 1.45)
    ax.axvline(4.5, color="#999", lw=1, ls=(0, (4, 3)))
    ax.text(4.55, max(bottom) * 1.4, "qcanopy's limit: 32 qubits (state vectors)", fontsize=8, color="#555", va="top")
    style(ax)
    ax.grid(False, axis="x")
    ax.legend(loc="upper left", frameon=False, fontsize=9, ncol=4)
    ax.set_title("Structured circuits by qubit count: who decides them (QCEC default vs qcanopy CPU OpenMP, "
                 "300 s, CHTC)", fontsize=11, color="#222")
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--main", type=Path, default=HERE / "results" / "20261205-htc")
    ap.add_argument("--stress", type=Path, default=HERE / "results" / "20261206-stress")
    ap.add_argument("--out", type=Path, default=HERE / "results" / "figures")
    ap.add_argument("--structured-sim", type=Path,
                    default=HERE / "results" / "20261206-structured-sim" / "structured" / "median" / "qcec"
                    / "results.jsonl", help="QCEC simulation checker on the structured pairs (if present)")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    dirs = {"main": args.main, "stress": args.stress}
    data = []
    for title, d, kind, limit in KINDS:
        sysd, qubits = load(dirs[d] / kind / "median")
        if kind == "structured" and args.structured_sim.exists():
            for l in open(args.structured_sim):
                r = json.loads(l)
                if r["strategy"] == "simulation":
                    t = (r.get("wall_s") or 0) + (r.get("load_s") or 0)
                    # QCEC has no cooperative limit (killed at 460 s): past the 300 s limit is a timeout
                    ok = r["outcome"] in ("correct", "probable") and t <= limit
                    sysd["qcec:simulation"][(r["dataset"], r["case_id"])] = (
                        ok, t, r["outcome"] if t <= limit else "timeout")
        data.append((title, sysd, qubits, limit))
    decided_vs_time(data, args.out / "decided_vs_time.png")
    head_to_head(data, args.out / "head_to_head.png")
    coverage(data[0][1], data[0][2], args.out / "coverage_qubits.png")
    overlay_cactus(data, args.out / "overlay_structured_random.png")
    for f in ("decided_vs_time.png", "head_to_head.png", "coverage_qubits.png", "overlay_structured_random.png"):
        print("wrote", args.out / f)


if __name__ == "__main__":
    main()
