#!/usr/bin/env python3
"""Add the stress test (STRESS.md) to an existing HTC submit directory.

    cd ~/qcanopy-htc && python3 ~/qcanopy/profiling/htc/prepare_stress.py
    condor_submit stress-smoke.sub                 # 3 small jobs, a few minutes
    condor_submit stress-cpu-big.sub && condor_submit stress-cpu-small.sub && condor_submit stress-gpu.sub

No new image. The jobs take this checkout's run_shard.py with them (as run_shard_new.py) and
run it against the image's qcanopy, QCEC and profilers, like add_qcec_run.py.

One job per pair and system, so no job holds more than one 1 h check per system:
  qcec   QCEC's default configuration, killed at 1 h
  cpu    qcanopy cpu-omp, then cpu-1t (cpu-1t is skipped at 28 qubits, where it took 21-30 min
         per pair at 3,000-10,000 gates and would time out here), calibrated in the job
  gpu    qcanopy's CPU+GPU configuration, one job per point (its 4 pairs)
All CPU jobs run on the CPU models in settings.json with the same 16 CPUs as the main run, and
the same 1 h limit per check. The memory cap per check is 32 GB for both tools (--memory-gb;
the main run had 64 GB): on the midbug and compiled pairs QCEC's decision diagrams keep growing
(6 GB after 2 min at 20 qubits in a local probe), and jobs that need 72 GB wait for the few
machines with that much free. qcanopy needs at most 12 GiB (3 states of 28 qubits).
Requests: QCEC on midbug and compiled pairs of 16 or more qubits, and the GPU jobs, 40 GB;
everything else 24 GB.

Python 3.6+ and the standard library only.
"""
import argparse
import json
import re
import shutil
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
INPUTS = HERE / "inputs" / "stress"
TAGS = {"deep": "xd", "midbug": "xm", "compiled": "xc"}

RUN_JOB = """#!/bin/bash
# Stress-test job (made by profiling/htc/prepare_stress.py).
#   run_job_stress.sh KIND PART SHARD REPEAT NAME MEMORY_GB SYSTEM POINT
set -uo pipefail
kind=$1 part=$2 shard=$3 rep=$4 name=$5 mem=$6 system=$7 point=$8
tar xzf "$point.tar.gz"
case "$system" in
  qcec)   extra=(--qcec-strategy default --no-qcanopy --qcec-timeout 3600) ;;
  cpu)    extra=(--no-qcec --configs cpu-omp,cpu-1t) ;;
  cpu-omp) extra=(--no-qcec --configs cpu-omp) ;;
  gpu)    extra=() ;;
esac
QCANOPY_REPO=/opt/qcanopy /opt/venv/bin/python run_shard_new.py --kind "$kind" --part "$part" \\
    --shard "$shard" --repeat "$rep" --datasets datasets --out "$name" --memory-gb "$mem" \\
    --qcanopy /opt/qcanopy/build/src/cli/qcanopy "${extra[@]}"
status=$?
tar czf "$name.tar.gz" "$name"
rm -rf datasets "$name"
exit $status
"""


def write(path, text):
    with open(str(path), "w", newline="\n") as f:
        f.write(text)


def safe(s):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", s)


