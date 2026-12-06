# qcanopy vs MQT QCEC on CHTC's HTC system

This runs the same comparison as [`profiling/check`](../check/README.md) (the 1,134
structured pairs and the 160 gate-scaling pairs), split into HTCondor jobs, with repeats.

**Results:** [`results/20261205-htc`](results/20261205-htc/README.md), the final comparison
for the report. **Stress test** (pairs that aren't QCEC's best case, larger gate counts):
[`STRESS.md`](STRESS.md).

## What a run measures

- **QCEC and qcanopy's CPU configurations run in the same job.** All CPU jobs are pinned to one
  CPU model (AMD EPYC 7763), so every pair's QCEC and qcanopy times come from the same kind of
  machine. Each job is one *shard*:

  | kind | shard (one job) | systems in a CPU job |
  |---|---|---|
  | structured | one series (suite / family / variant), every size | QCEC default, QCEC no-ZX, qcanopy `cpu-1t`, `cpu-omp` |
  | gate-scaling | one pair | QCEC simulation checker, qcanopy `cpu-1t`, `cpu-omp` |

- **qcanopy's CPU+GPU configuration runs in GPU jobs**, on an L40 or L40S (capability 8.9),
  one series or one gate-scaling point per job. Its small checks run on the GPU node's CPU,
  which isn't pinned, so report it as its own system. A GPU job that can't use its GPU
  stops with "no usable GPU", rather than quietly recording CPU times as GPU results.
- **Both tools get the same resources.**
  - *CPUs:* 16 per job (`--cpus`). qcanopy gets them as `OMP_NUM_THREADS`, and QCEC as
    `nthreads`.
  - *Memory:* every CPU check is capped at 64 GB of address space (`--memory-gb`); the job
    requests 8 GB more for the runner. The GPU configuration can't have that cap, because
    CUDA reserves a large address space. It is bounded by the job's memory, and each
    `job.json` records the cgroup limit.
- **qcanopy is calibrated in every job**, on that machine and within the job's 16 CPUs.
  Every qcanopy check uses that profile, and the job stops if a check ever doesn't.
- **Timeouts:** the same as the local runs.
  - *Structured:* 300 s per check, and a series stops after 2 timeouts at one size, or after
    running out of memory.
  - *Gate-scaling:* 3,600 s for qcanopy. QCEC has no cooperative limit; it is killed after
    12 h (`--qcec-timeout`). Locally its slowest pair took 5.6 h.
- **Each job runs 3 times** (`--repeats`), as separate jobs that may land on different
  machines. `merge.py` reports each pair's median and how much the repeats vary.

The image (`container/qcanopy.def`) holds qcanopy, built from one commit with CUDA 12.6,
and `mqt.qcec==3.12.0`, the version of every earlier QCEC run.

## Run it

On the submit node, in `/home`:

```sh
git clone <repo> qcanopy && cd qcanopy && git checkout profile/qcanopy
python3 profiling/htc/prepare.py --staging /staging/<letter>/<netid>      # writes ~/qcanopy-htc
cd ~/qcanopy-htc
```

**1. Build the image once per commit** in an interactive build job, about 15 min:

```sh
condor_submit -i build.sub
# inside the build job (prepare.py printed the exact path):
apptainer build qcanopy.sif qcanopy.def
mv qcanopy.sif /staging/<letter>/<netid>/qcanopy-<commit>.sif
exit
```

The build runs qcanopy's test suite (CPU only; the build node has no GPU). The image name
carries the commit, so a new commit needs a new build: run `prepare.py` again, then repeat
this step.

**2. Smoke test:** 28 small jobs, a few minutes each:

```sh
condor_submit smoke-cpu.sub
condor_submit smoke-gpu.sub
condor_q                                   # wait until they're gone
python3 ~/qcanopy/profiling/htc/merge.py results --jobs jobs-smoke-cpu.txt jobs-smoke-gpu.txt --out merged-smoke
cat merged-smoke/hosts.md                  # the pinned CPU model, L40/L40S for the GPU jobs?
```

Look at a job's `logs/*.out` too. Its first line shows the machine, the threads, the memory
cap and the job's cgroup memory limit, and every check follows with its outcome and time.

**3. The full run:** 750 CPU jobs and 390 GPU jobs for 3 repeats:

```sh
condor_submit cpu.sub
condor_submit gpu.sub
```

Most jobs take minutes. The longest are the CPU jobs for 20-qubit gate-scaling pairs with
3,000–10,000 gates, where QCEC takes hours.

**4. Merge and compare:**

```sh
python3 ~/qcanopy/profiling/htc/merge.py results --jobs jobs-cpu.txt jobs-gpu.txt --out merged
```

- **Missing or failed jobs:** `merged/missing-jobs-cpu.txt` and `merged/missing-jobs-gpu.txt`
  list jobs that are missing or didn't finish. To resubmit them, point the `queue` line of
  `cpu.sub` or `gpu.sub` at that file and submit again. The new results replace the old ones
  when you merge again.
