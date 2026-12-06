#!/usr/bin/env python3
"""Run one shard of the qcanopy vs MQT QCEC comparison on one HTCondor execute point.

    run_shard.py --kind structured|gate-scaling|deep|midbug|compiled --part cpu|gpu --shard ID --repeat R
                 --datasets DIR --out DIR [--memory-gb 64] [--max-qubits N]

A shard is the unit of one job (profiling/htc/prepare.py writes the job lists):
  structured     one series (suite/family/variant), every size, so the series rules still apply
  gate-scaling   cpu: one pair ("dataset/case-id"); gpu: one dataset (its 4 pairs)
  deep, midbug, compiled   the stress test (make_stress.py, STRESS.md): as gate-scaling

Parts:
  cpu   QCEC (structured: default and no_zx; gate-scaling: the simulation checker) and qcanopy's
        cpu-1t and cpu-omp, each pair under every system in turn. Pin these jobs to one CPU model:
        the QCEC and qcanopy times of a pair always come from the same machine.
  gpu   qcanopy's CPU+GPU configuration ("gpu"), in GPU jobs.

qcanopy is calibrated first, on this machine and inside this job's CPU allotment
(OMP_NUM_THREADS), and every qcanopy check uses that profile. QCEC gets nthreads =
OMP_NUM_THREADS, so both tools use the CPUs the job requested and no more.

Rules, as in the local runs (profiling/check/check_profile.py, profiling/qcec/qcec_profile.py):
  - structured: 300 s per check (QCEC: cooperative 300 s, killed at 460 s); per system, 2
    timeouts at one size skip the rest of the series from that size, and out of memory at q
    qubits skips its larger sizes.
  - gate-scaling: qcanopy 3600 s; QCEC no cooperative limit, killed at --qcec-timeout
    (default 12 h). No skipping (a job is one pair or one point).
  - Memory: every CPU check gets an address-space cap of --memory-gb (QCEC and qcanopy alike).
    The GPU configuration can't have one (CUDA reserves a large address space); it is bounded by
    the job's cgroup, which run.json records.

Output (--out): qcec.jsonl (qcec_profile.py records), qcanopy.jsonl (check_profile.py records),
both with "repeat"; job.json (host, HTCondor ads, versions, settings); calibration.json and
calibrate.log. profiling/htc/merge.py combines the jobs.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import multiprocessing as mp
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
# QCANOPY_REPO: a newer copy of this script, sent with the job, run against the image's repo.
REPO = Path(os.environ.get("QCANOPY_REPO") or HERE.parents[1])
sys.path.insert(0, str(REPO / "profiling" / "check"))
sys.path.insert(0, str(REPO / "profiling" / "qcec"))
import check_profile as cp  # noqa: E402
import qcec_profile as qp   # noqa: E402

QCEC_STRATEGIES = {
    "structured": {"default": {}, "no_zx": {"run_zx_checker": False}},
    "gate-scaling": {"simulation": {"run_alternating_checker": False, "run_construction_checker": False,
                                    "run_simulation_checker": True, "run_zx_checker": False}},
}
ALL_QCEC = {**QCEC_STRATEGIES["structured"], **QCEC_STRATEGIES["gate-scaling"]}
KINDS = ("structured", "gate-scaling", "deep", "midbug", "compiled")
QCANOPY_CONFIGS = {"cpu": ("cpu-1t", "cpu-omp"), "gpu": ("gpu",)}
SKIP_AFTER_TIMEOUTS = 2


def condor_ad(var: str, keys: tuple[str, ...]) -> dict[str, str]:
    """Selected attributes of the job or machine ClassAd HTCondor writes for the job."""
    path = os.environ.get(var)
    out: dict[str, str] = {}
    if not path or not Path(path).exists():
        return out
    for line in Path(path).read_text(errors="replace").splitlines():
        k, sep, v = line.partition(" = ")
        if sep and k.strip() in keys:
            out[k.strip()] = v.strip().strip('"')
    return out


def cgroup_memory_max() -> str:
    try:
        rel = next(l[3:].strip() for l in open("/proc/self/cgroup") if l.startswith("0::"))
        d = Path("/sys/fs/cgroup") / rel.lstrip("/")
        while True:
            f = d / "memory.max"
            if f.exists():
                v = f.read_text().strip()
                if v != "max":
                    return f"{int(v) / (1 << 30):.1f} GiB ({d})"
            if d == Path("/sys/fs/cgroup") or d.parent == d:
                return "max"
            d = d.parent
    except (OSError, StopIteration, ValueError):
        return "unknown"


def select(datasets: list, kind: str, part: str, shard: str, max_q: int | None) -> list:
    """(name, cfg, cases, dir) of this shard, cases narrowed to one pair for gate-scaling cpu."""
    if kind == "structured":
        keep = [d for d in datasets if "/".join(str(d[1].get(k)) for k in ("suite", "family", "variant")) == shard]
    elif part == "cpu":
        ds, _, case_id = shard.partition("/")
        keep = [(n, c, [x for x in cases if x["case_id"] == case_id], p) for n, c, cases, p in datasets if n == ds]
    else:
        keep = [d for d in datasets if d[0] == shard]
    if max_q is not None:
        keep = [d for d in keep if d[1].get("qubits", 0) <= max_q]
    if not keep or not any(d[2] for d in keep):
        sys.exit(f"shard {shard!r} matched no pairs")
    return keep


def run_qcec(a: Path, b: Path, options: dict, coop: float, hard: float, mem_gb: float) -> dict[str, Any]:
    """One QCEC check in a forked worker (qcec_profile._worker), killed after `hard` seconds."""
    ctx = mp.get_context("fork")
    parent, child = ctx.Pipe(duplex=False)
    t0 = time.perf_counter()
    p = ctx.Process(target=qp._worker, args=(child, str(a), str(b), options, coop, True, mem_gb), daemon=True)
    p.start()
    child.close()
    if not parent.poll(hard):
        p.kill()
        p.join(5)
        parent.close()
        return {"status": "hard_timeout", "error": f"killed after {hard:.0f}s", "wall_s": time.perf_counter() - t0}
    try:
        payload = parent.recv()
    except EOFError:
        p.join(5)
        err = f"worker died (exit code {p.exitcode})"
        if p.exitcode == -6:
            err += f"; probably hit the {mem_gb} GB memory limit"
        payload = {"status": "error", "error": err}
    parent.close()
    p.join(5)
    return payload


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kind", choices=KINDS, required=True)
    ap.add_argument("--part", choices=("cpu", "gpu"), required=True)
    ap.add_argument("--shard", required=True)
    ap.add_argument("--repeat", type=int, default=0)
    ap.add_argument("--datasets", required=True, help="directory of datasets (each with manifest.jsonl)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--memory-gb", type=float, default=64.0, help="address-space cap per CPU check (default 64)")
    ap.add_argument("--max-qubits", type=int, help="only datasets with at most this many qubits (smoke test)")
    ap.add_argument("--timeout", type=float, help="qcanopy seconds per check (default 300 structured, 3600 gate-scaling)")
    ap.add_argument("--qcec-timeout", type=float, help="QCEC kill time (default 460 s structured, 43200 s gate-scaling)")
    ap.add_argument("--qcanopy", default=str(REPO / "build" / "src" / "cli" / "qcanopy"))
    ap.add_argument("--profile", help="use this calibration profile instead of calibrating here")
    ap.add_argument("--qcec-strategy", action="append", choices=sorted(ALL_QCEC),
                    help="QCEC configuration to run instead of the kind's own (repeatable)")
    ap.add_argument("--no-qcanopy", action="store_true", help="QCEC only: no calibration, no qcanopy")
    ap.add_argument("--no-qcec", action="store_true", help="qcanopy only")
    ap.add_argument("--configs", help="qcanopy configurations to run, comma-separated, in this order "
                                      "(default: cpu-1t,cpu-omp for --part cpu, gpu for --part gpu)")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    structured = args.kind == "structured"
    timeout = args.timeout or (300.0 if structured else 3600.0)
    qcec_coop = 300.0 if structured else 0.0
    qcec_hard = args.qcec_timeout or (460.0 if structured else 43200.0)
    threads = int(os.environ.get("OMP_NUM_THREADS") or 0) or os.cpu_count() or 1
    os.environ["OMP_NUM_THREADS"] = str(threads)   # qcanopy (and calibrate) use exactly these
    binary = str(Path(args.qcanopy).resolve())
    datasets = select(cp.find_datasets(Path(args.datasets).resolve()), args.kind, args.part, args.shard,
                      args.max_qubits)

    try:
        import mqt.core
        import mqt.qcec
        versions = {"mqt.qcec": mqt.qcec.__version__, "mqt.core": mqt.core.__version__}
    except ImportError:
        versions = {}
    if args.part == "cpu" and not versions and not args.no_qcec:
        sys.exit("mqt.qcec is not installed (run inside the qcanopy container)")
    commit_file = REPO / "COMMIT"
    meta: dict[str, Any] = {
        "started": dt.datetime.now().isoformat(timespec="seconds"),
        "kind": args.kind, "part": args.part, "shard": args.shard, "repeat": args.repeat,
        "datasets": [d[0] for d in datasets], "max_qubits": args.max_qubits,
        "threads": threads, "memory_limit_gb": args.memory_gb, "cgroup_memory_max": cgroup_memory_max(),
        "timeout_s": timeout, "qcec_timeout_s": [qcec_coop, qcec_hard],
        "commit": commit_file.read_text().strip() if commit_file.exists() else cp.git_info().get("commit"),
        "versions": versions, "host": cp.host_info(),
        "run_shard_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "qcec_strategies": args.qcec_strategy, "no_qcanopy": args.no_qcanopy, "no_qcec": args.no_qcec,
        "configs": args.configs,
        "machine_ad": condor_ad("_CONDOR_MACHINE_AD", ("Machine", "CpuModel", "Microarch", "TotalCpus",
                                                       "TotalMemory", "GPUs_DeviceName", "GPUs_DriverVersion",
                                                       "GPUs_GlobalMemoryMb", "OpSysAndVer")),
        "job_ad": condor_ad("_CONDOR_JOB_AD", ("ClusterId", "ProcId", "RequestCpus", "RequestMemory",
                                               "RequestGpus", "GlobalJobId")),
    }
    (out / "job.json").write_text(json.dumps(meta, indent=2))
    print(f"[htc] {args.kind} {args.part} shard {args.shard} repeat {args.repeat} on "
          f"{meta['machine_ad'].get('Machine', '?')} ({meta['host'].get('cpu')}, {meta['host'].get('gpu') or 'no GPU'}), "
          f"{threads} threads, memory cap {args.memory_gb} GB, cgroup {meta['cgroup_memory_max']}", flush=True)

    # Calibrate here, inside the job's allotment, unless a profile was given.
    if args.no_qcanopy:
        profile = None
    elif args.profile:
        profile = out / "calibration.json"
        profile.write_bytes(Path(args.profile).read_bytes())
    else:
        profile = cp.calibrate(binary, out)
    systems: list[tuple[str, str, Any]] = []   # (tool, name, options or args)
    if args.part == "cpu" and not args.no_qcec:
        strategies = ({s: ALL_QCEC[s] for s in args.qcec_strategy} if args.qcec_strategy
                      else QCEC_STRATEGIES.get(args.kind, {"default": {}}))
        systems += [("qcec", s, {**o, "nthreads": threads}) for s, o in strategies.items()]
    configs = args.configs.split(",") if args.configs else QCANOPY_CONFIGS[args.part]
    for name in () if args.no_qcanopy else configs:
        a = [str(profile) if x == "{profile}" else x for x in cp.CONFIG_SETS["omp"][name]["args"]]
        systems.append(("qcanopy", name, a))
    tiny = out / "warmup.qasm"   # a shard's own smallest pair can be 28 qubits
    tiny.write_text('OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[4];\nh q[0];\ncx q[0],q[1];\nt q[2];\ncx q[2],q[3];\n')
    for tool, name, a in systems:   # warm-up: file cache, CUDA driver; and the profile must be in use
        if tool == "qcanopy":
            r = cp.run_qcanopy(binary, tiny, tiny, a, 60, None)
            cm = (r.get("result") or {}).get("cost_model")
            if cm != "calibrated":
                sys.exit(f"qcanopy {name} did not use the calibration profile (cost_model {cm!r}): {r.get('error')}")
    if args.part == "gpu":
        # Without a usable GPU, "auto" would quietly run everything on the CPU and the GPU
        # results would be CPU times. Fail the job instead, so it shows up in merge.py.
        r = cp.run_qcanopy(binary, tiny, tiny, ["--device", "gpu", "--profile", str(profile)], 60, None)
        if r["status"] != "ok" or (r.get("result") or {}).get("device") != "gpu":
            sys.exit(f"no usable GPU in this job: {r.get('error') or r.get('result')}")
    if args.part == "cpu" and not args.no_qcec:
        qp._prepare_warmup()

    # Per system and series: (qubits -> timeouts) and the size limit after which to skip.
    timeouts: dict[str, dict[int, int]] = {}
    skip_from: dict[str, tuple[int, str]] = {}
    qf, cf = (out / "qcec.jsonl").open("a"), (out / "qcanopy.jsonl").open("a")
    t_start = time.perf_counter()
    for ds, cfg, cases, ds_dir in datasets:
        q = cfg.get("qubits", 0)
        for case in cases:
            a, b = ds_dir / case["files"]["a"], ds_dir / case["files"]["b"]
            for tool, name, opts in systems:
                lim = skip_from.get(name) if structured else None
                reason = None
                if lim and (q > lim[0] or (q == lim[0] and lim[1] == "timeout")):
                    reason = (f"timed out twice at {lim[0]} qubits" if lim[1] == "timeout"
                              else f"out of memory at {lim[0]} qubits")
                if tool == "qcec":
                    task = {"key": f"{ds}/{case['case_id']}/{name}/{args.repeat}", "dataset": ds, "cfg": cfg,
                            "case": case, "strategy": name, "repeat": args.repeat}
                    payload = ({"status": "skipped", "error": reason} if reason
                               else run_qcec(a, b, opts, qcec_coop, qcec_hard, args.memory_gb))
                    rec = qp.make_record(task, payload, out, qcec_coop)
                    rec["htc_shard"] = args.shard
                    timed_out = qp.undecided_at_timeout(rec, qcec_coop) if not reason else False
                    oom = qp.is_oom(rec) or ("memory limit" in (rec.get("error") or ""))
                    qf.write(json.dumps(rec) + "\n")
                    qf.flush()
                    outcome, wall = rec["outcome"], rec.get("wall_s")
                else:
                    if q > 32:   # qcanopy's IR limit: rejected while parsing, in milliseconds
                        res = cp.run_qcanopy(binary, a, b, opts, timeout, None)
                    elif reason:
                        res = {"status": "skipped", "error": reason}
                    else:
                        cap = args.memory_gb if name != "gpu" else None
                        res = cp.run_qcanopy(binary, a, b, opts, timeout, cap)
                    rec = {"key": f"{ds}/{case['case_id']}/{name}/r{args.repeat}", "dataset": ds,
                           "case_id": case["case_id"], "config": name, "repeat": args.repeat, "qubits": q,
                           "gates": cfg.get("gates"),
                           **{k: cfg[k] for k in ("suite", "family", "variant", "size") if k in cfg},
                           "expected": case["expected_relation"], "transform": case.get("transform", {}).get("kind"),
                           "a_gates": cp.case_gates(case, "a"), "b_gates": cp.case_gates(case, "b"),
                           "htc_shard": args.shard, **res}
                    rec["outcome"], rec["proof"] = cp.classify(rec["expected"], rec)
                    timed_out = rec["outcome"] == "timeout"
                    oom = rec["outcome"] == "out_of_memory"
                    cf.write(json.dumps(rec) + "\n")
                    cf.flush()
                    outcome, wall = rec["outcome"], rec.get("wall_s")
                if structured and timed_out:
                    n = timeouts.setdefault(name, {}).get(q, 0) + 1
                    timeouts[name][q] = n
                    if n >= SKIP_AFTER_TIMEOUTS and (name not in skip_from or q < skip_from[name][0]):
                        skip_from[name] = (q, "timeout")
                if structured and oom and (name not in skip_from or q < skip_from[name][0]):
                    skip_from[name] = (q, "oom")
                el = (time.perf_counter() - t_start) / 60
                print(f"[{el:6.1f}m] {ds}/{case['case_id']} {name:<10} {outcome:<14} "
                      f"{(wall or 0):9.3f}s {rec.get('error') or ''}"[:220], flush=True)
    qf.close()
    cf.close()
    meta["finished"] = dt.datetime.now().isoformat(timespec="seconds")
    meta["elapsed_s"] = time.perf_counter() - t_start
    (out / "job.json").write_text(json.dumps(meta, indent=2))
    print(f"[htc] done in {meta['elapsed_s'] / 60:.1f} min", flush=True)


if __name__ == "__main__":
    main()
