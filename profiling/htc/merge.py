#!/usr/bin/env python3
"""Combine the HTC jobs' results into run folders that check_profile.py can compare.

    python3 profiling/htc/merge.py RESULTS_DIR --out MERGED [--jobs jobs-cpu.txt jobs-gpu.txt]

RESULTS_DIR holds the NAME.tar.gz files the jobs returned. For each kind (structured, gate-scaling,
and the stress test's deep, midbug, compiled) MERGED gets:
  KIND/median/qcec/results.jsonl, KIND/median/qcanopy/{run.json,results.jsonl}
      one record per pair and system: of the repeats with the most common outcome, the one
      with the median time, plus "repeats_wall_s" and "repeats_outcomes" from all repeats
  KIND/rep0/..., KIND/rep1/...    each repeat on its own, in the same layout
and MERGED/hosts.md (which machines ran the jobs, any off the pinned hardware) and
MERGED/spread.md (how much the repeats' times vary). With --jobs, jobs that are missing or
didn't finish are listed and written to MERGED/missing-JOBS.txt, ready to resubmit
(condor_submit cpu.sub with the queue line pointed at that file).

Then, for each kind:
    python3 profiling/check/check_profile.py compare MERGED/KIND/median/qcanopy MERGED/KIND/median/qcec/results.jsonl

Python 3.6+ and the standard library only.
"""
import argparse
import collections
import json
import statistics
import sys
import tarfile
from pathlib import Path

LABELS = {"cpu-1t": "qcanopy CPU 1 thread", "cpu-omp": "qcanopy CPU OpenMP", "gpu": "qcanopy CPU+GPU"}
QCEC_LABELS = {"default": "QCEC default", "no_zx": "QCEC no-ZX", "simulation": "QCEC simulation checker"}


def read_jobs(results):
    """name -> {"job": job.json, "qcec": [...], "qcanopy": [...]} from NAME.tar.gz or NAME/ dirs."""
    jobs = {}
    for p in sorted(Path(results).iterdir()):
        files = {}
        if p.name.endswith(".tar.gz"):
            name = p.name[:-7]
            try:
                with tarfile.open(str(p)) as tf:
                    for m in tf.getmembers():
                        if m.isfile() and Path(m.name).name in ("job.json", "qcec.jsonl", "qcanopy.jsonl",
                                                                "calibration.json"):
                            files[Path(m.name).name] = tf.extractfile(m).read().decode()
            except (tarfile.TarError, EOFError) as e:
                print("warning: {}: {}".format(p.name, e), file=sys.stderr)
                continue
        elif p.is_dir() and (p / "job.json").exists():
            name = p.name
            for f in ("job.json", "qcec.jsonl", "qcanopy.jsonl", "calibration.json"):
                if (p / f).exists():
                    files[f] = (p / f).read_text(encoding="utf-8")
        else:
            continue
        if "job.json" not in files:
            continue
        lines = lambda t: [json.loads(l) for l in (t or "").splitlines() if l.strip()]  # noqa: E731
        try:
            calibration = json.loads(files.get("calibration.json") or "{}")
        except ValueError:
            calibration = {}
        jobs[name] = {"job": json.loads(files["job.json"]), "qcec": lines(files.get("qcec.jsonl")),
                      "qcanopy": lines(files.get("qcanopy.jsonl")), "calibration": calibration}
    return jobs


def qcec_time(r):
    return (r.get("wall_s") or 0) + (r.get("load_s") or 0) if r.get("wall_s") is not None else None


def median_record(recs, time_of):
    """Of the repeats with the most common outcome, the one with the median time."""
    outcomes = collections.Counter(r["outcome"] for r in recs)
    top = max(outcomes.values())
    modal = next(o for o, _ in sorted(outcomes.items(), key=lambda kv: (-kv[1], kv[0])) if outcomes[o] == top)
    pick = sorted((r for r in recs if r["outcome"] == modal), key=lambda r: time_of(r) or 0)
    rec = dict(pick[(len(pick) - 1) // 2])
    rec["repeats_wall_s"] = [time_of(r) for r in sorted(recs, key=lambda r: r.get("repeat", 0))]
    rec["repeats_outcomes"] = [r["outcome"] for r in sorted(recs, key=lambda r: r.get("repeat", 0))]
    return rec


def write_jsonl(path, recs):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r) + "\n")


