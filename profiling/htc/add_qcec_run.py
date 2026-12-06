#!/usr/bin/env python3
"""Add a QCEC-only run of the gate-scaling or structured pairs to an existing HTC submit directory.

    cd ~/qcanopy-htc && python3 ~/qcanopy/profiling/htc/add_qcec_run.py [--strategy default]
    condor_submit qcec-default-big.sub && condor_submit qcec-default-small.sub

    python3 ~/qcanopy/profiling/htc/add_qcec_run.py --kind structured --strategy simulation
    condor_submit qcec-simulation-structured-big.sub && condor_submit qcec-simulation-structured-small.sub

Structured: one job per series (every size), repeat 0, with the main run's rules (300 s per
check, killed at 460 s; a series stops after 2 timeouts at one size). Job names get the
strategy's tag in front (gs-s-cpu-...). Series of at most --small-qubits qubits request
--small-memory.

One job per gate-scaling pair, repeat 0, running only QCEC with the given configuration, on the
same CPU models, CPUs and memory cap as the CPU jobs, killed after --qcec-timeout (default 1 h,
qcanopy's limit). No new image: the jobs take this checkout's run_shard.py with them and run it
against the image's repo (QCANOPY_REPO), so the image's qcec_profile.py and QCEC are used.

The jobs are named gd-cpu-..., so their results land in results/ next to the earlier ones and
merge.py stacks them: pass the job lists it writes (jobs-qcec-default-*.txt) to --jobs along
with the others, and QCEC default becomes one more system in merged/gate-scaling.

Pairs of at most 20 qubits request 24 GB instead of the full cap plus 8 GB, so they start
sooner; QCEC stayed under 10 GB on every pair up to 24 qubits in a local probe.

Python 3.6+ and the standard library only.
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from prepare import manifests  # noqa: E402


def write(path, text):
    with open(str(path), "w", newline="\n") as f:
        f.write(text)


TAGS = {"default": "gd", "no_zx": "gz", "simulation": "gs"}

RUN_JOB = """#!/bin/bash
# QCEC-only job for the gate-scaling pairs (made by profiling/htc/add_qcec_run.py).
#   run_job_qcec.sh KIND PART SHARD REPEAT NAME MEMORY_GB MAX_QUBITS
set -uo pipefail
kind=$1 part=$2 shard=$3 rep=$4 name=$5 mem=$6
tar xzf "datasets-$kind.tar.gz"
QCANOPY_REPO=/opt/qcanopy /opt/venv/bin/python run_shard_new.py --kind "$kind" --part "$part" \\
    --shard "$shard" --repeat "$rep" --datasets datasets --out "$name" --memory-gb "$mem" \\
    --qcec-timeout @TIMEOUT@ --qcec-strategy @STRATEGY@ --no-qcanopy \\
    --qcanopy /opt/qcanopy/build/src/cli/qcanopy
status=$?
tar czf "$name.tar.gz" "$name"
rm -rf datasets "$name"
exit $status
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=".", help="the submit directory prepare.py made (default: here)")
    ap.add_argument("--kind", default="gate-scaling", choices=("gate-scaling", "structured"))
    ap.add_argument("--strategy", default="default", choices=sorted(TAGS))
    ap.add_argument("--qcec-timeout", type=int, help="QCEC kill time (default 3600 gate-scaling, 460 structured)")
    ap.add_argument("--small-qubits", type=int, default=20, help="pairs up to this many qubits request --small-memory")
    ap.add_argument("--small-memory", default="24GB")
    ap.add_argument("--memory-gb", type=int, help="memory cap per check (default: settings.json, 64); the big "
                                                  "jobs request this plus 8 GB")
    args = ap.parse_args()
    d = Path(args.dir)
    settings = json.loads((d / "settings.json").read_text())
    models = settings.get("cpu_models") or [settings["cpu_model"]]
    cap = args.memory_gb or settings["memory_gb"]

    timeout = args.qcec_timeout or (3600 if args.kind == "gate-scaling" else 460)
    series_q = {}
    if args.kind == "structured":   # largest qubit count per series
        for name, cfg, cases in manifests(d / "datasets-structured.tar.gz"):
            k = "/".join(str(cfg.get(x)) for x in ("suite", "family", "variant"))
            series_q[k] = max(series_q.get(k, 0), cfg.get("qubits", 0))
    big, small = [], []
    for line in (d / "jobs-cpu.txt").read_text().splitlines():
        f = line.split()
        if len(f) < 6 or f[0] != args.kind or f[3] != "0":
            continue
        if args.kind == "gate-scaling":
            f[4] = TAGS[args.strategy] + f[4][1:]          # g-cpu-... -> gd-cpu-...
            q = int(re.match(r"q(\d+)_", f[2]).group(1))
        else:
            f[4] = TAGS[args.strategy] + "-" + f[4]        # s-cpu-... -> gs-s-cpu-...
            q = series_q[f[2]]
        (small if q <= args.small_qubits else big).append(" ".join(f))
    tag = "qcec-" + args.strategy + ("-structured" if args.kind == "structured" else "")

    shutil.copy(str(HERE / "run_shard.py"), str(d / "run_shard_new.py"))
    rj = d / "run_job_qcec.sh"
    write(rj, RUN_JOB.replace("@TIMEOUT@", str(timeout)).replace("@STRATEGY@", args.strategy))
    rj.chmod(0o755)

    template = (HERE / "templates" / "cpu.sub").read_text()
    member = "member(Target.CpuModel, {{{}}})".format(", ".join('"{}"'.format(m) for m in models))
    for size, lines, mem in (("big", big, "{}GB".format(cap + 8)), ("small", small, args.small_memory)):
        jobs = "jobs-{}-{}.txt".format(tag, size)
        write(d / jobs, "".join(l + "\n" for l in lines))
        sub = template
        for k, v in {"@SIF@": settings["sif"], "@MEMORY_GB@": str(cap),
                     "@CPUS@": str(settings["cpus"]), "@REQUEST_MEMORY@": mem, "@JOBS@": jobs,
                     "@LOG@": tag}.items():
            sub = sub.replace(k, v)
        sub = sub.replace('(Target.CpuModel == "@CPU_MODEL@")', member)
        sub = sub.replace("executable      = run_job.sh", "executable      = run_job_qcec.sh")
        sub = sub.replace("transfer_input_files    = datasets-$(kind).tar.gz",
                          "transfer_input_files    = datasets-$(kind).tar.gz, run_shard_new.py")
        sub = "# QCEC {} only, {} pairs (made by profiling/htc/add_qcec_run.py).\n".format(args.strategy, args.kind) + sub
        assert "@" not in sub and "run_job_qcec.sh" in sub and "run_shard_new.py" in sub and "member(" in sub
        write(d / "{}-{}.sub".format(tag, size), sub)
        print("{}-{}.sub: {} jobs ({}), request_memory {}".format(tag, size, len(lines), jobs, mem))
    print("\ncondor_submit {0}-big.sub && condor_submit {0}-small.sub".format(tag))
    print("then merge with: --jobs jobs-cpu.txt jobs-gpu.txt jobs-rest-big.txt jobs-rest-small.txt "
          "jobs-{0}-big.txt jobs-{0}-small.txt".format(tag))


if __name__ == "__main__":
    main()
