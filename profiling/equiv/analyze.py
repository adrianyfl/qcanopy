#!/usr/bin/env python3
"""Summarize a qcanopy_bench results directory as Markdown (standard library only).

    python3 profiling/equiv/analyze.py RESULTS_DIR > RESULTS_DIR/report.md

Each section answers one question from profiling/equiv/README.md. If matplotlib is
installed, plots are also written to RESULTS_DIR/plots/.
"""
import csv
import gzip
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

TOLS = [1e-6, 1e-8, 1e-9, 1e-10, 1e-12]
TARGET_MISS = 1e-12   # acceptable chance of calling a non-equivalent pair equivalent


def load(d, name):
    p, gz = d / name, d / (name + ".gz")
    if p.exists():
        with p.open(newline="") as f:
            return list(csv.DictReader(f))
    if gz.exists():   # run.sh compresses large CSVs
        with gzip.open(gz, "rt", newline="") as f:
            return list(csv.DictReader(f))
    return []


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return float("nan")


def fmt(x, digits=2):
    if isinstance(x, str):
        return x
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    if x == 0:
        return "0"
    if isinstance(x, float) and (abs(x) < 1e-3 or abs(x) >= 1e5):
        return f"{x:.{digits}e}"
    if isinstance(x, float):
        return f"{x:.{digits + 1}g}"
    return str(x)


