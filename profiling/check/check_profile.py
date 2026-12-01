#!/usr/bin/env python3
"""Profile `qcanopy check` on the structured benchmark pairs and compare it with MQT QCEC.

The pairs are the ones the QCEC profiler ran on branch profile/mqt-qcec
(profiling/benchmarks/build_pairs.py, suite "structured"; 378 datasets of 3 pairs each:
one compiled, equivalent B and two non-equivalent ones). This script runs them through the
`qcanopy` CLI under several configurations, with the same order and auto-skip rules as the
QCEC run, so the two can be compared check by check.

    check_profile.py run --datasets DIR [--configs SET] [--profile FILE] [--qcanopy BIN]
    check_profile.py run --resume RUN_DIR
    check_profile.py summary RUN_DIR
    check_profile.py compare RUN_DIR QCEC_RESULTS_JSONL [--out FILE]

Configuration sets (--configs; run.json records the one used, so compare reads any run):
  omp (default)  cpu-1t   --device cpu --threads 1   single-threaded CPU simulator
                 cpu-omp  --device cpu               OpenMP threads (calibrated count)
                 gpu      (no device option)         CPU or GPU, whichever the model picks
                 All three use the calibration profile: --profile FILE, or else `run` first runs
                 `qcanopy calibrate` in the same container and keeps its profile and log in
                 the run directory, so the three differ only in threads and device.
  v1             cpu      --device cpu               (run 20261129-164818: before OpenMP and
                 default  (no options)                calibration, built-in cost model)

Standard library only. Linux only for `run` (resource limits, oom_score_adj, wait4).

Rules, mirroring profiling/qcec/sweeps/structured.toml:
  - Datasets run in order of (qubits, gates, name); each pair runs under every
    configuration in turn, so drift hits all configurations alike.
  - Timeout 300 s per check. qcanopy has no internal time limit, so the process (and the
    Python rewriter it may have started) is killed at the timeout.
  - A series (configuration x suite x family x variant) that times out twice at one size
    skips that size's remaining pairs and every larger size.
  - Out of memory at q qubits skips every larger size of that series.
  - Configurations with --device cpu get an 11 GB address-space cap per check, like QCEC.
    The others cannot (the CUDA driver reserves a large address space), so they rely on the
    container's memory limit; the runner protects itself from the OOM killer.
  - qcanopy checks memory before any work and fails in milliseconds ("not enough memory"),
    recorded as out of memory. (Set v1 predated that check: there, checks whose single state
    vector exceeded the container's memory were recorded as out of memory without running,
    "predicted": true.)

Timing: wall_s is the whole `qcanopy check` process: start-up, parsing both files, the
plan, CUDA initialisation when the GPU is used, the Python rewriter when it runs, and the
check. QCEC's wall_s was verify() alone, with loading (load_s) measured separately and a
warm-up beforehand; `compare` therefore uses QCEC's load_s + wall_s. run.json records the
fixed per-process overhead of each configuration (a 4-qubit check of a circuit with itself).
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import platform
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]

# Configuration sets: name -> {args (extra `qcanopy check` arguments; "{profile}" is replaced
# by the calibration profile), label}. A run uses one set; run.json records it.
CONFIG_SETS: dict[str, dict[str, dict[str, Any]]] = {
    "omp": {
        "cpu-1t": {"args": ["--device", "cpu", "--threads", "1", "--profile", "{profile}"],
                   "label": "qcanopy CPU 1 thread"},
        "cpu-omp": {"args": ["--device", "cpu", "--profile", "{profile}"], "label": "qcanopy CPU OpenMP"},
        "gpu": {"args": ["--profile", "{profile}"], "label": "qcanopy CPU+GPU"},
    },
    "v1": {
        "cpu": {"args": ["--device", "cpu"], "label": "qcanopy CPU"},
        "default": {"args": [], "label": "qcanopy default"},
    },
}
# The configurations of the run being processed (set by cmd_run / load_configs).
CONFIGS: dict[str, dict[str, Any]] = CONFIG_SETS["omp"]
TIMEOUT_S = 300.0
SKIP_AFTER_TIMEOUTS = 2
CPU_MEMORY_LIMIT_GB = 11.0


# --------------------------------------------------------------------------- datasets
def read_manifest(ds_dir: Path) -> tuple[dict, list[dict]]:
    lines = [json.loads(l) for l in (ds_dir / "manifest.jsonl").read_text().splitlines() if l.strip()]
    return lines[0], [l for l in lines[1:] if l.get("record_type") == "case"]


def find_datasets(root: Path) -> list[tuple[str, dict, list[dict], Path]]:
    found = []
    for m in sorted(root.glob("*/manifest.jsonl")):
        header, cases = read_manifest(m.parent)
        found.append((m.parent.name, dict(header["config"]), cases, m.parent))
    if not found:
        sys.exit(f"no datasets (*/manifest.jsonl) under {root}")
    found.sort(key=lambda d: (d[1].get("qubits", 0), d[1].get("gates", 0), d[0]))
    return found


def series_key(cfg: dict, config: str) -> tuple:
    return (config, cfg.get("suite"), cfg.get("family"), cfg.get("variant"))


# --------------------------------------------------------------------------- one check
def run_qcanopy(binary: str, a: Path, b: Path, extra: list[str], timeout: float,
                mem_limit_gb: float | None) -> dict[str, Any]:
    """Run one `qcanopy check --json`; return status, wall time, parsed JSON or error."""

    import resource  # Linux only; imported here so summary/compare run anywhere

    def preexec() -> None:
        if mem_limit_gb:
            cap = int(mem_limit_gb * (1 << 30))
            resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
        try:  # make the check, not the runner, the OOM killer's first choice
            with open("/proc/self/oom_score_adj", "w") as f:
                f.write("1000")
        except OSError:
            pass

    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        t0 = time.perf_counter()
        p = subprocess.Popen([binary, "check", str(a), str(b), "--json", *extra], stdout=out, stderr=err,
                             preexec_fn=preexec, start_new_session=True)
        box: dict[str, Any] = {}

        def reap() -> None:
            _, status, ru = os.wait4(p.pid, 0)
            box["t"] = time.perf_counter()
            box["status"], box["ru"] = status, ru

        th = threading.Thread(target=reap, daemon=True)
        th.start()
        th.join(timeout)
        if th.is_alive():
            try:
                os.killpg(p.pid, signal.SIGKILL)   # the check and any rewriter it started
            except ProcessLookupError:
                pass
            th.join()
            p.returncode = 0  # reaped by wait4 above; keep Popen from waiting again
            return {"status": "timeout", "wall_s": time.perf_counter() - t0,
                    "error": f"killed at the {timeout:.0f} s timeout"}
        p.returncode = 0
        wall = box["t"] - t0
        st, ru = box["status"], box["ru"]
        out.seek(0)
        err.seek(0)
        stdout = out.read().decode(errors="replace")
        stderr = err.read().decode(errors="replace")

    rec: dict[str, Any] = {"wall_s": wall, "cpu_s": ru.ru_utime + ru.ru_stime, "peak_rss_mb": ru.ru_maxrss / 1024}
    if os.WIFSIGNALED(st):
        sig = os.WTERMSIG(st)
        rec["exit"] = -sig
        if sig == signal.SIGKILL:
            rec.update(status="oom", error="killed by SIGKILL (out of memory)")
        else:
            rec.update(status="error", error=f"killed by signal {sig}; {last_line(stderr)}")
        return rec
    code = os.WEXITSTATUS(st)
    rec["exit"] = code
    if code in (0, 1):
        try:
            rec["result"] = json.loads(stdout.strip().splitlines()[-1])
            rec["status"] = "ok"
        except (json.JSONDecodeError, IndexError):
            rec.update(status="error", error=f"exit {code} without JSON; {last_line(stderr)}")
        if stderr.strip():
            rec["stderr"] = last_line(stderr)
        return rec
    msg = last_line(stderr)
    if "more than 32 qubits" in msg:
        rec.update(status="unsupported", error=msg)
    elif "out of memory" in msg.lower() or "not enough memory" in msg.lower() or "bad_alloc" in msg:
        rec.update(status="oom", error=msg)
    else:
        rec.update(status="error", error=msg)
    return rec


def last_line(text: str) -> str:
    lines = [l for l in text.strip().splitlines() if l.strip()]
    return lines[-1][:500] if lines else ""


def classify(expected: str, rec: dict) -> tuple[str, bool | None]:
    """(outcome, proof). proof: the verdict is exact (non-equivalent with a witness, or
    equivalent via the Choi check or a rewriter proof) rather than from random states."""
    st = rec["status"]
    if st != "ok":
        return {"timeout": "timeout", "skipped": "skipped", "oom": "out_of_memory",
                "unsupported": "unsupported"}.get(st, "error"), None
    r = rec["result"]
    got = "equivalent" if r["equivalent"] else "non_equivalent"
    proof = (not r["equivalent"]) or r.get("method") == "choi" or r.get("rewriter") == "proved"
    return ("correct" if got == expected else "incorrect"), proof


# --------------------------------------------------------------------------- run
def sh(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def host_info() -> dict[str, Any]:
    cpu = ""
    try:
        cpu = next(l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name"))
    except (OSError, StopIteration):
        pass
    mem = ""
    try:
        mem = f"{int(open('/sys/fs/cgroup/memory.max').read()) / (1 << 30):.1f} GiB (container limit)"
    except (OSError, ValueError):
        pass
    return {"platform": platform.platform(), "cpu": cpu, "cpus": os.cpu_count(), "memory": mem,
            "gpu": sh("nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"),
            "python": platform.python_version()}


def git_info() -> dict[str, Any]:
    g = lambda *a: sh("git", "-C", str(REPO), *a)  # noqa: E731
    return {"commit": g("rev-parse", "HEAD"), "branch": g("rev-parse", "--abbrev-ref", "HEAD"),
            # files whose content differs, ignoring line endings (a Windows checkout in Linux)
            "changed_files": [l for l in g("diff", "--ignore-cr-at-eol", "--name-only", "HEAD").splitlines() if l]}


def container_memory_bytes(default_gib: float = 14.0) -> int:
    try:
        return int(open("/sys/fs/cgroup/memory.max").read())
    except (OSError, ValueError):
        return int(default_gib * (1 << 30))


def memory_cap(name: str) -> float | None:
    """The address-space cap for a configuration: only CPU-only ones (CUDA needs a large one)."""
    args = CONFIGS[name]["args"]
    cpu_only = any(a == "--device" and i + 1 < len(args) and args[i + 1] == "cpu" for i, a in enumerate(args))
    return CPU_MEMORY_LIMIT_GB if cpu_only else None


def load_configs(meta: dict) -> dict[str, dict[str, Any]]:
    """The configurations a run used (run.json). Old runs stored name -> args."""
    configs = meta.get("configs") or CONFIG_SETS["v1"]
    out = {}
    for name, c in configs.items():
        if isinstance(c, list):
            c = {"args": c, "label": CONFIG_SETS["v1"].get(name, {}).get("label", name)}
        out[name] = c
    return out


def calibrate(binary: str, run_dir: Path) -> Path:
    """Run `qcanopy calibrate` here (same container as the checks); keep profile and log."""
    profile = run_dir / "calibration.json"
    print("[check-profile] calibrating (qcanopy calibrate, about a minute)", flush=True)
    r = subprocess.run([binary, "calibrate", "--output", str(profile)], capture_output=True, text=True)
    (run_dir / "calibrate.log").write_text(r.stdout + r.stderr)
    if r.returncode != 0:
        sys.exit(f"qcanopy calibrate failed:\n{r.stdout}{r.stderr}")
    print(r.stdout, end="", flush=True)
    return profile


def measure_overhead(binary: str, tiny: Path, reps: int = 7) -> dict[str, float]:
    out = {}
    for name, c in CONFIGS.items():
        ts = []
        for _ in range(reps):
            r = run_qcanopy(binary, tiny, tiny, c["args"], 60, memory_cap(name))
            if r["status"] == "ok":
                ts.append(r["wall_s"])
        out[name] = statistics.median(ts) if ts else None
    return out


def cmd_run(args: argparse.Namespace) -> None:
    global CONFIGS
    binary = str(Path(args.qcanopy).resolve())
    if args.resume:
        run_dir = Path(args.resume)
        meta = json.loads((run_dir / "run.json").read_text())
        root = Path(meta["datasets"])
        CONFIGS = load_configs(meta)
    else:
        root = Path(args.datasets).resolve()
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        run_dir = Path(args.out) / f"{stamp}-structured"
        run_dir.mkdir(parents=True)
        configs = json.loads(json.dumps(CONFIG_SETS[args.configs]))
        profile = None
        if any("{profile}" in c["args"] for c in configs.values()):
            if args.profile:
                profile = run_dir / "calibration.json"
                profile.write_bytes(Path(args.profile).read_bytes())
            else:
                profile = calibrate(binary, run_dir)
            for c in configs.values():
                c["args"] = [str(profile) if a == "{profile}" else a for a in c["args"]]
        CONFIGS = configs
        meta = {"started": dt.datetime.now().isoformat(timespec="seconds"), "datasets": str(root),
                "qcanopy": binary, "config_set": args.configs, "configs": CONFIGS,
                "profile": str(profile) if profile else None, "timeout_s": TIMEOUT_S,
                "skip_after_timeouts": SKIP_AFTER_TIMEOUTS, "cpu_memory_limit_gb": CPU_MEMORY_LIMIT_GB,
                "host": host_info(), "git": git_info()}
    try:  # keep the runner alive if a check exhausts the container's memory
        with open("/proc/self/oom_score_adj", "w") as f:
            f.write("-1000")
    except OSError:
        print("[check-profile] note: cannot lower the runner's oom_score_adj (not root?)", flush=True)

    datasets = find_datasets(root)
    max_q = args.max_qubits if args.max_qubits is not None else meta.get("max_qubits")
    if max_q is not None:
        meta["max_qubits"] = max_q
        datasets = [d for d in datasets if d[1].get("qubits", 0) <= max_q]
    tiny = datasets[0][3] / datasets[0][2][0]["files"]["a"]
    # Warm-up (file cache, GPU driver), then the fixed per-process overhead.
    for c in CONFIGS.values():
        run_qcanopy(binary, tiny, tiny, c["args"], 60, None)
    if "overhead_s" not in meta:
        meta["overhead_s"] = measure_overhead(binary, tiny)
        meta["overhead_case"] = str(tiny.relative_to(root))
    (run_dir / "run.json").write_text(json.dumps(meta, indent=2))
    print(f"[check-profile] {run_dir}\n[check-profile] {len(datasets)} datasets, configs {list(CONFIGS)}, "
          f"overhead per process {meta['overhead_s']}", flush=True)

    tasks = []
    for ds, cfg, cases, ds_dir in datasets:
        for case in cases:
            for name in CONFIGS:
                tasks.append({"key": f"{ds}/{case['case_id']}/{name}", "dataset": ds, "cfg": cfg,
                              "case": case, "config": name, "dir": ds_dir})

    results_path = run_dir / "results.jsonl"
    old = [json.loads(l) for l in results_path.read_text().splitlines() if l.strip()] if results_path.exists() else []
    done = {r["key"] for r in old}
    timeouts_at: dict[tuple, collections.Counter] = collections.defaultdict(collections.Counter)
    skip_from: dict[tuple, int] = {}
    oom_at: dict[tuple, int] = {}
    by_key = {t["key"]: t for t in tasks}

    def note(task: dict, rec: dict) -> None:
        g, q = series_key(task["cfg"], task["config"]), task["cfg"]["qubits"]
        if rec["outcome"] == "timeout":
            timeouts_at[g][q] += 1
            if timeouts_at[g][q] >= SKIP_AFTER_TIMEOUTS and q < skip_from.get(g, 1 << 30):
                skip_from[g] = q
                return True
        if rec["outcome"] == "out_of_memory" and q < oom_at.get(g, 1 << 30):
            oom_at[g] = q
        return False

    for r in old:
        if r["key"] in by_key:
            note(by_key[r["key"]], r)

    pending = [t for t in tasks if t["key"] not in done]
    print(f"[check-profile] {len(tasks)} checks, {len(done)} already done", flush=True)
    t_start = time.perf_counter()
    with results_path.open("a") as out:
        for i, task in enumerate(pending, 1):
            cfg, case, name = task["cfg"], task["case"], task["config"]
            g, q = series_key(cfg, name), cfg["qubits"]
            if q > 32:   # qcanopy's IR limit: rejected while parsing, in milliseconds
                res = run_qcanopy(binary, task["dir"] / case["files"]["a"], task["dir"] / case["files"]["b"],
                                  CONFIGS[name]["args"], TIMEOUT_S, None)
            elif q >= skip_from.get(g, 1 << 30):
                res = {"status": "skipped", "error": f"timed out twice at {skip_from[g]} qubits"}
            elif q > oom_at.get(g, 1 << 30):
                res = {"status": "skipped", "error": f"out of memory at {oom_at[g]} qubits"}
            else:
                res = run_qcanopy(binary, task["dir"] / case["files"]["a"], task["dir"] / case["files"]["b"],
                                  CONFIGS[name]["args"], TIMEOUT_S, memory_cap(name))
            rec = {"key": task["key"], "dataset": task["dataset"], "case_id": case["case_id"], "config": name,
                   "qubits": q, "gates": cfg.get("gates"), **{k: cfg[k] for k in ("suite", "family", "variant", "size")
                                                               if k in cfg},
                   "expected": case["expected_relation"], "transform": case.get("transform", {}).get("kind"),
                   "a_gates": case.get("gates", {}).get("a"), "b_gates": case.get("gates", {}).get("b"), **res}
            rec["outcome"], rec["proof"] = classify(rec["expected"], rec)
            out.write(json.dumps(rec) + "\n")
            out.flush()
            if note(task, rec):
                print(f"[check-profile] {name}: 2 timeouts at {q} qubits in {task['dataset']}; "
                      f"skipping the rest of this series", flush=True)
            if rec["outcome"] not in ("skipped", "unsupported"):
                r = rec.get("result", {})
                el = time.perf_counter() - t_start
                print(f"[{i}/{len(pending)} {el / 60:5.1f}m] {task['key']:<60} {rec['outcome']:<13} "
                      f"{rec.get('wall_s', 0):8.3f}s {r.get('method', '')} {r.get('device', '')} "
                      f"{r.get('threads', '')}t {r.get('rewriter', '')} {rec.get('error', '')}", flush=True)
    meta["finished"] = dt.datetime.now().isoformat(timespec="seconds")
    (run_dir / "run.json").write_text(json.dumps(meta, indent=2))
    print(f"[check-profile] done: {results_path}", flush=True)
    summary(run_dir)


# --------------------------------------------------------------------------- summary
OUTCOMES = ("correct", "incorrect", "timeout", "out_of_memory", "unsupported", "error", "skipped")


def load(run_dir: Path) -> list[dict]:
    return [json.loads(l) for l in (Path(run_dir) / "results.jsonl").read_text().splitlines() if l.strip()]


def summary(run_dir: Path) -> None:
    recs = load(run_dir)
    configs = load_configs(json.loads((Path(run_dir) / "run.json").read_text()))
    for name in configs:
        rs = [r for r in recs if r["config"] == name]
        c = collections.Counter(r["outcome"] for r in rs)
        proofs = sum(1 for r in rs if r["outcome"] == "correct" and r["proof"])
        t = sum(r.get("wall_s") or 0 for r in rs)
        print(f"{name:8} " + "  ".join(f"{o} {c[o]}" for o in OUTCOMES if c[o])
              + f"  | exact {proofs}  | total {t / 3600:.2f} h")


# --------------------------------------------------------------------------- compare
# Unified outcome per (system, pair). "exact": a definitive verdict (QCEC "correct"; qcanopy
# non-equivalent with a witness, or equivalent via Choi or a rewriter proof). "random":
# qcanopy's equivalent verdict from 2 Haar-random states (miss chance < 1e-12 on every hard
# case in the equiv testbench, but not a proof). "probable": QCEC's probably_* verdict that
# matches the label (from its simulation checker's 16 basis-state runs or ZX).
UNIFIED = ("exact", "random", "probable", "wrong", "wrong_hint", "no_verdict", "timeout",
           "out_of_memory", "unsupported", "error", "skipped")
LABEL = {"exact": "correct, exact", "random": "correct, 2 random states", "probable": "correct but only \"probably\"",
         "wrong": "wrong verdict", "wrong_hint": "\"probably\", pointing the wrong way",
         "no_verdict": "no verdict (gave up early)", "timeout": "timeout (300 s)", "out_of_memory": "out of memory",
         "unsupported": "unsupported (> 32 qubits)", "error": "other error", "skipped": "skipped (series cut off)"}
DECIDED = ("exact", "random")


def qcec_oom(r: dict) -> bool:
    err = r.get("error") or ""
    return r.get("status") == "error" and any(s in err for s in ("exit code -9", "MemoryError", "bad_alloc",
                                                                 "memory limit", "exit code -6"))


def unify_qcec(r: dict) -> tuple[str, float | None]:
    o = r["outcome"]
    u = {"correct": "exact", "probable": "probable", "incorrect": "wrong", "wrong_hint": "wrong_hint",
         "inconclusive": "no_verdict", "timeout": "timeout", "skipped": "skipped"}.get(o)
    if u is None:
        u = "out_of_memory" if qcec_oom(r) else "error"
    t = (r.get("wall_s") or 0) + (r.get("load_s") or 0) if r.get("wall_s") is not None else None
    return u, t


def unify_qcanopy(r: dict) -> tuple[str, float | None]:
    o = r["outcome"]
    if o == "correct":
        u = "exact" if r["proof"] else "random"
    else:
        u = {"incorrect": "wrong"}.get(o, o)
    return u, r.get("wall_s")


def fmt_s(t: float | None) -> str:
    if t is None:
        return "–"
    if t < 0.01:
        return f"{t * 1000:.1f} ms"
    if t < 1:
        return f"{t * 1000:.0f} ms"
    if t < 100:
        return f"{t:.1f} s"
    return f"{t:.0f} s"


def gmean(xs: list[float]) -> float:
    import math
    return math.exp(sum(math.log(x) for x in xs) / len(xs)) if xs else float("nan")


def compare(run_dir: Path, qcec_path: Path, out_path: Path | None) -> str:
    qc = [json.loads(l) for l in Path(qcec_path).read_text().splitlines() if l.strip()]
    cp = load(run_dir)
    systems: dict[str, dict[tuple, tuple[str, float | None]]] = collections.OrderedDict()
    info: dict[tuple, dict] = {}
    for strat, label in (("default", "QCEC default"), ("no_zx", "QCEC no-ZX")):
        systems[label] = {(r["dataset"], r["case_id"]): unify_qcec(r) for r in qc if r["strategy"] == strat}
    configs = load_configs(json.loads((Path(run_dir) / "run.json").read_text()))
    for name, c in configs.items():
        systems[c["label"]] = {(r["dataset"], r["case_id"]): unify_qcanopy(r) for r in cp if r["config"] == name}
    for r in qc + cp:
        info.setdefault((r["dataset"], r["case_id"]), r)
    names = list(systems)
    pairs = sorted(set().union(*[set(s) for s in systems.values()]),
                   key=lambda k: (info[k]["qubits"], info[k].get("gates") or 0, k))
    L: list[str] = []
    w = L.append

    # 1. outcomes
    w("## Outcomes\n")
    w(f"All {len(pairs)} pairs ({len({k[0] for k in pairs})} datasets x 3: one equivalent, two non-equivalent).\n")
    w("| outcome | " + " | ".join(names) + " |")
    w("|---|" + "---:|" * len(names))
    for u in UNIFIED:
        cnt = [sum(1 for k in pairs if systems[n].get(k, ("not run",))[0] == u) for n in names]
        if any(cnt):
            w(f"| {LABEL[u]} | " + " | ".join(str(c) for c in cnt) + " |")
    missing = [sum(1 for k in pairs if k not in systems[n]) for n in names]
    if any(missing):
        w("| not run yet | " + " | ".join(str(m) for m in missing) + " |")
    dec = [sum(1 for k in pairs if systems[n].get(k, ("",))[0] in DECIDED) for n in names]
    w("| **decided correctly** | " + " | ".join(f"**{d}**" for d in dec) + " |")
    tot = [sum(t for k in pairs for u, t in [systems[n].get(k, ("", None))] if t) for n in names]
    w("| total time | " + " | ".join(f"{t / 3600:.1f} h" for t in tot) + " |")
    w("")

    # 2. head-to-head runtime on pairs both decided
    w("## Runtime, head to head\n")
    w("On the pairs both sides decided correctly. Speed-up = QCEC time / qcanopy time "
      "(> 1: qcanopy faster). QCEC time is loading + verify(); qcanopy time is the whole "
      "`qcanopy check` process.\n")
    w("| qcanopy | vs | pairs | qcanopy faster | median speed-up | geometric mean | qcanopy median | QCEC median |")
    w("|---|---|---:|---:|---:|---:|---:|---:|")
    for a in names[2:]:
        for b in names[:2]:
            both = [k for k in pairs if systems[a].get(k, ("",))[0] in DECIDED
                    and systems[b].get(k, ("",))[0] == "exact"]
            sp = [systems[b][k][1] / systems[a][k][1] for k in both if systems[a][k][1] and systems[b][k][1]]
            if not sp:
                continue
            faster = sum(1 for s in sp if s > 1)
            w(f"| {a} | {b} | {len(sp)} | {faster} ({100 * faster / len(sp):.0f}%) | {statistics.median(sp):.2f}x | "
              f"{gmean(sp):.2f}x | {fmt_s(statistics.median(systems[a][k][1] for k in both))} | "
              f"{fmt_s(statistics.median(systems[b][k][1] for k in both))} |")
    w("")
    # qcanopy configurations against each other (later configurations vs earlier ones).
    ours = names[2:]
    if len(ours) > 1:
        w("## qcanopy configurations, head to head\n")
        w("On the pairs both configurations decided correctly. Speed-up = time of the second / time "
          "of the first (> 1: the first is faster). \"from 1 s\": only pairs where the second took at "
          "least 1 s, where threads and the GPU have work to speed up.\n")
        w("| configuration | vs | pairs | faster on | median speed-up | geometric mean | "
          "from 1 s: pairs | from 1 s: geometric mean |")
        w("|---|---|---:|---:|---:|---:|---:|---:|")
        for j in range(1, len(ours)):
            for i in range(j):
                a, b = ours[j], ours[i]
                both = [k for k in pairs if systems[a].get(k, ("",))[0] in DECIDED
                        and systems[b].get(k, ("",))[0] in DECIDED and systems[a][k][1] and systems[b][k][1]]
                if not both:
                    continue
                sp = [systems[b][k][1] / systems[a][k][1] for k in both]
                big = [systems[b][k][1] / systems[a][k][1] for k in both if systems[b][k][1] >= 1.0]
                faster = sum(1 for s in sp if s > 1)
                w(f"| {a} | {b} | {len(sp)} | {faster} ({100 * faster / len(sp):.0f}%) | "
                  f"{statistics.median(sp):.2f}x | {gmean(sp):.2f}x | {len(big)} | "
                  f"{gmean(big):.2f}x |" if big else
                  f"| {a} | {b} | {len(sp)} | {faster} ({100 * faster / len(sp):.0f}%) | "
                  f"{statistics.median(sp):.2f}x | {gmean(sp):.2f}x | 0 | – |")
        w("")

    # 3. by qubit range
    w("## Median time by size\n")
    w("Median seconds per pair over the pairs each configuration decided correctly (count in brackets).\n")
    buckets = [(1, 8), (9, 12), (13, 16), (17, 20), (21, 24), (25, 28), (29, 32), (33, 1 << 30)]
    w("| qubits | " + " | ".join(names) + " |")
    w("|---|" + "---:|" * len(names))
    for lo, hi in buckets:
        ks = [k for k in pairs if lo <= info[k]["qubits"] <= hi]
        if not ks:
            continue
        cells = []
        for n in names:
            ts = [systems[n][k][1] for k in ks if systems[n].get(k, ("",))[0] in DECIDED and systems[n][k][1]]
            cells.append(f"{fmt_s(statistics.median(ts))} ({len(ts)})" if ts else f"– (0)")
        rng = f"{lo}–{hi}" if hi < 1 << 30 else f"{lo}+"
        w(f"| {rng} ({len(ks)} pairs) | " + " | ".join(cells) + " |")
    w("")

    # 4. frontier per series: largest equivalent pair decided
    w("## Largest equivalent pair decided, per series\n")
    w("Qubits (and time) of the largest compiled, equivalent pair each configuration decided "
      "correctly. `*`: qcanopy's verdict came from 2 random states, not a proof.\n")
    series = collections.defaultdict(list)
    for k in pairs:
        r = info[k]
        if r["expected"] == "equivalent":
            series[(r.get("suite"), r.get("family"), r.get("variant"))].append(k)
    w("| suite | family | variant | sizes built | " + " | ".join(names) + " |")
    w("|---|---|---|---|" + "---|" * len(names))
    for s in sorted(series, key=lambda s: (s[0] or "", s[1] or "", s[2] or "")):
        ks = sorted(series[s], key=lambda k: info[k]["qubits"])
        cells = []
        for n in names:
            ok = [k for k in ks if systems[n].get(k, ("",))[0] in DECIDED]
            if not ok:
                cells.append("–")
                continue
            k = ok[-1]
            star = "*" if systems[n][k][0] == "random" else ""
            cells.append(f"{info[k]['qubits']}{star} ({fmt_s(systems[n][k][1])})")
        sizes = f"{info[ks[0]]['qubits']}–{info[ks[-1]]['qubits']}"
        w(f"| {s[0]} | {s[1]} | {s[2]} | {sizes} | " + " | ".join(cells) + " |")
    w("")
    text = "\n".join(L)
    if out_path:
        Path(out_path).write_text(text, encoding="utf-8")
    return text


def plot(run_dir: Path, qcec_path: Path, out_dir: Path) -> list[Path]:
    """Scatter of per-pair time, QCEC default vs each qcanopy configuration (needs matplotlib)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return []
    qc = {(r["dataset"], r["case_id"]): unify_qcec(r) for r in
          (json.loads(l) for l in Path(qcec_path).read_text().splitlines() if l.strip()) if r["strategy"] == "default"}
    cp = load(run_dir)
    paths = []
    configs = load_configs(json.loads((Path(run_dir) / "run.json").read_text()))
    for name, label in ((n, c["label"]) for n, c in configs.items()):
        xs, ys, cs = [], [], []
        for r in cp:
            if r["config"] != name:
                continue
            k = (r["dataset"], r["case_id"])
            u, t = unify_qcanopy(r)
            qu, qt = qc.get(k, ("", None))
            if u in DECIDED and qu == "exact" and t and qt:
                xs.append(qt)
                ys.append(t)
                cs.append(r["qubits"])
        if not xs:
            continue
        fig, ax = plt.subplots(figsize=(6.4, 5.6))
        sc = ax.scatter(xs, ys, c=cs, cmap="viridis", s=14, alpha=0.8, linewidths=0)
        lo, hi = min(xs + ys) / 1.5, max(xs + ys) * 1.5
        ax.plot([lo, hi], [lo, hi], color="#888", lw=1, ls="--")
        ax.set(xscale="log", yscale="log", xlim=(lo, hi), ylim=(lo, hi),
               xlabel="QCEC default: seconds per pair (load + verify)",
               ylabel=f"{label}: seconds per pair (whole process)",
               title=f"{label} vs QCEC default, pairs both decided ({len(xs)})")
        ax.text(0.03, 0.97, "below the line: qcanopy faster", transform=ax.transAxes, va="top", fontsize=9, color="#555")
        ax.grid(True, which="major", color="#eee")
        fig.colorbar(sc, ax=ax, label="qubits")
        fig.tight_layout()
        p = out_dir / f"time_qcec_vs_qcanopy_{name}.png"
        fig.savefig(p, dpi=120)
        plt.close(fig)
        paths.append(p)
    return paths