def points():
    """(kind, point name, qubits, gates, [case ids]) for every input tarball."""
    out = []
    for p in sorted(INPUTS.glob("*.tar.gz")):
        with tarfile.open(str(p)) as tf:
            m = next(m for m in tf.getmembers() if m.name.endswith("/manifest.jsonl"))
            lines = [json.loads(l) for l in tf.extractfile(m).read().decode().splitlines() if l.strip()]
        cfg = lines[0]["config"]
        cases = [l["case_id"] for l in lines[1:] if l.get("record_type") == "case"]
        out.append((cfg["stress_kind"], p.name[:-7], cfg["qubits"], cfg["gates"], cases))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=".", help="the submit directory prepare.py made (default: here)")
    ap.add_argument("--memory-gb", type=int, default=32, help="memory cap per check, both tools (default 32)")
    args = ap.parse_args()
    d = Path(args.dir)
    settings = json.loads((d / "settings.json").read_text())
    models = settings.get("cpu_models") or [settings["cpu_model"]]
    mem_cap = args.memory_gb
    pts = points()
    if not pts:
        raise SystemExit("no inputs in {}".format(INPUTS))

    (d / "stress-inputs").mkdir(exist_ok=True)
    for kind, name, q, g, cases in pts:
        shutil.copy(str(INPUTS / (name + ".tar.gz")), str(d / "stress-inputs" / (name + ".tar.gz")))
    shutil.copy(str(HERE / "run_shard.py"), str(d / "run_shard_new.py"))
    write(d / "run_job_stress.sh", RUN_JOB)
    (d / "run_job_stress.sh").chmod(0o755)

    big_mem, small_mem = "{}GB".format(mem_cap + 8), "24GB"
    assert mem_cap + 8 >= 24
    groups = {   # submit file -> (part, request_memory, [(weight, job line)])
        "stress-cpu-big": ("cpu", big_mem, []), "stress-cpu-small": ("cpu", small_mem, []),
        "stress-gpu": ("gpu", big_mem, []),
        "stress-smoke": ("cpu", small_mem, []), "stress-smoke-gpu": ("gpu", big_mem, []),
    }
    line = "{kind} {part} {shard} 0 {pre}{tag}-{system}-{safe}-r0 0 {system} {point}".format
    for kind, name, q, g, cases in pts:
        w = 2.0 ** q * g
        for c in cases:
            shard = "{}/{}".format(name, c)
            big = kind in ("midbug", "compiled") and q >= 16
            groups["stress-cpu-big" if big else "stress-cpu-small"][2].append((w, line(
                kind=kind, part="cpu", shard=shard, pre="", tag=TAGS[kind], system="qcec", safe=safe(shard), point=name)))
            groups["stress-cpu-small"][2].append((w, line(
                kind=kind, part="cpu", shard=shard, pre="", tag=TAGS[kind], system="cpu-omp" if q >= 28 else "cpu",
                safe=safe(shard), point=name)))
        groups["stress-gpu"][2].append((w, line(
            kind=kind, part="gpu", shard=name, pre="", tag=TAGS[kind], system="gpu", safe=safe(name), point=name)))
    # Smoke: each system once, on the last pair (non-equivalent) of the smallest compiled point.
    kind, name, q, g, cases = min((p for p in pts if p[0] == "compiled"), key=lambda p: (p[2], p[3]))
    shard = "{}/{}".format(name, cases[-1])
    for system in ("qcec", "cpu"):
        groups["stress-smoke"][2].append((0, line(kind=kind, part="cpu", shard=shard, pre="smoke-", tag=TAGS[kind],
                                                  system=system, safe=safe(shard), point=name)))
    groups["stress-smoke-gpu"][2].append((0, line(kind=kind, part="gpu", shard=name, pre="smoke-", tag=TAGS[kind],
                                                  system="gpu", safe=safe(name), point=name)))

    member = "member(Target.CpuModel, {{{}}})".format(", ".join('"{}"'.format(m) for m in models))
    for sub_name, (part, mem, jobs) in groups.items():
        jobs.sort(key=lambda j: -j[0])   # longest first
        jl = "jobs-{}.txt".format(sub_name)
        write(d / jl, "".join(l + "\n" for _, l in jobs))
        sub = (HERE / "templates" / "{}.sub".format(part)).read_text()
        for k, v in {"@SIF@": settings["sif"], "@MEMORY_GB@": str(mem_cap), "@CPUS@": str(settings["cpus"]),
                     "@REQUEST_MEMORY@": mem, "@JOBS@": jl, "@LOG@": sub_name}.items():
            sub = sub.replace(k, v)
        sub = sub.replace('(Target.CpuModel == "@CPU_MODEL@")', member)
        sub = sub.replace("executable      = run_job.sh", "executable      = run_job_stress.sh")
        sub = sub.replace("$(name) {} $(maxq)".format(mem_cap), "$(name) {} $(system) $(point)".format(mem_cap))
        sub = sub.replace("transfer_input_files    = datasets-$(kind).tar.gz",
                          "transfer_input_files    = stress-inputs/$(point).tar.gz, run_shard_new.py")
        sub = sub.replace("queue kind, part, shard, repeat, name, maxq from",
                          "queue kind, part, shard, repeat, name, maxq, system, point from")
        sub = "\n".join(l for l in sub.splitlines() if not l.startswith("# Every job runs on the same CPU model"))
        sub = "# Stress test (made by profiling/htc/prepare_stress.py); one system per job.\n" + sub + "\n"
        assert "@" not in sub and "run_job_stress.sh" in sub and "$(system) $(point)" in sub \
            and "stress-inputs/$(point)" in sub and "system, point from" in sub
        write(d / "{}.sub".format(sub_name), sub)
        print("{:<22} {:>4} jobs  request_memory {}".format(sub_name + ".sub", len(jobs), mem))
    print("""
condor_submit stress-smoke.sub && condor_submit stress-smoke-gpu.sub     # optional, a few minutes
condor_submit stress-cpu-big.sub && condor_submit stress-cpu-small.sub && condor_submit stress-gpu.sub
then: python3 ~/qcanopy/profiling/htc/merge.py results --jobs jobs-stress-cpu-big.txt jobs-stress-cpu-small.txt \\
          jobs-stress-gpu.txt --out merged-stress --qcec-limit 3600""")


if __name__ == "__main__":
    main()
