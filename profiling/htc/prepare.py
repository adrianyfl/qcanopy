#!/usr/bin/env python3
"""Set up a submit directory for the qcanopy vs MQT QCEC runs on CHTC (see README.md).

    python3 profiling/htc/prepare.py --staging /staging/<letter>/<netid> [--out ~/qcanopy-htc]
                                     [--repeats 3] [--memory-gb 64] [--cpus 16]

Run it on the submit node, in a clone of the repository on branch profile/qcanopy with no
uncommitted changes. It writes into --out:
  qcanopy-src.tar.gz           `git archive HEAD` plus a COMMIT file, for the image build
  qcanopy.def, build.sub       the Apptainer recipe and the interactive build job
  datasets-*.tar.gz            the pairs (the QCEC runs' own copies)
  run_job.sh                   the job executable
  jobs-{cpu,gpu}.txt           one line per job: kind part shard repeat name maxq
  jobs-smoke-{cpu,gpu}.txt     a few small jobs, one repeat, to test everything first
  {cpu,gpu,smoke-cpu,smoke-gpu}.sub
  logs/, results/
The image path is --staging/qcanopy-<commit>.sif, so a new commit never reuses an old image.

Python 3.6+ and the standard library only (the submit node's python3 is enough).
"""
import argparse
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
KINDS = ("structured", "gate-scaling")
CPU_MODEL = "AMD EPYC 7763 64-Core Processor"


def git(*args):
    return subprocess.run(["git", "-C", str(REPO)] + list(args), check=True, stdout=subprocess.PIPE,
                          universal_newlines=True).stdout.strip()


def manifests(tar_path):
    """(dataset name, header config, [case ids]) for every dataset in a datasets tarball."""
    out = []
    with tarfile.open(str(tar_path)) as tf:
        for m in tf.getmembers():
            if m.name.endswith("/manifest.jsonl"):
                lines = [json.loads(l) for l in tf.extractfile(m).read().decode().splitlines() if l.strip()]
                cases = [l["case_id"] for l in lines[1:] if l.get("record_type", "case") == "case"]
                out.append((Path(m.name).parent.name, lines[0]["config"], cases))
    return sorted(out, key=lambda d: (d[1].get("qubits", 0), d[1].get("gates", 0), d[0]))


def safe(s):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", s)