- **Comparison:** `compare` needs Python 3.10+ and matplotlib for the plots. Both are in the
  image, so run it there:

  ```sh
  SIF=/staging/<letter>/<netid>/qcanopy-<commit>.sif
  for kind in structured gate-scaling; do
    apptainer exec $SIF python3 ~/qcanopy/profiling/check/check_profile.py compare \
      merged/$kind/median/qcanopy merged/$kind/median/qcec/results.jsonl
  done
  ```

  Or copy `merged/` to your own machine and run the same command there.

**5. More QCEC configurations on the gate-scaling pairs (optional).** The CPU jobs run only
QCEC's simulation checker on the random pairs. To add its default configuration, as one more
system next to the earlier results, without a new image:

```sh
cd ~/qcanopy && git pull && cd ~/qcanopy-htc
python3 ~/qcanopy/profiling/htc/add_qcec_run.py            # --strategy default, --qcec-timeout 3600
condor_submit qcec-default-big.sub && condor_submit qcec-default-small.sub
# when they're done, merge with their job lists added:
python3 ~/qcanopy/profiling/htc/merge.py results --jobs jobs-cpu.txt jobs-gpu.txt \
    jobs-qcec-default-big.txt jobs-qcec-default-small.txt --out merged --qcec-limit 3600
```

The jobs (one per pair, QCEC only, no calibration) take this checkout's `run_shard.py` with
them and run it against the image's repo. For the structured series (one job per series, the
main run's 300 s rules), add `--kind structured`, e.g. `--kind structured --strategy simulation`.

`merge.py` writes, for each kind:

| path | contents |
|---|---|
| `merged/KIND/median/` | one record per pair and system: of the repeats with the most common outcome, the one with the median time (all repeats' times are in `repeats_wall_s`). Use this for the report. |
| `merged/KIND/rep0/` … | each repeat on its own, in the same layout |
| `merged/hosts.md` | which CPU and GPU models ran the jobs, and which commit; flags jobs that ran off the pinned CPU |
| `merged/spread.md` | per system: how much the repeats' times vary, and how many pairs ended differently in different repeats |

## Files

| file | what it is |
|---|---|
| `prepare.py` | makes the submit directory: source tarball, job lists, submit files |
| `container/qcanopy.def` | the Apptainer recipe: CUDA 12.6 devel to build, CUDA base to run |
| `run_job.sh` | the job executable: unpacks the datasets, runs `run_shard.py`, packs the results |
| `run_shard.py` | runs one shard: calibrates, then each pair under each system |
| `merge.py` | combines the jobs; completeness, hosts, repeats |
| `templates/*.sub` | the submit files `prepare.py` fills in |
| `inputs/datasets-*.tar.gz` | the pairs: the QCEC runs' own copies of `20261126-164522-structured` and `20261114-033901-gate-scaling-nolimit` |
| `add_qcec_run.py` | adds a QCEC-only run of the gate-scaling pairs (step 5) |
| `make_stress.py`, `prepare_stress.py`, `inputs/stress/` | the stress test ([`STRESS.md`](STRESS.md)) |
| `plot_overlay.py` | gate-scaling figure: QCEC default and qcanopy on shared axes, one panel per qubit count |

`profiling/qcec/qcec_profile.py` is a copy of the QCEC profiler from branch `profile/mqt-qcec`
(`cb1c4cd`). `run_shard.py` uses its worker and record format, so the QCEC records match
the earlier QCEC runs.

## Settings

`prepare.py` options:

| option | default | meaning |
|---|---|---|
| `--repeats` | 3 | runs of each job |
| `--memory-gb` | 64 | memory cap per check, both tools; jobs request this plus 8 GB |
| `--cpus` | 16 | CPUs per job, and threads for both tools |
| `--cpu-model` | `AMD EPYC 7763 64-Core Processor` | the `CpuModel` all CPU jobs run on (`condor_status -af CpuModel \| sort \| uniq -c` lists the others) |

They are recorded in `settings.json`, and `merge.py` copies them into every merged `run.json`.

**Widening the CPU pin during a run.** If the CPU jobs sit idle, the limit is usually free
memory: few machines of one model have 72 GB free at once. You can let the idle jobs run on
other models of the same microarchitecture by editing their `Requirements` (`condor_qedit`). Then
list every allowed model in `settings.json` as `"cpu_models": [...]`, so that `hosts.md`
only flags jobs that ran off that list. QCEC and qcanopy still share each job's machine, and
each job calibrates qcanopy on the machine it runs on.

What the memory cap means for qcanopy:

| | what fits |
|---|---|
| CPU, 64 GB | 3 state vectors (2 input states and a working copy) up to 30 qubits (48 GiB) |
| GPU (45 GB on an L40/L40S) | 1 state on the card up to 31 qubits (32 GiB); the job's host memory must also hold the input states |
