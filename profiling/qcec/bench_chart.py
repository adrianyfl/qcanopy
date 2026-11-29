#!/usr/bin/env python3
"""Chart a qcec_profile run over prebuilt benchmark datasets (profiling/benchmarks).

One row per (suite, family, variant), one cell per size in increasing qubit count. A cell
shows the check time of the equivalent (compiled) pair, colored on a log scale, and below
it the slowest non-equivalent pair. Timeouts, out-of-memory failures, inconclusive and
wrong verdicts, and "probably" answers (no proof) are marked with an icon and a label. Also prints each series' frontier:
the largest size whose equivalent pair QCEC proved within the timeout.

usage: python bench_chart.py RUN_DIR [--strategy NAME] [--container NAME]
       -> writes RUN_DIR/bench_chart.html (bench_chart-<strategy>.html if the run has
          several strategies)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from progress_chart_css import CSS  # noqa: E402
from qcec_profile import is_oom, read_manifest  # noqa: E402

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("run_dir", type=Path)
ap.add_argument("--strategy")
ap.add_argument("--container")
args = ap.parse_args()

run = args.run_dir
meta = json.loads((run / "run.json").read_text())
sweep = meta["sweep"]
strategy = args.strategy or next(iter(sweep["strategies"]))
recs = [json.loads(l) for l in (run / "results.jsonl").read_text().splitlines() if l.strip()]
recs = {r["key"]: r for r in recs if r["strategy"] == strategy and r["repeat"] == 0}

active = True
if args.container:
    try:
        active = bool(subprocess.run(["docker", "ps", "-q", "--filter", f"name=^{args.container}$"],
                                     capture_output=True, text=True, timeout=20).stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass


def state(r: dict | None) -> str:
    if r is None:
        return "pending"
    o = r["outcome"]
    if o == "correct":
        return "done"
    if o == "probable":   # a "probably ..." answer, right way round, but no proof
        return "probable"
    if o == "error":
        return "oom" if is_oom(r) else "error"
    return {"timeout": "timeout", "inconclusive": "inconclusive", "incorrect": "wrong", "wrong_hint": "hint",
            "skipped": "skipped"}.get(o, o)


# Datasets in run order (smallest first), grouped into series.
series: dict[tuple, list] = {}
order = []
n_done = n_total = 0
first_pending = None
for ds_dir in sorted((run / "datasets").iterdir()):
    if not (ds_dir / "manifest.jsonl").exists():
        continue
    header, cases = read_manifest(ds_dir)
    cfg = header["config"]
    key = (cfg.get("suite", ""), cfg["family"], cfg.get("variant", ""))
    cells = []
    for c in cases:
        r = recs.get(f"{ds_dir.name}/{c['case_id']}/{strategy}/0")
        n_total += 1
        n_done += r is not None
        cells.append({"kind": c["transform"]["kind"], "expected": c["expected_relation"], "state": state(r),
                      "t": r.get("wall_s") if r else None, "by": r.get("decided_by") if r else None,
                      "verdict": r.get("equivalence") if r else None,
                      "label": c.get("verification", {}).get("status"),
                      "b": c.get("gates", {}).get("b")})
    series.setdefault(key, []).append({
        "ds": ds_dir.name, "q": cfg["qubits"], "a": cfg.get("gates"),
        "b": header.get("compile", {}).get("b_gates"), "cases": cells})
    order.append((cfg["qubits"], cfg.get("gates", 0), ds_dir.name))

rows = []
for (suite, fam, var), pts in sorted(series.items()):
    pts.sort(key=lambda p: (p["q"], p["a"] or 0, p["ds"]))
    rows.append({"suite": suite, "family": fam, "variant": var, "points": pts})

# The profiler runs datasets smallest first; the first unfinished check is the running one.
running_ds = None
if active and n_done < n_total:
    for _, _, name in sorted(order):
        pts = [p for r in rows for p in r["points"] if p["ds"] == name]
        if pts and any(c["state"] == "pending" for c in pts[0]["cases"]):
            running_ds = name
            break

timeout = float(sweep["strategies"][strategy].get("timeout", sweep.get("timeout", 0)) or 0)
data = {"rows": rows, "running": running_ds, "paused": bool(args.container) and not active and n_done < n_total,
        "done": n_done, "total": n_total, "timeout": timeout,
        "updated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "started": meta.get("started", "")[:16].replace("T", " "),
        "note": (f"MQT QCEC {meta['versions'].get('mqt.qcec', '?')}, strategy \"{strategy}\""
                 + (f", {timeout:g} s timeout" if timeout else ", no timeout")
                 + ". Each cell is one benchmark size: the colored value is the time to check the equivalent "
                   "(compiled) pair; the line below is the slowest of the non-equivalent pairs (one gate "
                   "missing, one CNOT flipped). Times are QCEC's verify() wall time.")}

# Frontier: largest qubit count whose equivalent pair was proven ("probably" does not count).
print(f"{'suite':<9}{'family':<26}{'variant':<8}{'largest proven':>16}{'A gates':>9}{'B gates':>9}  next")
for r in rows:
    ok = [p for p in r["points"] if p["cases"] and p["cases"][0]["state"] == "done"]
    best = max(ok, key=lambda p: p["q"]) if ok else None
    nxt = next((p for p in r["points"] if best is None or p["q"] > best["q"]), None)
    nxt_s = f"{nxt['q']}q {nxt['cases'][0]['state']}" if nxt else "-"
    print(f"{r['suite']:<9}{r['family'][:25]:<26}{r['variant']:<8}"
          f"{(str(best['q']) + 'q') if best else '-':>16}{(best['a'] if best else '-'):>9}"
          f"{(best['b'] if best else '-'):>9}  {nxt_s}")

HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>QCEC on structured benchmarks</title>
<style>
/*__CSS__*/
figure { max-width: 1180px; }
.suite { font-size: 14px; font-weight: 600; margin: 18px 0 6px; }
.rows { display: grid; grid-template-columns: max-content 1fr; gap: 3px 10px; align-items: stretch; }
.rlab { font-size: 12px; color: var(--text-secondary); text-align: right; align-self: center; white-space: nowrap; }
.rlab b { color: var(--text-primary); font-weight: 600; }
.strip { display: flex; flex-wrap: wrap; gap: 2px; }
.strip .cell { width: 84px; height: 54px; }
.cell .q { font-size: 10px; opacity: 0.8; }
.icon-bad { color: var(--critical); font-weight: 700; }
</style>
</head>
<body>
<div class="viz-root">
<figure>
  <h1>QCEC on structured benchmarks</h1>
  <p class="sub" id="sub"></p>
  <div class="toolbar"><button id="toggle" aria-pressed="false">Show table</button></div>
  <div id="chart"></div>
  <div class="legend">
    <div class="scale" aria-hidden="true">
      <div>Equivalent pair: check time</div>
      <div class="bar" id="swatches"></div>
      <div class="ticks" id="ticks"></div>
    </div>
    <div class="keys">
      <div><span class="icon-bad">&#x2715;</span> Timed out or out of memory</div>
      <div><span class="icon-bad">?</span> Inconclusive (QCEC returned no answer)</div>
      <div><span class="icon-bad">&asymp;</span> Probably: QCEC's answer points the right way but is not a proof (usually the time ran out)</div>
      <div><span class="icon-bad">~</span> Wrong hint: only a &ldquo;probably&rdquo; answer, pointing the wrong way</div>
      <div><span class="icon-bad">!</span> Wrong verdict</div>
      <div><span class="icon-run">&#x25CF;</span> Running now &nbsp; <span style="color:var(--text-muted)">&#x25CB;</span> Pending &nbsp; <span style="color:var(--text-muted)">&#x2013;</span> Skipped after a failure at a smaller size</div>
    </div>
  </div>
  <div id="tableview" hidden></div>
  <p class="note" id="note"></p>
</figure>
<div class="tip" id="tip" role="tooltip"></div>
</div>
<script>
const DATA = /*__DATA__*/null;
if (location.hash === "#dark" || location.hash === "#light") document.documentElement.dataset.theme = location.hash.slice(1);
const BINS = [0.01, 0.1, 1, 10, 60, 600];
const BIN_LABELS = ["<10 ms", "10–100 ms", "0.1–1 s", "1–10 s", "10–60 s", "1–10 min", "≥10 min"];
const bin = s => { let i = 0; while (i < BINS.length && s >= BINS[i]) i++; return i; };
const fmt = s => s == null ? "–" : s < 1 ? (s * 1e3).toFixed(s < 0.01 ? 1 : 0) + " ms"
  : s < 60 ? s.toFixed(s < 10 ? 2 : 1) + " s" : s < 3600 ? (s / 60).toFixed(1) + " min" : (s / 3600).toFixed(1) + " h";
const fmtN = n => n == null ? "–" : n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e4 ? Math.round(n / 1e3) + "k" : String(n);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const KIND = { compiled: "equivalent (compiled)", missing_gate: "one gate missing", flipped_cx: "CNOT flipped" };
const STATE = { done: "decided", timeout: "timed out", oom: "out of memory", error: "error", inconclusive: "inconclusive",
  wrong: "WRONG verdict", hint: "wrong hint (a \"probably\" answer pointing the wrong way)",
  probable: "only a \"probably\" answer (right way round, no proof)", skipped: "skipped", pending: "pending" };
const ICON = { timeout: "✕", oom: "✕", error: "✕", inconclusive: "?", probable: "≈", hint: "~", wrong: "!" };
const CELL = { timeout: "timed out", oom: "out of mem.", error: "error", inconclusive: "no verdict", probable: "probably", hint: "wrong hint", wrong: "WRONG" };

document.getElementById("note").textContent = DATA.note;
document.getElementById("sub").textContent = `${DATA.done} of ${DATA.total} checks done (${Math.round(100 * DATA.done / DATA.total)}%). ` +
  `Run started ${DATA.started} UTC; chart updated ${DATA.updated}.` + (DATA.paused ? " Run is paused." : "");

function short(c) {  // text for one case
  if (c.state === "done") return fmt(c.t);
  if (c.state === "pending") return "…";
  return { timeout: "t/o", oom: "OOM", error: "err", inconclusive: "?", probable: "≈", hint: "~", wrong: "!", skipped: "–" }[c.state];
}
function worstNeq(p) {
  const ne = p.cases.filter(c => c.expected !== "equivalent");
  if (!ne.length) return null;
  const bad = ne.find(c => !["done", "pending", "skipped"].includes(c.state));
  if (bad) return bad;
  if (ne.every(c => c.state === "done")) return ne.reduce((a, b) => (b.t > a.t ? b : a));
  return ne.find(c => c.state === "pending") || ne[0];
}

const tip = document.getElementById("tip");
function showTip(r, p, x, y) {
  tip.replaceChildren();
  tip.appendChild(el("div", "t", `${r.family} · ${r.variant} · ${p.q} qubits`));
  const rows = [["A gates", fmtN(p.a)], ["B gates (compiled)", fmtN(p.b)]];
  for (const c of p.cases) rows.push([KIND[c.kind] || c.kind, c.state === "done" ? `${fmt(c.t)}${c.by ? " · " + c.by.replace(/_/g, " ") : ""}` : STATE[c.state]]);
  rows.push(["Label", p.cases[0]?.label === "verified" ? "verified (dense unitary)" : "by construction"]);
  for (const [k, v] of rows) { const e = el("div", "row"); e.append(el("span", null, k), el("b", null, v)); tip.appendChild(e); }
  tip.style.display = "block";
  tip.style.left = Math.min(x + 14, innerWidth - tip.offsetWidth - 8) + "px";
  tip.style.top = Math.min(y + 14, innerHeight - tip.offsetHeight - 8) + "px";
}
const hideTip = () => { tip.style.display = "none"; };

const chart = document.getElementById("chart");
let suite = null, grid = null;
for (const r of DATA.rows) {
  if (r.suite !== suite) {
    suite = r.suite;
    chart.appendChild(el("div", "suite", { mqtbench: "MQT Bench", feynman: "Feynman arithmetic suite" }[suite] || suite));
    grid = el("div", "rows"); chart.appendChild(grid);
  }
  const lab = el("div", "rlab"); lab.append(el("b", null, r.family), document.createTextNode(" · " + r.variant));
  grid.appendChild(lab);
  const strip = el("div", "strip");
  for (const p of r.points) {
    const eq = p.cases[0], ne = worstNeq(p);
    const cell = el("div", "cell"); cell.tabIndex = 0; cell.setAttribute("role", "img");
    const running = DATA.running === p.ds;
    cell.appendChild(el("div", "q", `${p.q}q · ${fmtN(p.b)} gates`));
    const v = el("div", "v");
    if (eq.state === "done") {
      const b = bin(eq.t); cell.style.background = `var(--b${b})`; cell.style.color = `var(--t${b})`;
      v.textContent = fmt(eq.t);
    } else {
      cell.classList.add("empty");
      if (running && eq.state === "pending") { v.appendChild(el("span", "icon-run", "● ")); v.appendChild(document.createTextNode("Running")); }
      else if (ICON[eq.state]) { v.appendChild(el("span", "icon-bad", ICON[eq.state] + " ")); v.appendChild(document.createTextNode(CELL[eq.state])); }
      else { cell.classList.add("pending"); v.textContent = eq.state === "skipped" ? "– skipped" : "○ pending"; }
    }
    cell.appendChild(v);
    if (ne) cell.appendChild(el("div", "s", "≠ " + short(ne)));
    const label = `${r.family} ${r.variant} ${p.q} qubits: ` + p.cases.map(c => `${KIND[c.kind] || c.kind} ${c.state === "done" ? fmt(c.t) : STATE[c.state]}`).join("; ");
    cell.setAttribute("aria-label", label);
    cell.addEventListener("mousemove", e => showTip(r, p, e.clientX, e.clientY));
    cell.addEventListener("mouseleave", hideTip);
    cell.addEventListener("focus", () => { const b = cell.getBoundingClientRect(); showTip(r, p, b.right, b.top); });
    cell.addEventListener("blur", hideTip);
    strip.appendChild(cell);
  }
  grid.appendChild(strip);
}

const sw = document.getElementById("swatches"), tk = document.getElementById("ticks");
BIN_LABELS.forEach((l, i) => { const s = el("div", "sw"); s.style.background = `var(--b${i})`; sw.appendChild(s); tk.appendChild(el("span", null, l)); });

const tv = document.getElementById("tableview");
const table = el("table"), thead = el("tr");
for (const h of ["Suite", "Variant", "Family", "Qubits", "A gates", "B gates", "Equivalent", "Gate missing", "CNOT flipped"]) thead.appendChild(el("th", null, h));
table.appendChild(thead);
for (const r of DATA.rows) for (const p of r.points) {
  const tr = el("tr");
  const byKind = k => { const c = p.cases.find(c => c.kind === k); return c ? (c.state === "done" ? fmt(c.t) : STATE[c.state]) : "–"; };
  for (const v of [r.suite, r.variant, r.family, p.q, fmtN(p.a), fmtN(p.b), byKind("compiled"), byKind("missing_gate"), byKind("flipped_cx")])
    tr.appendChild(el("td", null, String(v)));
  table.appendChild(tr);
}
tv.appendChild(table);
const btn = document.getElementById("toggle");
btn.addEventListener("click", () => {
  const show = tv.hidden; tv.hidden = !show; chart.hidden = show;
  btn.textContent = show ? "Show chart" : "Show table"; btn.setAttribute("aria-pressed", String(show));
});
</script>
</body>
</html>
"""

blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
out = run / ("bench_chart.html" if len(sweep["strategies"]) == 1 else f"bench_chart-{strategy}.html")
out.write_text(HTML.replace("/*__CSS__*/", CSS).replace("/*__DATA__*/null", blob), encoding="utf-8")
print(out)
