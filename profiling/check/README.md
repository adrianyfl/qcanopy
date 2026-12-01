# `qcanopy check` on benchmark pairs

[`check_profile.py`](check_profile.py) runs `qcanopy check` over prebuilt, labeled pairs and
compares the results with an MQT QCEC run on the same pairs. The pairs come from
`profiling/benchmarks/build_pairs.py` on branch `profile/mqt-qcec`; any folder of datasets
with `manifest.jsonl` files works.

It keeps the QCEC profiler's rules so the runs are comparable:
- datasets in order of (qubits, gates, name), every configuration on each pair in turn;
- 300 s per check;
- a series stops after 2 timeouts at one size or after running out of memory;
- an 11 GB memory cap per check on the CPU.

qcanopy checks memory before doing any work and fails in milliseconds; those checks are
recorded as out of memory. The module docstring has the details.

Configuration sets (`--configs`, `CONFIG_SETS` in the script; `run.json` records the set used):

| set | configurations |
|---|---|
| `omp` (default) | `cpu-1t` = `--device cpu --threads 1`, `cpu-omp` = `--device cpu`, `gpu` = no device option; all three with `--profile` |
| `v1` | `cpu` = `--device cpu`, `default` = no options (the first run, before OpenMP and calibration) |

With `omp`, `run` first runs `qcanopy calibrate` in the same container. It keeps the profile
(`calibration.json`) and the report (`calibrate.log`) in the run folder, and passes the
profile to every check. `--profile FILE` uses an existing profile instead.

## Run

Linux with a Release build of `qcanopy` (CUDA for the GPU configuration). On Windows, use
the Docker image from [`profiling/equiv/README.md`](../equiv/README.md):

```sh
MSYS_NO_PATHCONV=1 docker run -d --name qcanopy-check --gpus all --memory 14g \
  -v "$PWD:/work" -v qcanopy-build-profiling:/work/build-profiling -w /work qcanopy-equiv-bench \
  python3 -u profiling/check/check_profile.py run --datasets generated/qcec-profile/<qcec run>/datasets
docker logs -f qcanopy-check
```

- **Output:** `generated/check-profile/<date>-structured/`, containing `run.json`,
  `results.jsonl` and, with `omp`, the calibration.
- **Interrupted run:** continue it with `run --resume <run dir>`; the check in progress is
  lost.
- **Smoke test:** `--max-qubits 8` runs the small datasets only, in about a minute.

## Compare

```sh
python3 profiling/check/check_profile.py compare <run dir> generated/qcec-profile/<qcec run>/results.jsonl
```

This writes `compare.md` to the run folder: outcomes, head-to-head runtime against QCEC and
between the qcanopy configurations, median time by size, and the largest pair decided per
series. It also writes a scatter plot per configuration if matplotlib is installed. `summary <run dir>` prints the outcome counts.

## Results

| Run | Summary |
|---|---|
| [`20261129-164818-structured`](results/20261129-164818-structured/README.md) | 1,134 MQT Bench / Feynman pairs, `cpu` and `default`, vs QCEC default and no-ZX. No wrong verdicts. Up to 28 qubits qcanopy decides 662/666 pairs (QCEC 641); it can't go beyond 28. About 40× faster than QCEC where QCEC takes ≥ 1 s; slower where QCEC's decision diagrams stay small. Each GPU run costs about 0.2 s of CUDA start-up, and the rewriter can take minutes on circuits with 10⁵ gates |
| [`20261201-160330-structured`](results/20261201-160330-structured/README.md) | The same pairs after the planner fixes, OpenMP and calibration: `cpu-1t`, `cpu-omp` and `gpu`. No wrong verdicts. Up to 28 qubits CPU+GPU decides 662/666 (QCEC 641). On checks ≥ 1 s OpenMP is 3.8× and CPU+GPU 7.3× faster than 1 thread; against QCEC, OpenMP is faster on all 42 pairs QCEC finds hard (128× median). Total 0.6 h (CPU+GPU) vs 5.3 h for QCEC default. The GPU is still probed for nothing at 10–12 qubits |
