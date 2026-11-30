#!/usr/bin/env python3
"""Summarize bench_compare results: markdown tables on stdout, plus CSVs for charts.

usage: python3 profiling/compare/summarize.py RESULTS.csv [RESULTS2.csv ...]

Times are the median over a dataset's circuits of each circuit's median time.
Writes summary_times.csv, summary_merging.csv and summary_gpu_breakdown.csv next to
the first input file. Standard library only.
"""
import csv
import statistics
import sys
from collections import defaultdict
from pathlib import Path

VARIANTS = ["cpu", "cpu_fuse", "gpu", "gpu_fuse", "hybrid"]
LABELS = {"cpu": "CPU", "cpu_fuse": "CPU+merge", "gpu": "GPU", "gpu_fuse": "GPU+merge", "hybrid": "hybrid"}


def fnum(x):
    return float(x) if x not in ("", None) else None


def fmt_ms(x):
    if x is None:
        return "-"
    if x >= 1000:
        return f"{x / 1000:.2f} s"
    if x >= 1:
        return f"{x:.1f} ms"
    return f"{x * 1000:.0f} µs"


def fmt_x(x):
    return "-" if x is None else f"{x:.1f}×"


def ratio(a, b):
    return a / b if a is not None and b else None


def table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def main(paths):
    rows = []
    for p in paths:
        with open(p, newline="") as f:
            rows += list(csv.DictReader(f))
    if not rows:
        sys.exit("no rows")

    problems = [r for r in rows if r["status"] not in ("ok", "skipped", "no_gpu")]
    gpus = sorted({r["gpu"] for r in rows})
    sets = sorted({r["label"] for r in rows})

    # (gpu, label, n) -> variant -> list of per-circuit medians, plus gate counts and GPU phases
    t = defaultdict(lambda: defaultdict(list))
    gates = defaultdict(lambda: ([], []))
    phases = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for r in rows:
        key = (r["gpu"], r["label"], int(r["n"]))
        gates[key][0].append(int(r["gates"]))
        gates[key][1].append(int(r["gates_fused"]))
        if r["status"] != "ok":
            continue
        t[key][r["variant"]].append(float(r["median_ms"]))
        if r["kernels_ms"]:
            for ph in ("alloc_ms", "h2d_ms", "kernels_ms", "d2h_ms"):
                phases[key][r["variant"]][ph].append(float(r[ph]))
            phases[key][r["variant"]]["total"].append(float(r["median_ms"]))

    def med(key, v):
        xs = t[key].get(v)
        return statistics.median(xs) if xs else None

    out_dir = Path(paths[0]).parent
    times_csv, merge_csv, brk_csv = [], [], []
    present = [v for v in VARIANTS if any(v in t[k] for k in t)]

    print(f"GPU: {', '.join(gpus)}   gate set: {', '.join(sets)}   (CPU = one core)\n")
    for gpu in gpus:
        for label in sets:
            keys = sorted(k for k in t if k[0] == gpu and k[1] == label)
            if not keys:
                continue

            # 1. Times and speedups
            print(f"## Time per circuit ({label}, {gpu})\n")
            hdr = ["qubits"] + [LABELS[v] for v in present] + \
                  ["GPU vs CPU", "merge on CPU", "merge on GPU", "GPU+merge vs CPU"]
            body = []
            for k in keys:
                m = {v: med(k, v) for v in present}
                s_gpu = ratio(m.get("cpu"), m.get("gpu"))
                s_mc = ratio(m.get("cpu"), m.get("cpu_fuse"))
                s_mg = ratio(m.get("gpu"), m.get("gpu_fuse"))
                s_all = ratio(m.get("cpu"), m.get("gpu_fuse"))
                body.append([k[2]] + [fmt_ms(m[v]) for v in present] +
                            [fmt_x(s_gpu), fmt_x(s_mc), fmt_x(s_mg), fmt_x(s_all)])
                times_csv.append({"gpu": gpu, "gate_set": label, "n": k[2],
                                  **{f"{v}_ms": m[v] for v in present},
                                  "speedup_gpu_vs_cpu": s_gpu, "speedup_merge_cpu": s_mc,
                                  "speedup_merge_gpu": s_mg, "speedup_gpu_merge_vs_cpu": s_all})
            print(table(hdr, body) + "\n")

            # 2. What merging does
            print(f"## Gate merging ({label})\n")
            body = []
            for k in keys:
                g0 = statistics.median(gates[k][0])
                g1 = statistics.median(gates[k][1])
                cut = 1 - g1 / g0 if g0 else None
                cpu_saved = 1 - ratio(med(k, "cpu_fuse"), med(k, "cpu")) if med(k, "cpu") and med(k, "cpu_fuse") else None
                gpu_saved = 1 - ratio(med(k, "gpu_fuse"), med(k, "gpu")) if med(k, "gpu") and med(k, "gpu_fuse") else None
                pct = lambda x: "-" if x is None else f"{100 * x:.0f}%"
                body.append([k[2], int(g0), int(g1), pct(cut), pct(cpu_saved), pct(gpu_saved)])
                merge_csv.append({"gpu": gpu, "gate_set": label, "n": k[2], "gates": g0, "gates_merged": g1,
                                  "gate_reduction": cut, "cpu_time_saved": cpu_saved, "gpu_time_saved": gpu_saved})
            print(table(["qubits", "gates", "after merging", "fewer gates",
                         "CPU time saved", "GPU time saved"], body) + "\n")

            # 3. Where GPU time goes
            for v in ("gpu", "gpu_fuse"):
                ks = [k for k in keys if phases[k].get(v)]
                if not ks:
                    continue
                print(f"## Where the time goes: {LABELS[v]} ({label}, {gpu})\n")
                body = []
                for k in ks:
                    p = {ph: statistics.median(xs) for ph, xs in phases[k][v].items()}
                    other = max(0.0, p["total"] - p["alloc_ms"] - p["h2d_ms"] - p["kernels_ms"] - p["d2h_ms"])
                    copies = p["h2d_ms"] + p["d2h_ms"]
                    body.append([k[2], fmt_ms(p["total"]), fmt_ms(p["alloc_ms"]), fmt_ms(p["h2d_ms"]),
                                 fmt_ms(p["kernels_ms"]), fmt_ms(p["d2h_ms"]), fmt_ms(other),
                                 f"{100 * copies / p['total']:.0f}%"])
                    brk_csv.append({"gpu": gpu, "gate_set": label, "variant": v, "n": k[2],
                                    "total_ms": p["total"], "malloc_ms": p["alloc_ms"], "copy_in_ms": p["h2d_ms"],
                                    "kernels_ms": p["kernels_ms"], "copy_out_ms": p["d2h_ms"], "other_ms": other})
                print(table(["qubits", "total", "cudaMalloc", "copy in", "kernels", "copy out",
                             "other (host)", "copies share"], body) + "\n")

    if problems:
        print("## Problems\n")
        for r in problems:
            print(f"- n={r['n']} {r['circuit']} {r['variant']}: {r['status']}")
        print()

    for name, data in (("summary_times.csv", times_csv), ("summary_merging.csv", merge_csv),
                       ("summary_gpu_breakdown.csv", brk_csv)):
        if data:
            fields = list(dict.fromkeys(f for row in data for f in row))
            with open(out_dir / name, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                w.writerows(data)
    print(f"(chart data written to {out_dir}/summary_*.csv)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
