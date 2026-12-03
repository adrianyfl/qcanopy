# `qcanopy check` on benchmark pairs

[`check_profile.py`](check_profile.py) runs `qcanopy check` over prebuilt, labeled pairs and
compares the results with an MQT QCEC run on the same pairs. It works with two kinds of
dataset folder from branch `profile/mqt-qcec`, and tells them apart by their manifests:

| kind | pairs | QCEC run to compare with |
|---|---|---|
| structured | `profiling/benchmarks/build_pairs.py`: MQT Bench and Feynman circuits, 3 pairs per dataset | `20261126-164522-structured` (QCEC default and no-ZX) |
| gate-scaling | random pairs from `qcanopy_generate`, one dataset per (qubits, gates) point | `20261114-033901-gate-scaling-nolimit` or `20261114-032142-gate-scaling` (simulation checker) |

It keeps the QCEC profiler's rules so the runs are comparable:
- datasets in order of (qubits, gates, name), every configuration on each pair in turn;
- 300 s per check (`--timeout`);
- structured: a series stops after 2 timeouts at one size or after running out of memory;
- gate-scaling: 2 timeouts at a (qubits, gates) point skip every point with at least as many
  qubits and gates;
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

- **Output:** `generated/check-profile/<date>-<kind>/`, containing `run.json`,
  `results.jsonl` and, with `omp`, the calibration.
- **Interrupted run:** continue it with `run --resume <run dir>`; the check in progress is
  lost.
- **Smoke test:** `--max-qubits 8` runs the small datasets only, in about a minute.
- **Same settings as another run:** `--profile <its calibration.json>` skips calibration and
  reuses that profile.

## Compare

```sh
python3 profiling/check/check_profile.py compare <run dir> generated/qcec-profile/<qcec run>/results.jsonl
```

This writes `compare.md` to the run folder: outcomes, head-to-head runtime against QCEC and
between the qcanopy configurations, then by kind:
- structured: median time by size, and the largest pair decided per series;
- gate-scaling: qubits × gates tables of median time per system and of the speed-up over QCEC.

If matplotlib is installed, it also writes a scatter plot per configuration and, for
gate-scaling, `time_vs_gates.png` (time against gate count, one line per qubit count). `summary <run dir>` prints the outcome counts.

## Results

| Run | Summary |
|---|---|
| [`20261129-164818-structured`](results/20261129-164818-structured/README.md) | 1,134 MQT Bench / Feynman pairs, `cpu` and `default`, vs QCEC default and no-ZX. No wrong verdicts. Up to 28 qubits qcanopy decides 662/666 pairs (QCEC 641); it can't go beyond 28. About 40× faster than QCEC where QCEC takes ≥ 1 s; slower where QCEC's decision diagrams stay small. Each GPU run costs about 0.2 s of CUDA start-up, and the rewriter can take minutes on circuits with 10⁵ gates |
| [`20261201-160330-structured`](results/20261201-160330-structured/README.md) | The same pairs after the planner fixes, OpenMP and calibration: `cpu-1t`, `cpu-omp` and `gpu`. No wrong verdicts. Up to 28 qubits CPU+GPU decides 662/666 (QCEC 641). On checks ≥ 1 s OpenMP is 3.8× and CPU+GPU 7.3× faster than 1 thread; against QCEC, OpenMP is faster on all 42 pairs QCEC finds hard (128× median). Total 0.6 h (CPU+GPU) vs 5.3 h for QCEC default. The GPU is still probed for nothing at 10–12 qubits |
| [`20261201-220221-gate-scaling`](results/20261201-220221-gate-scaling/README.md) | 160 random pairs (4–32 qubits × 100–10,000 gates) from QCEC's no-timeout gate-scaling run, `cpu-1t`, `cpu-omp` and `gpu` vs QCEC's simulation checker. No wrong verdicts (QCEC 2). QCEC is limited by gate count (1,000× slower from 100 to 1,000 gates at 16 qubits; out of memory at 24+ qubits from 1,000 gates); qcanopy by qubits (time near-linear in gates; memory limit at 28 qubits on the CPU, 32 on the GPU). From 12 qubits and 1,000 gates up, qcanopy is 14–15,000× faster; at 100 gates and 24–32 qubits QCEC wins. Total 0.1–0.3 h vs 31 h |
| [`20261202-191544-structured`](results/20261202-191544-structured/README.md) | The same pairs after the rewriter update (guided by default, rewriter run when the check doesn't fit in memory) and the GPU probe fix. Every outcome is the same as before, with no wrong verdicts and the same speed. The probe fix brings CPU+GPU level with OpenMP at 9–12 qubits (46 ms, was 69 ms) and to 125× faster than QCEC on its 42 hard pairs (was 94×). The rewriter proves no compiled pair, including the 29–32-qubit ones it now tries before running out of memory |
| [`20261202-221447-gate-scaling`](results/20261202-221447-gate-scaling/README.md) | The same 160 random pairs after the rewriter update. qcanopy now decides more pairs than QCEC in every configuration (137 / 138 / 149 vs 122) with no wrong verdicts: the rewriter proves the equivalent 28- and 32-qubit pairs that used to run out of memory, at 32 qubits in 0.3–1.6 s. At 28 qubits on the CPU, the phase measurement after the proof takes up to 27 min (CPU totals 2.2 h and 1.0 h). In 45 of the 55 checks still out of memory the rewriter left ≤ 10 gates; checking those on only the qubits they touch would decide them. The guided rewriter misses 8 S → T·T proofs the original prover found |