def spread_rows(groups, time_of, label):
    """One spread.md row: relative spread (max - min) / median over pairs decided in every repeat."""
    rel, flips, n_multi = [], 0, 0
    for recs in groups.values():
        if len(recs) < 2:
            continue
        n_multi += 1
        if len({r["outcome"] for r in recs}) > 1:
            flips += 1
        ts = [time_of(r) for r in recs]
        if all(r["outcome"] == "correct" for r in recs) and all(t for t in ts):
            rel.append((max(ts) - min(ts)) / statistics.median(ts))
    if not rel:
        return "| {} | {} | {} | – | – | – |".format(label, n_multi, flips)
    rel.sort()
    p90 = rel[min(len(rel) - 1, int(0.9 * len(rel)))]
    return "| {} | {} | {} | {} | {:.1%} | {:.1%} |".format(label, n_multi, flips, len(rel), statistics.median(rel), p90)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("results")
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", nargs="*", default=[], help="job lists (jobs-cpu.txt ...) to check completeness")
    ap.add_argument("--settings", help="settings.json from prepare.py (default: next to the job lists)")
    ap.add_argument("--qcec-limit", type=float,
                    help="all but structured: count QCEC runs longer than this many seconds as timeouts at it "
                         "(3600 = qcanopy's limit), whatever kill time the job used")
    args = ap.parse_args()
    out = Path(args.out)
    jobs = read_jobs(args.results)
    if args.jobs:   # only the listed jobs (results/ also holds the smoke jobs, or older runs)
        listed = {l.split()[4] for jl in args.jobs for l in Path(jl).read_text(encoding="utf-8").splitlines() if l.strip()}
        jobs = {n: j for n, j in jobs.items() if n in listed}
    print("{} job outputs".format(len(jobs)))

    # Completeness: every listed job present and finished.
    for jl in args.jobs:
        lines = [l for l in Path(jl).read_text(encoding="utf-8").splitlines() if l.strip()]
        missing = [l for l in lines if l.split()[4] not in jobs or "finished" not in jobs[l.split()[4]]["job"]]
        out.mkdir(parents=True, exist_ok=True)
        dest = out / "missing-{}".format(Path(jl).name)
        dest.write_text("".join(l + "\n" for l in missing), encoding="utf-8")
        print("{}: {} of {} jobs done{}".format(jl, len(lines) - len(missing), len(lines),
                                                "; the rest are in {}".format(dest) if missing else ""))

    # Gate-scaling (and stress-test) CPU jobs hold one pair, and QCEC runs first. When its worker
    # died (out of memory) the record has no time; it is the job's check time minus qcanopy's.
    estimated = capped = 0
    for j in jobs.values():
        if j["job"]["kind"] == "structured" or j["job"]["part"] != "cpu":
            continue
        for r in j["qcec"]:
            t = qcec_time(r)
            if t is None and r.get("status") == "error" and "elapsed_s" in j["job"]:
                t = max(0.0, j["job"]["elapsed_s"] - sum(c.get("wall_s") or 0 for c in j["qcanopy"]))
                r["wall_s"], r["load_s"], r["wall_s_estimated"] = t, 0.0, True
                estimated += 1
            if args.qcec_limit and t is not None and t > args.qcec_limit:
                r["outcome_uncapped"], r["wall_s_uncapped"] = r["outcome"], t
                r["outcome"], r["wall_s"], r["load_s"] = "timeout", float(args.qcec_limit), 0.0
                capped += 1
    if estimated or capped:
        print("gate-scaling QCEC: {} times taken from the job's elapsed time, {} runs over {} s counted "
              "as timeouts".format(estimated, capped, args.qcec_limit))

    settings_path = Path(args.settings) if args.settings else (Path(args.jobs[0]).parent / "settings.json"
                                                                if args.jobs else None)
    settings = json.loads(settings_path.read_text(encoding="utf-8")) if settings_path and settings_path.exists() else {}

    # Hosts.
    hosts = collections.Counter()
    commits = collections.Counter()
    for name, j in jobs.items():
        m, h = j["job"].get("machine_ad", {}), j["job"].get("host", {})
        dev = ""
        if j["job"]["part"] == "gpu":   # nvidia-smi isn't always in the container; calibrate names the device
            dev = ((h.get("gpu") or "").split(",")[0] if "NVML" not in (h.get("gpu") or "") else "")                 or j["calibration"].get("machine", {}).get("gpu") or m.get("GPUs_DeviceName", "")
        hosts[(j["job"]["part"], m.get("CpuModel") or h.get("cpu"), dev)] += 1
        commits[j["job"].get("commit")] += 1
    lines = ["# HTC jobs: hardware", "", "| part | CPU | GPU | jobs |", "|---|---|---|---:|"]
    for (part, cpu, gpu), n in sorted(hosts.items()):
        allowed = settings.get("cpu_models") or ([settings["cpu_model"]] if settings.get("cpu_model") else [])
        flag = " ⚠ not a pinned CPU" if part == "cpu" and allowed and cpu not in allowed else ""
        lines.append("| {} | {}{} | {} | {} |".format(part, cpu, flag, gpu or "–", n))
    lines += ["", "Commits: " + ", ".join("`{}` ({} job{})".format((c or "?")[:10], n, "" if n == 1 else "s") for c, n in commits.items()), ""]
    if len(commits) > 1:
        lines.append("⚠ The jobs ran more than one build.")
    out.mkdir(parents=True, exist_ok=True)
    (out / "hosts.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    spread = ["# HTC jobs: how much the repeats vary", "",
              "Relative spread = (slowest − fastest) / median repeat, over pairs decided correctly in every "
              "repeat. \"Outcome differs\": pairs whose repeats didn't all end the same way (e.g. a "
              "timeout in one repeat).", ""]
    kinds = ["structured", "gate-scaling", "deep", "midbug", "compiled"]
    kinds += sorted({j["job"]["kind"] for j in jobs.values()} - set(kinds))
    for kind in kinds:
        kj = {n: j for n, j in jobs.items() if j["job"]["kind"] == kind}
        if not kj:
            continue
        qrecs = [r for j in kj.values() for r in j["qcec"]]
        crecs = [r for j in kj.values() for r in j["qcanopy"]]
        repeats = sorted({r.get("repeat", 0) for r in qrecs + crecs})
        timeout = next((j["job"]["timeout_s"] for j in kj.values()), 300.0)
        meta = {"kind": kind, "datasets": "htc", "configs": {}, "timeout_s": timeout,
                "htc": {"settings": settings, "jobs": len(kj),
                        "qcec_limit_s": args.qcec_limit if kind != "structured" else None,
                        "hosts": {"{} / {} / {}".format(*k): n for k, n in hosts.items() if k}}}
        names = list(dict.fromkeys(r["config"] for r in crecs))
        meta["configs"] = {n: {"args": [], "label": LABELS.get(n, n)} for n in sorted(names, key=list(LABELS).index)}

        def by_pair(recs, system_field):
            g = collections.defaultdict(list)
            seen = {}
            for r in recs:   # a resubmitted job replaces the earlier copy of the same check
                seen[(r["dataset"], r["case_id"], r[system_field], r.get("repeat", 0))] = r
            for (ds, case, sysname, _), r in seen.items():
                g[(ds, case, sysname)].append(r)
            return g

        qg, cg = by_pair(qrecs, "strategy"), by_pair(crecs, "config")
        write_jsonl(out / kind / "median" / "qcec" / "results.jsonl", [median_record(v, qcec_time) for v in qg.values()])
        write_jsonl(out / kind / "median" / "qcanopy" / "results.jsonl",
                    [median_record(v, lambda r: r.get("wall_s")) for v in cg.values()])
        (out / kind / "median" / "qcanopy" / "run.json").write_text(json.dumps(dict(meta, repeats=repeats), indent=2))
        for rep in repeats:
            d = out / kind / "rep{}".format(rep)
            write_jsonl(d / "qcec" / "results.jsonl", [r for v in qg.values() for r in v if r.get("repeat", 0) == rep])
            write_jsonl(d / "qcanopy" / "results.jsonl", [r for v in cg.values() for r in v if r.get("repeat", 0) == rep])
            (d / "qcanopy" / "run.json").write_text(json.dumps(dict(meta, repeat=rep), indent=2))

        spread += ["## {}".format(kind), "",
                   "| system | pairs with ≥ 2 repeats | outcome differs | decided in every repeat | median relative spread | 90th percentile |",
                   "|---|---:|---:|---:|---:|---:|"]
        for s in sorted({k[2] for k in qg}):
            spread.append(spread_rows({k: v for k, v in qg.items() if k[2] == s}, qcec_time, QCEC_LABELS.get(s, s)))
        for s in meta["configs"]:
            spread.append(spread_rows({k: v for k, v in cg.items() if k[2] == s}, lambda r: r.get("wall_s"), LABELS[s]))
        spread.append("")
        print("{}: {} jobs, {} QCEC and {} qcanopy records, repeats {} -> {}".format(
            kind, len(kj), len(qrecs), len(crecs), repeats, out / kind))
    (out / "spread.md").write_text("\n".join(spread) + "\n", encoding="utf-8")
    print("wrote {} and {}".format(out / "hosts.md", out / "spread.md"))


if __name__ == "__main__":
    main()
