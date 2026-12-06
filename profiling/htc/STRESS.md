# Stress test: pairs that aren't QCEC's best case

The gate-scaling pairs are a circuit and a copy with one local edit, and their non-equivalent
pairs append an X at the very end. QCEC's default configuration handles them well: its
alternating checker cancels the matching gates, and an error at the end is never carried
through the rest of the circuit. This test asks how both tools do when that no longer holds,
and at larger gate counts. It runs in the existing submit directory with the existing image.

## The pairs

`make_stress.py` builds them with `qcanopy generate` (the gate-scaling settings: mixed gate set,
mixed angles, prefix fraction 0.5) and new seeds, 4 pairs per (qubits, gates) point. The inputs
are in `inputs/stress/`, one tarball per point.

| kind | qubits × gates | pairs per point | what B is |
|---|---|---|---|
| `deep` | 4–28 (step 4) × 30,000, 100,000 | 2 equivalent, 2 not | the gate-scaling construction, unchanged, at larger gate counts |
| `midbug` | 8–24 × 300–10,000, and 28 × 1,000, 10,000 | 4 not equivalent | an equivalent B with one X inserted after 10%, 30%, 50% or 70% of its gates |
| `compiled` | same as `midbug` | 2 equivalent, 2 not | A compiled by Qiskit (level 3, basis u/cx written as rz/ry/cx, no coupling map); in 2 pairs one X is inserted after 30% or 60% of B's gates |

An inserted X always makes the pair non-equivalent. The compiled B is checked against A with
full matrices up to 10 qubits when it is built. That's 232 pairs at 58 points.

## What runs

One job per pair and system, on the same CPU models and 16 CPUs as the main run, with a 1 h
limit per check for both tools:

| system | jobs | request |
|---|---|---|
| QCEC default | one per pair | 40 GB on midbug and compiled pairs of ≥ 16 qubits, else 24 GB |
| qcanopy `cpu-omp`, then `cpu-1t` | one per pair, calibrated in the job; `cpu-1t` skipped at 28 qubits | 24 GB |
| qcanopy CPU+GPU | one per point (4 pairs) | 40 GB, L40/L40S |

**Memory cap: 32 GB per check for both tools**, not the main run's 64 GB. On the midbug and
compiled pairs QCEC's memory keeps growing (6 GB after 2 minutes at 20 qubits in a local probe),
and jobs needing 72 GB wait for the few machines that have it free. qcanopy needs at most
12 GiB (3 states of 28 qubits).

## Run it

On the submit node:

```sh
cd ~/qcanopy && git pull && cd ~/qcanopy-htc
python3 ~/qcanopy/profiling/htc/prepare_stress.py
condor_submit stress-smoke.sub && condor_submit stress-smoke-gpu.sub    # 3 jobs, a few minutes
# once the smoke jobs are done and their logs/smoke-*.out end in "done":
condor_submit stress-cpu-big.sub && condor_submit stress-cpu-small.sub && condor_submit stress-gpu.sub
```

When they're done (or when time runs out; unfinished jobs are listed as missing):

```sh
python3 ~/qcanopy/profiling/htc/merge.py results --jobs jobs-stress-cpu-big.txt \
    jobs-stress-cpu-small.txt jobs-stress-gpu.txt --out merged-stress --qcec-limit 3600
tar czf merged-stress.tar.gz merged-stress logs/x* settings.json
```

Then, for each kind:

```sh
python profiling/check/check_profile.py compare merged-stress/KIND/median/qcanopy \
    merged-stress/KIND/median/qcec/results.jsonl
```

## Files

| file | what it is |
|---|---|
| `make_stress.py` | builds the pairs (needs the qcanopy binary and qiskit) |
| `prepare_stress.py` | adds the job lists, submit files and `run_job_stress.sh` to the submit directory |
| `inputs/stress/*.tar.gz` | the pairs, one tarball per point (`datasets/NAME/manifest.jsonl` + `cases/`) |
