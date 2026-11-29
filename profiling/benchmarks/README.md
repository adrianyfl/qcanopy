# Benchmark pairs

Labeled equivalence-checking pairs built from public benchmark suites, in the same layout
and QASM dialect as `qcanopy_generate`. The QCEC profiler runs them through a sweep's
`[datasets]` table, and qcanopy's own checker can read the same files.

- [`SOURCES.md`](SOURCES.md): where the circuits come from, licenses, citations, how pairs
  are labeled, and candidate sources not built yet.
- [`build_pairs.py`](build_pairs.py): the builder.
- [`suites/structured.toml`](suites/structured.toml): which families, sizes and compile
  variants to build.

## Build

The builder needs its own environment (`requirements.txt`), separate from the profiler's:
`mqt.bench` pulls a different `mqt.core` than the pinned `mqt.qcec`. With Docker:

```sh
docker run --rm -v "$PWD:/work" -w /work python:3.12 bash -c '
  pip install -q -r profiling/benchmarks/requirements.txt
  python profiling/benchmarks/build_pairs.py profiling/benchmarks/suites/structured.toml --jobs 12'
```

Output goes to `generated/benchmarks/<suite name>/` (gitignored):

```text
<dataset>/manifest.jsonl     header (config, compile settings, provenance) + one record per case
<dataset>/cases/a.qasm       the source circuit in qcanopy's gate set
<dataset>/cases/case-*.b.qasm   compiled / one gate missing / one CNOT flipped
build_log.jsonl              one line per dataset: built, skipped (and why), or error
suite.json                   the suite config, builder commit and package versions
_sources/                    downloaded source files, pinned by commit
```

Re-running skips datasets that already exist, so an interrupted build resumes. `--only
qft,ghz` builds a subset. A series stops at the first size whose A or B exceeds
`max_gates`, and the mapped variant stops at `mapped_max_qubits`.

## Profile

```sh
python profiling/qcec/qcec_profile.py run --sweep profiling/qcec/sweeps/structured.toml
python profiling/qcec/bench_chart.py generated/qcec-profile/<run>     # writes bench_chart*.html
```

`bench_chart.py` writes one chart per strategy (`bench_chart-<strategy>.html`) when the
run has several. It also prints each series' frontier: the largest size whose equivalent
pair QCEC proved equivalent within the timeout. A "probably" answer doesn't count.