def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(fmt(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def quantile(xs, q):
    xs = sorted(xs)
    if not xs:
        return float("nan")
    i = min(len(xs) - 1, max(0, int(math.floor(q * (len(xs) - 1)))))
    return xs[i]


def miss_probability(devs, tol):
    """Per-state chance that deviation <= tol, extrapolated from the lower tail.

    Counting cannot certify tiny probabilities, so fit P(dev <= x) = 0.01 * (x / q1)^a through
    the 1% and 10% quantiles (q1, q10) and evaluate it at tol. For Haar states and a difference
    of rank r, a = 2r >= 2; product states have heavier tails, which the fit picks up. The
    observed miss fraction is used instead when it is larger."""
    if not devs:
        return float("nan")
    observed = sum(x <= tol for x in devs) / len(devs)
    q1, q10 = quantile(devs, 0.01), quantile(devs, 0.10)
    if q1 <= tol:
        return max(observed, 0.01)
    if q10 <= q1:   # no spread in the tail (discrete, e.g. basis states): no fit possible
        return max(observed, 0.5 / len(devs))
    a = min(10.0, max(0.1, math.log(10.0) / math.log(q10 / q1)))
    return max(observed, 0.01 * (tol / q1) ** a)


def states_needed(p):
    """Smallest k with p^k <= TARGET_MISS."""
    if math.isnan(p):
        return float("nan")
    if p >= 1.0:
        return math.inf
    if p <= 0.0:
        return 1
    return max(1, math.ceil(math.log(TARGET_MISS) / math.log(p)))


def section_env(d, out):
    meta = {r["key"]: r["value"] for r in load(d, "bench_meta.csv")}
    out.append("## Run\n")
    if meta:
        out.append(table(["key", "value"], sorted(meta.items())))
    env = d / "env.txt"
    if env.exists():
        out.append("\n<details><summary>env.txt</summary>\n\n```\n" + env.read_text().strip() + "\n```\n</details>")
    errs = load(d, "errors.csv")
    out.append(f"\n**Errors recorded:** {len(errs)}" + (" (see errors.csv)" if errs else ""))
    sel = load(d, "selftest.csv")
    if sel:
        bad = [r for r in sel if r["passed"] != "1"]
        out.append(f"\n**Selftest:** {len(sel) - len(bad)}/{len(sel)} checks passed.")


def section_e1(d, out):
    rows = load(d, "e1_agreement.csv")
    out.append("\n## E1 · Do the GPU and CPU simulators agree?\n")
    if not rows:
        out.append("No data (no GPU on this machine).")
        return
    worst = max(fnum(r["max_abs_diff"]) for r in rows)
    out.append(table(["n", "gates", "max |Δamp|", "‖Δ‖₂", "cpu s", "gpu s"],
                     [[int(r["n"]), int(r["gates"]), fnum(r["max_abs_diff"]), fnum(r["l2_diff"]),
                       fnum(r["cpu_seconds"]), fnum(r["gpu_seconds"])] for r in rows]))
    out.append(f"\nLargest amplitude difference: **{fmt(worst)}**. "
               + ("Far below any tolerance in use: the GPU path is numerically equivalent."
                  if worst < 1e-11 else "Compare with the tolerance; investigate if within 100× of tol."))


def section_e2(d, out, rec):
    rows = load(d, "e2_noise.csv")
    out.append("\n## E2 · Noise floor: deviation on equivalent pairs\n")
    if not rows:
        out.append("No data.")
        return
    out.append("Equivalent pairs should give deviation ≈ 0; the largest value is rounding noise. "
               "`tol` must sit well above it (≥100× here).\n")
    g = defaultdict(list)
    for r in rows:
        bucket = "qasm" if r["family"].startswith("qasm:") else int(r["gates_a"]) // 100 * 100
        g[(r["device"], r["method"], bucket)].append((fnum(r["deviation"]), int(r["n"])))
    body = []
    for (devc, method, bucket), v in sorted(g.items(), key=lambda kv: (kv[0][0], kv[0][1], str(kv[0][2]))):
        devs = [x for x, _ in v]
        body.append([devc, method, bucket, len(v), max(n for _, n in v), statistics.median(devs), max(devs)])
    out.append(table(["device", "method", "gates", "runs", "max n", "median dev", "max dev"], body))
    floor = max(fnum(r["deviation"]) for r in rows)
    rec["noise_floor"] = floor
    out.append(f"\nOverall noise floor: **{fmt(floor)}** → smallest safe tol ≈ **{fmt(100 * floor)}** "
               f"(current default 1e-9 is {'safe' if 100 * floor <= 1e-9 else 'TOO SMALL'}).")


def section_e3(d, out, rec):
    rows = load(d, "e3_hardneg.csv")
    out.append("\n## E3 · Hard negatives: single-state deviation by method\n")
    if not rows:
        out.append("No data.")
        return
    out.append("A non-equivalent pair is missed by one state when its deviation ≤ tol. `margin` is "
               "log10(1st-percentile deviation / 1e-9): orders of magnitude between typical bad luck and the "
               "tolerance. `p_miss` extrapolates the lower tail to tol=1e-9 (see analyze.py) and `k` is the "
               f"number of independent states for a miss chance ≤ {TARGET_MISS:g}. Choi is deterministic.\n")

    # Localization sweep: multi-controlled Z on m qubits (a 2^-m slice of the state space).
    out.append("### Localized differences (multi-controlled Z on m qubits)\n")
    g = defaultdict(list)
    for r in rows:
        if r["defect"] == "mcp":
            g[(int(fnum(r["param"])), r["method"])].append(fnum(r["deviation"]))
    methods = ["choi", "haar", "product", "basis"]
    body = []
    for m in sorted({k[0] for k in g}):
        row = [m, 2.0 / math.sqrt(2 ** m)]
        for method in methods:
            v = g.get((m, method), [])
            row.append(statistics.median(v) if v else float("nan"))
        for method in ["haar", "product", "basis"]:
            v = g.get((m, method), [])
            row.append(f"{sum(x <= 1e-9 for x in v)}/{len(v)}" if v else "–")
        body.append(row)
    out.append(table(["m", "2/√2^m"] + [f"median {x}" for x in methods] + [f"miss@1e-9 {x}" for x in ["haar", "product", "basis"]], body))

    # Per defect summary with states needed.
    out.append("\n### Summary per defect (all n pooled)\n")
    g = defaultdict(list)
    for r in rows:
        g[(r["defect"], fnum(r["param"]), r["method"])].append(fnum(r["deviation"]))
    body = []
    worst_k = defaultdict(int)
    for (defect, param, method), v in sorted(g.items()):
        misses = sum(x <= 1e-9 for x in v)
        if method == "choi":
            p, k = (0.0, 1) if misses == 0 else (1.0, math.inf)
        else:
            p = miss_probability(v, 1e-9)
            k = states_needed(p)
        if method != "choi" and not (defect == "angle" and param < 1e-8):   # angles near tol are a tol question
            worst_k[method] = max(worst_k[method], k)
        q1 = quantile(v, 0.01)
        margin = math.log10(q1 / 1e-9) if q1 > 0 else -math.inf
        body.append([defect, param if defect not in ("wrong", "xend") else "–", method, len(v),
                     min(v), q1, statistics.median(v), f"{margin:.1f}", misses, p, k])
    out.append(table(["defect", "param", "method", "samples", "min dev", "1% dev", "median dev", "margin",
                      "miss@1e-9", "p_miss", "k"], body))
    rec["worst_k"] = dict(worst_k)
    out.append("\nStates needed at tol=1e-9 across mcp/wrong/xend/angle ≥ 1e-8 (worst case): "
               + ", ".join(f"**{m}: {fmt(float(k)) if k != math.inf else '∞'}**" for m, k in sorted(worst_k.items())))

    # Angle resolution: the smallest epsilon still seen, per tol.
    out.append("\n### Smallest detectable angle (RZ(ε) inserted)\n")
    g = defaultdict(list)
    for r in rows:
        if r["defect"] == "angle":
            g[(r["method"], fnum(r["param"]))].append(fnum(r["deviation"]))
    body = []
    for method in methods:
        eps = sorted({e for (mm, e) in g if mm == method}, reverse=True)
        if not eps:
            continue
        row = [method]
        for tol in TOLS:
            seen = [e for e in eps if quantile(g[(method, e)], 0.01) > tol]
            row.append(min(seen) if seen else float("nan"))
        body.append(row)
    out.append(table(["method"] + [f"tol={t:g}" for t in TOLS], body))
    out.append("\n(Smallest ε whose 1st-percentile deviation still exceeds tol: angle differences below this count as equal.)")


def section_e3b(d, out):
    rows = load(d, "e3b_kcheck.csv")
    out.append("\n## E3b · Real k-state checks on the hardest cases\n")
    if not rows:
        out.append("No data.")
        return
    out.append("Fraction of trials that wrongly reported **equivalent** (tol = 1e-9). "
               "Basis states need k ≥ 2 to see a phase-only difference such as a single Z (mcp m=1).\n")
    g = defaultdict(list)
    for r in rows:
        g[(r["defect"], fnum(r["param"]), int(r["n"]), r["method"], int(r["k"]))].append(int(r["equivalent"]))
    keys = sorted({k[:4] for k in g})
    ks = sorted({k[4] for k in g})
    body = []
    for key in keys:
        row = [key[0], key[1] if key[0] in ("mcp", "angle") else "–", key[2], key[3]]
        for k in ks:
            v = g.get(key + (k,), [])
            row.append(f"{sum(v)}/{len(v)}" if v else "–")
        body.append(row)
    out.append(table(["defect", "param", "n", "method"] + [f"k={k}" for k in ks], body))


def section_e4(d, out, rec):
    rows = load(d, "e4_cost.csv")
    out.append("\n## E4 · Cost: seconds per check\n")
    if not rows:
        out.append("No data.")
        return
    out.append("Median `seconds_total` (stimulus generation + simulation) on equivalent pairs — the expensive "
               "case. `haar16 (neg)` is a non-equivalent pair, showing the early stop.\n")
    g = defaultdict(list)
    for r in rows:
        label = f"{r['method']}{r['k'] if r['method'] != 'choi' else ''}" + (" (neg)" if r["pair"] == "nonequivalent" else "")
        g[(r["device"], int(r["gates_a"]) // 100 * 100, label, int(r["n"]))].append(fnum(r["seconds_total"]))
    rec["crossover"] = {}
    for devc in sorted({k[0] for k in g}):
        for gates in sorted({k[1] for k in g if k[0] == devc}):
            labels = sorted({k[2] for k in g if k[0] == devc and k[1] == gates})
            ns = sorted({k[3] for k in g if k[0] == devc and k[1] == gates})
            body = []
            for n in ns:
                body.append([n] + [statistics.median(g[(devc, gates, l, n)]) if (devc, gates, l, n) in g else float("nan") for l in labels])
            out.append(f"\n### {devc}, {gates} gates\n")
            out.append(table(["n"] + labels, body))
            # Crossover: largest n where Choi is no slower than 4 Haar states (equivalent pairs).
            best = None
            for n in ns:
                c, h = g.get((devc, gates, "choi", n)), g.get((devc, gates, "haar4", n))
                if c and h and statistics.median(c) <= statistics.median(h):
                    best = n
            rec["crossover"][(devc, gates)] = best
            out.append(f"\nLargest n with Choi ≤ haar4 time: **{best if best is not None else 'none'}**.")


def section_e5(d, out):
    rows = load(d, "e5_rewriter.csv")
    out.append("\n## E5 · Rewriter: how often it proves, what it costs, what it saves\n")
    if not rows:
        out.append("No data.")
        return
    g = defaultdict(list)
    for r in rows:
        g[(r["device"], int(r["n"]), int(r["gates"]), r["overlap"])].append(r)
    body = []
    for key in sorted(g):
        v = g[key]
        eq = [r for r in v if r["expected"] == "1"]
        proved = sum(r["rewriter_status"] == "proved" for r in v)
        failed = sum(r["rewriter_status"] == "failed" for r in v)
        wrong_pipe = sum(r["pipeline_equivalent"] != r["expected"] for r in v)
        body.append([key[0], key[1], key[2], "on" if key[3] == "1" else "off", len(v),
                     f"{sum(r['rewriter_status'] == 'proved' for r in eq)}/{len(eq)}", failed,
                     statistics.median(fnum(r["seconds_rewriter"]) for r in v),
                     statistics.median(fnum(r["seconds_rewriter"]) + fnum(r["seconds_after_rewrite"]) for r in v),
                     statistics.median(fnum(r["seconds_full_haar4"]) for r in v), wrong_pipe])
    out.append(table(["device", "n", "gates", "overlap", "pairs", "equiv. proved", "failed", "rewriter s (median)",
                      "rewrite+sim s", "haar4 only s", "wrong verdicts"], body))
    out.append("\nThe rewriter pays off where `rewrite+sim` < `haar4 only`.")


def section_e6(d, out, rec):
    rows = load(d, "e6_policy.csv")
    out.append("\n## E6 · Candidate default policies, end to end\n")
    if not rows:
        out.append("No data.")
        return
    out.append("Equivalent pairs plus hard negatives (mcp, wrong gate, RZ(1e-7), X at end). "
               "`choi<=T|X`: Choi alone for n ≤ T, otherwise X. `rw` = rewriter first.\n")
    rec["policies"] = {}
    for devc in sorted({r["device"] for r in rows}):
        sub = [r for r in rows if r["device"] == devc]
        ns = sorted({int(r["n"]) for r in sub})
        pols = sorted({r["policy"] for r in sub})
        body = []
        for p in pols:
            v = [r for r in sub if r["policy"] == p]
            wrong = [f"n{r['n']}:{r['defect']}" for r in v if r["correct"] != "1"]
            total = sum(fnum(r["seconds"]) for r in v)
            per_n = [sum(fnum(r["seconds"]) for r in v if int(r["n"]) == n) for n in ns]
            body.append([p, f"{len(v) - len(wrong)}/{len(v)}", total] + per_n + [", ".join(wrong) or "–"])
            rec["policies"][(devc, p)] = (len(wrong), total)
        body.sort(key=lambda r: (r[1] != f"{r[1].split('/')[1]}/{r[1].split('/')[1]}", r[2]))
        out.append(f"\n### {devc}\n")
        out.append(table(["policy", "correct", "total s"] + [f"n={n} s" for n in ns] + ["wrong"], body))


def section_recommendation(out, rec):
    out.append("\n## Draft recommendation (check against the tables above)\n")
    lines = []
    if "noise_floor" in rec:
        lines.append(f"- **tol:** noise floor {fmt(rec['noise_floor'])}; keep tol ≥ {fmt(100 * rec['noise_floor'])}.")
    if rec.get("worst_k"):
        lines.append("- **States needed at tol=1e-9:** " + ", ".join(
            f"{m} {('∞' if k == math.inf else k)}" for m, k in sorted(rec["worst_k"].items())) + ".")
    for (devc, gates), n in sorted(rec.get("crossover", {}).items()):
        lines.append(f"- **Choi vs haar4 ({devc}, {gates} gates):** Choi no slower up to n = {n}.")
    if rec.get("policies"):
        for devc in sorted({k[0] for k in rec["policies"]}):
            ok = [(t, p) for (dv, p), (w, t) in rec["policies"].items() if dv == devc and w == 0]
            if ok:
                t, p = min(ok)
                lines.append(f"- **Fastest always-correct policy ({devc}):** `{p}` ({fmt(t)} s total).")
    out.extend(lines or ["Not enough data."])


def plots(d):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return "matplotlib not installed: no plots."
    pd = d / "plots"
    pd.mkdir(exist_ok=True)
    rows = load(d, "e4_cost.csv")
    if rows:
        for devc in sorted({r["device"] for r in rows}):
            for gates in sorted({int(r["gates_a"]) // 100 * 100 for r in rows}):
                g = defaultdict(list)
                for r in rows:
                    if r["device"] == devc and int(r["gates_a"]) // 100 * 100 == gates:
                        label = f"{r['method']}{r['k'] if r['method'] != 'choi' else ''}" + (" (neg)" if r["pair"] == "nonequivalent" else "")
                        g[label].append((int(r["n"]), fnum(r["seconds_total"])))
                plt.figure()
                for label, v in sorted(g.items()):
                    ns = sorted({n for n, _ in v})
                    plt.semilogy(ns, [statistics.median(t for m, t in v if m == n) for n in ns], marker="o", label=label)
                plt.xlabel("qubits n"); plt.ylabel("seconds per check"); plt.title(f"e4 cost: {devc}, {gates} gates")
                plt.legend(); plt.grid(True, which="both", alpha=0.3)
                plt.savefig(pd / f"e4_cost_{devc}_{gates}.png", dpi=120); plt.close()
    rows = load(d, "e3_hardneg.csv")
    if rows:
        plt.figure()
        for method in ["choi", "haar", "product", "basis"]:
            g = defaultdict(list)
            for r in rows:
                if r["defect"] == "mcp" and r["method"] == method:
                    g[int(fnum(r["param"]))].append(max(fnum(r["deviation"]), 1e-18))
            if g:
                ms = sorted(g)
                plt.semilogy(ms, [statistics.median(g[m]) for m in ms], marker="o", label=f"{method} median")
                if method != "choi":
                    plt.semilogy(ms, [quantile(g[m], 0.01) for m in ms], ls="--", label=f"{method} 1%")
        plt.axhline(1e-9, color="k", lw=0.8, label="tol 1e-9")
        plt.xlabel("m (multi-controlled Z width)"); plt.ylabel("single-state deviation")
        plt.title("e3: localized differences"); plt.legend(fontsize=7); plt.grid(True, which="both", alpha=0.3)
        plt.savefig(pd / "e3_localization.png", dpi=120); plt.close()
    return f"Plots written to {pd}/."


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: analyze.py RESULTS_DIR")
    d = Path(sys.argv[1])
    out = [f"# Equivalence-checking testbench report: `{d.name}`\n"]
    rec = {}
    section_env(d, out)
    section_e1(d, out)
    section_e2(d, out, rec)
    section_e3(d, out, rec)
    section_e3b(d, out)
    section_e4(d, out, rec)
    section_e5(d, out)
    section_e6(d, out, rec)
    section_recommendation(out, rec)
    out.append("\n" + plots(d))
    print("\n".join(out))


if __name__ == "__main__":
    main()