# --------------------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--datasets", help="directory of datasets (each with manifest.jsonl)")
    r.add_argument("--qcanopy", default=str(REPO / "build-profiling/src/cli/qcanopy"))
    r.add_argument("--out", default=str(REPO / "generated/check-profile"))
    r.add_argument("--resume", help="continue an interrupted run directory")
    r.add_argument("--max-qubits", type=int, help="only datasets with at most this many qubits (smoke test)")
    r.add_argument("--configs", choices=sorted(CONFIG_SETS), default="omp", help="configuration set (default omp)")
    r.add_argument("--profile", help="calibration profile to use (default: run qcanopy calibrate first)")
    s = sub.add_parser("summary")
    s.add_argument("run_dir")
    c = sub.add_parser("compare")
    c.add_argument("run_dir")
    c.add_argument("qcec_results", help="results.jsonl of the QCEC run on the same datasets")
    c.add_argument("--out", help="write the markdown here (default: RUN_DIR/compare.md)")
    args = ap.parse_args()
    if args.cmd == "run":
        if not args.resume and not args.datasets:
            ap.error("run needs --datasets or --resume")
        cmd_run(args)
    elif args.cmd == "compare":
        out = Path(args.out or Path(args.run_dir) / "compare.md")
        compare(Path(args.run_dir), Path(args.qcec_results), out)
        for p in plot(Path(args.run_dir), Path(args.qcec_results), out.parent):
            print(f"wrote {p}")
        print(f"wrote {out}")
    else:
        summary(Path(args.run_dir))


if __name__ == "__main__":
    main()