def job_lines(kind, part, datasets, repeats, smoke):
    """kind part shard repeat name maxq, longest first so the long jobs start early."""
    jobs = []   # (weight, shard, maxq)
    if kind == "structured":
        series = {}
        for name, cfg, cases in datasets:
            key = "/".join(str(cfg.get(k)) for k in ("suite", "family", "variant"))
            series.setdefault(key, []).append((cfg.get("qubits", 0), len(cases)))
        if smoke:   # four series that have pairs of at most 8 qubits, cut to those sizes
            small = sorted(k for k, v in series.items() if min(q for q, _ in v) <= 8)[:4]
            jobs = [(0, k, 8) for k in small]
        else:
            jobs = [(sum(2.0 ** min(q, 30) * n for q, n in v), k, 0) for k, v in series.items()]
    else:
        for name, cfg, cases in datasets:
            q, g = cfg.get("qubits", 0), cfg.get("gates", 0)
            if smoke and (q > 8 or g > 300):
                continue
            w = 2.0 ** q * g
            if part == "cpu":
                jobs += [(w, "{}/{}".format(name, c), 0) for c in cases]
            else:
                jobs.append((w * len(cases), name, 0))
    jobs.sort(key=lambda j: -j[0])
    tag = "s" if kind == "structured" else "g"
    lines = []
    for rep in range(1 if smoke else repeats):
        for _, shard, maxq in jobs:
            name = "{}{}-{}-{}-r{}".format("smoke-" if smoke else "", tag, part, safe(shard), rep)
            lines.append("{} {} {} {} {} {}".format(kind, part, shard, rep, name, maxq))
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--staging", required=True, help="your /staging directory, e.g. /staging/b/bbadger")
    ap.add_argument("--out", default=str(Path.home() / "qcanopy-htc"), help="submit directory (in /home)")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--memory-gb", type=int, default=64, help="memory cap per check, both tools (default 64)")
    ap.add_argument("--cpus", type=int, default=16, help="CPUs per job = threads for both tools (default 16)")
    ap.add_argument("--cpu-model", default=CPU_MODEL, help="CpuModel every CPU job runs on")
    ap.add_argument("--allow-dirty", action="store_true", help="build from HEAD even with uncommitted changes")
    args = ap.parse_args()

    if git("status", "--porcelain", "--untracked-files=no") and not args.allow_dirty:
        sys.exit("the working tree has uncommitted changes; the image is built from HEAD (commit, or --allow-dirty)")
    commit = git("rev-parse", "HEAD")
    out = Path(args.out).expanduser()
    if str(out.resolve()).startswith("/staging"):
        sys.exit("--out must be under /home: CHTC jobs are submitted from /home, never from /staging")
    (out / "logs").mkdir(parents=True, exist_ok=True)
    (out / "results").mkdir(exist_ok=True)
    sif = "{}/qcanopy-{}.sif".format(args.staging.rstrip("/"), commit[:10])

    # Source for the image: git archive of HEAD plus COMMIT.
    raw = subprocess.run(["git", "-C", str(REPO), "archive", "--format=tar", "HEAD"], check=True,
                         stdout=subprocess.PIPE).stdout
    with tarfile.open(str(out / "qcanopy-src.tar.gz"), "w:gz") as dst, tarfile.open(fileobj=io.BytesIO(raw)) as src:
        for m in src.getmembers():
            if m.name.startswith("profiling/htc/inputs/") or "/results/" in m.name:
                continue   # datasets travel with the jobs; old results aren't needed in the image
            dst.addfile(m, src.extractfile(m) if m.isfile() else None)
        info = tarfile.TarInfo("COMMIT")
        data = (commit + "\n").encode()
        info.size, info.mtime = len(data), int(time.time())
        dst.addfile(info, io.BytesIO(data))

    shutil.copy(str(HERE / "container" / "qcanopy.def"), str(out / "qcanopy.def"))
    shutil.copy(str(HERE / "run_job.sh"), str(out / "run_job.sh"))
    (out / "run_job.sh").chmod(0o755)
    datasets = {}
    for kind in KINDS:
        src = HERE / "inputs" / "datasets-{}.tar.gz".format(kind)
        shutil.copy(str(src), str(out / src.name))
        datasets[kind] = manifests(src)

    counts = {}
    for smoke in (False, True):
        for part in ("cpu", "gpu"):
            lines = []
            for kind in KINDS:
                lines += job_lines(kind, part, datasets[kind], args.repeats, smoke)
            jobs = "jobs-{}{}.txt".format("smoke-" if smoke else "", part)
            (out / jobs).write_text("\n".join(lines) + "\n")
            counts[jobs] = len(lines)
            sub = (HERE / "templates" / "{}.sub".format(part)).read_text()
            for k, v in {"@SIF@": sif, "@MEMORY_GB@": str(args.memory_gb), "@CPUS@": str(args.cpus),
                         "@REQUEST_MEMORY@": "{}GB".format(args.memory_gb + 8), "@CPU_MODEL@": args.cpu_model,
                         "@JOBS@": jobs, "@LOG@": jobs[:-4]}.items():
                sub = sub.replace(k, v)
            (out / "{}{}.sub".format("smoke-" if smoke else "", part)).write_text(sub)
    (out / "build.sub").write_text((HERE / "templates" / "build.sub").read_text().replace("@SIF@", sif))
    (out / "settings.json").write_text(json.dumps({
        "commit": commit, "sif": sif, "repeats": args.repeats, "memory_gb": args.memory_gb, "cpus": args.cpus,
        "cpu_model": args.cpu_model, "jobs": counts}, indent=2))

    print("Prepared {} for commit {}".format(out, commit[:10]))
    for k, v in counts.items():
        print("  {:<22} {} jobs".format(k, v))
    print("""
Next (see profiling/htc/README.md):
  cd {out}
  condor_submit -i build.sub            # then, inside the build job:
      apptainer build qcanopy.sif qcanopy.def && mv qcanopy.sif {sif} && exit
  condor_submit smoke-cpu.sub && condor_submit smoke-gpu.sub
  python3 {repo}/profiling/htc/merge.py results --jobs jobs-smoke-cpu.txt jobs-smoke-gpu.txt --out merged-smoke
  condor_submit cpu.sub && condor_submit gpu.sub""".format(out=out, sif=sif, repo=REPO))


if __name__ == "__main__":
    main()
