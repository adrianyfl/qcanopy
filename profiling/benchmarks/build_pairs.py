#!/usr/bin/env python3
"""Build labeled circuit-pair datasets from public benchmark suites.

Every dataset is one (suite, family, size, variant) point. It holds one reference
circuit A and several B circuits, one per case:

  compiled      B = A compiled by Qiskit (equivalent by construction)
  missing_gate  B = compiled with one random non-identity gate deleted (non-equivalent)
  flipped_cx    B = compiled with one random CX's control and target swapped (non-equivalent)

Deleting or replacing a single gate g changes the unitary unless g is a multiple of the
identity, so both mutations are non-equivalent to the compiled circuit, hence to A.
The equivalence of the compiled circuit rests on Qiskit; every written file is checked
against a dense unitary up to ``verify_max_qubits``, and by random-state simulation up to
``statevector_max_qubits``.

Qiskit's level 3 is not exact by default: RemoveIdentityEquivalent deletes gates it deems
close to identity, and TwoQubitPeepholeOptimization may pick a cheaper, approximate
two-qubit synthesis. On QFT-like circuits (rotations down to pi/2^n) that left B about
3e-10 away from A in fidelity, which a strict checker rightly calls non-equivalent. Both
passes are disabled (``EXACT_DISABLED_PASSES``), and the manifest records it.

Variants:
  opt     Qiskit optimization_level 3 to the IBM basis {rz, sx, x, cx}, no routing.
  mapped  The same, routed onto a line of n qubits with a trivial initial layout.
In both, any output permutation Qiskit leaves (routing, ElidePermutations) is undone with
SWAPs at the end, so A and B act on the same n qubits in the same order.

Output follows the generator's layout and dialect so the QCEC profiler (and qcanopy's
own checker) read it unchanged: <out>/<dataset>/manifest.jsonl + cases/*.qasm, in
OpenQASM 3 restricted to qcanopy's gate set (id h x y z s sdg t tdg rx ry rz p U cx cz swap,
sx/sxdg written as rx(+-pi/2) with a gphase correction).

usage: build_pairs.py SUITE_TOML [--out DIR] [--jobs N] [--only FAMILY,...]
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import importlib.metadata as md
import json
import math
import random
import re
import shutil
import subprocess
import sys
import time
import tomllib
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.quantum_info import Operator
from qiskit.transpiler import CouplingMap

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]

# qcanopy's IR gate set (include/qcanopy/ir.hpp), as Qiskit basis names.
QCANOPY_BASIS = ["id", "h", "x", "y", "z", "s", "sdg", "t", "tdg", "sx", "sxdg",
                 "rx", "ry", "rz", "p", "u", "cx", "cz", "swap"]
IBM_BASIS = ["rz", "sx", "x", "cx"]
# Level-3 passes that approximate (see the module docstring); turned off so B is exact.
EXACT_DISABLED_PASSES = ("RemoveIdentityEquivalent", "TwoQubitPeepholeOptimization")
# A compiled B must match A on random states to this infidelity (exact compiles give ~1e-15).
STATEVECTOR_TOL = 1e-11
NONUNITARY = {"measure", "reset", "if_else", "while_loop", "for_loop", "switch_case", "delay"}


# --------------------------------------------------------------------------- circuits
def unitary_part(qc: QuantumCircuit) -> QuantumCircuit:
    """Strip final measurements and barriers; reject anything else non-unitary."""
    qc = qc.copy()
    qc.remove_final_measurements(inplace=True)
    out = qc.copy_empty_like()
    for inst in qc.data:
        name = inst.operation.name
        if name == "barrier":
            continue
        if name in NONUNITARY:
            raise ValueError(f"non-unitary operation {name!r}")
        out.append(inst)
    # Drop classical registers (none should be used now).
    clean = QuantumCircuit(out.num_qubits, global_phase=out.global_phase)
    for inst in out.data:
        clean.append(inst.operation, [out.find_bit(q).index for q in inst.qubits])
    return clean


def undo_output_permutation(tqc: QuantumCircuit, n: int) -> QuantumCircuit:
    """Append SWAPs so virtual qubit i ends on wire i (initial layout must be trivial)."""
    out = QuantumCircuit(n, global_phase=tqc.global_phase)
    for inst in tqc.data:
        out.append(inst.operation, [tqc.find_bit(q).index for q in inst.qubits])
    if tqc.layout is None:
        return out
    init = tqc.layout.initial_index_layout()
    if init[:n] != list(range(n)):
        raise RuntimeError(f"non-trivial initial layout {init[:n]}")
    final = tqc.layout.final_index_layout()  # final[v] = wire holding virtual v at the end
    pos = list(final)
    at = {p: v for v, p in enumerate(pos)}
    for t in range(n):
        v = at[t]
        if v == t:
            continue
        p = pos[t]          # where virtual t currently is
        out.swap(t, p)
        at[t], at[p] = t, v
        pos[t], pos[v] = t, p
    return out


def to_qcanopy_gates(qc: QuantumCircuit) -> QuantumCircuit:
    """Translate to qcanopy's gate set without optimizing (keeps the source structure)."""
    t = transpile(qc, basis_gates=QCANOPY_BASIS, optimization_level=0)
    return undo_output_permutation(t, qc.num_qubits)


def compile_b(qc: QuantumCircuit, variant: str, seed: int) -> QuantumCircuit:
    n = qc.num_qubits
    kw: dict[str, Any] = dict(basis_gates=IBM_BASIS, optimization_level=3, seed_transpiler=seed)
    if variant == "mapped":
        kw.update(coupling_map=CouplingMap.from_line(n), initial_layout=list(range(n)))
    elif variant != "opt":
        raise ValueError(f"unknown variant {variant!r}")
    import qiskit.transpiler.passes as passes
    saved = {}
    for name in EXACT_DISABLED_PASSES:
        cls = getattr(passes, name, None)
        if cls is not None:
            saved[cls] = cls.run
            cls.run = lambda self, dag: dag
    try:
        tqc = transpile(qc, **kw)
    finally:
        for cls, run in saved.items():
            cls.run = run
    return undo_output_permutation(tqc, n)


def random_state_infidelity(a: QuantumCircuit, b: QuantumCircuit, seed: int) -> float:
    """1 - |<A psi|B psi>| for a seeded random state: about 1e-15 when B equals A.

    Normalized by both norms: over 1e5+ simulated gates the vectors' norms drift by ~1e-11,
    which would otherwise read as infidelity.
    """
    from qiskit.quantum_info import random_statevector
    psi = random_statevector(2 ** a.num_qubits, seed=seed)
    va, vb = psi.evolve(a).data, psi.evolve(b).data
    return float(1 - abs(np.vdot(va, vb)) / (np.linalg.norm(va) * np.linalg.norm(vb)))


def is_identity_up_to_phase(op) -> bool:
    m = Operator(op).data
    return bool(np.allclose(m, m[0, 0] * np.eye(m.shape[0]), atol=1e-10))


def mutate(b: QuantumCircuit, kind: str, rng: random.Random) -> tuple[QuantumCircuit, dict]:
    data = list(b.data)
    if kind == "missing_gate":
        idx = [i for i, inst in enumerate(data) if not is_identity_up_to_phase(inst.operation)]
    elif kind == "flipped_cx":
        idx = [i for i, inst in enumerate(data) if inst.operation.name == "cx"]
    else:
        raise ValueError(kind)
    if not idx:
        raise ValueError(f"no gate eligible for {kind}")
    i = rng.choice(idx)
    inst = data[i]
    qs = [b.find_bit(q).index for q in inst.qubits]
    out = QuantumCircuit(b.num_qubits, global_phase=b.global_phase)
    for j, other in enumerate(data):
        if j == i:
            if kind == "flipped_cx":
                out.cx(qs[1], qs[0])
            continue
        out.append(other.operation, [b.find_bit(q).index for q in other.qubits])
    detail = {"index": i, "of": len(data), "gate": inst.operation.name, "qubits": qs,
              "params": [float(p) for p in inst.operation.params]}
    return out, detail


# --------------------------------------------------------------------------- QASM I/O
def fmt(x: float) -> str:
    return repr(float(x))


def write_qasm(qc: QuantumCircuit, path: Path) -> int:
    """Write in the generator's dialect; returns the gate count written."""
    phase = float(qc.global_phase)
    lines = []
    for inst in qc.data:
        op, name = inst.operation, inst.operation.name
        qs = [qc.find_bit(q).index for q in inst.qubits]
        args = ",".join(f"q[{q}]" for q in qs)
        if name == "id":
            continue
        if name == "sx":
            lines.append(f"rx({fmt(math.pi / 2)}) {args};"); phase += math.pi / 4
        elif name == "sxdg":
            lines.append(f"rx({fmt(-math.pi / 2)}) {args};"); phase -= math.pi / 4
        elif name == "u":
            lines.append(f"U({','.join(fmt(p) for p in op.params)}) {args};")
        elif name in ("rx", "ry", "rz", "p"):
            lines.append(f"{name}({fmt(op.params[0])}) {args};")
        elif name in ("h", "x", "y", "z", "s", "sdg", "t", "tdg", "cx", "cz", "swap"):
            lines.append(f"{name} {args};")
        else:
            raise ValueError(f"gate {name!r} is outside qcanopy's gate set")
    phase = math.remainder(phase, 2 * math.pi)
    head = f'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[{qc.num_qubits}] q;\ngphase({fmt(phase)});\n'
    path.write_text(head + "\n".join(lines) + ("\n" if lines else ""))
    return len(lines)


def read_qasm3(path: Path) -> QuantumCircuit:
    from qiskit import qasm3
    return qasm3.loads(path.read_text())


# --------------------------------------------------------------------------- sources
def mqtbench_circuit(family: str, size: int, options: dict) -> tuple[QuantumCircuit, dict]:
    from mqt.bench import BenchmarkLevel, get_benchmark
    qc = get_benchmark(family, BenchmarkLevel.INDEP, size, **options)
    src = {"suite": "mqtbench", "package": f"mqt.bench=={md.version('mqt.bench')}",
           "call": f"get_benchmark({family!r}, BenchmarkLevel.INDEP, {size}"
                   + "".join(f", {k}={v!r}" for k, v in options.items()) + ")",
           "url": "https://github.com/munich-quantum-toolkit/bench", "license": "MIT",
           "citation": "Quetschlich, Burgholzer, Wille. MQT Bench: Benchmarking Software and Design "
                       "Automation Tools for Quantum Computing. Quantum 7, 1062 (2023)."}
    return qc, src


def feynman_fetch(cfg: dict, cache: Path) -> list[tuple[str, Path, str]]:
    """Download the pinned Feynman QASM files once; returns (name, path, url)."""
    commit = cfg["commit"]
    d = cache / "feynman" / commit
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for name in cfg["files"]:
        url = f"https://raw.githubusercontent.com/meamy/feynman/{commit}/benchmarks/qasm/" \
              + urllib.request.quote(name) + ".qasm"
        p = d / (name + ".qasm")
        if not p.exists():
            with urllib.request.urlopen(url, timeout=60) as r:
                p.write_bytes(r.read())
        out.append((name, p, url))
    return out


def feynman_family(name: str) -> str:
    """Replace the last number: 'gf2^16_mult' -> 'gf2^n_mult', 'tof_10' -> 'tof_n', 'hwb12' -> 'hwbn'."""
    return re.sub(r"\d+(?=\D*$)", "n", name)


# --------------------------------------------------------------------------- build
def build_point(job: dict) -> list[dict]:
    """Build every size of one (suite, family, variant) series, smallest first.

    Stops the series at the first size whose circuits exceed the gate caps.
    Runs in a worker process; returns one log record per size.
    """
    cfg, out_root = job["cfg"], Path(job["out"])
    logs = []
    for item in job["items"]:
        t0 = time.perf_counter()
        name = f"{item['suite']}_{item['family_slug']}_n{item['size']}_{job['variant']}"
        ds = out_root / name
        log = {"dataset": name, "suite": item["suite"], "family": item["family"],
               "size": item["size"], "variant": job["variant"]}
        if (ds / "manifest.jsonl").exists():
            logs.append({**log, "status": "exists"}); continue
        try:
            if item["suite"] == "mqtbench":
                try:
                    raw, src = mqtbench_circuit(item["family"], item["size"], item.get("options", {}))
                except ValueError as e:  # size not valid for this family; try the next one
                    logs.append({**log, "status": "invalid_size", "reason": str(e)[:200]}); continue
            else:
                raw = QuantumCircuit.from_qasm_file(item["path"])
                src = {**item["source"]}
            if raw.num_qubits > cfg.get("max_qubits", 1 << 30):
                logs.append({**log, "status": "skipped", "reason": f"{raw.num_qubits} qubits > max_qubits"})
                break
            if job["variant"] == "mapped" and raw.num_qubits > cfg["mapped_max_qubits"]:
                logs.append({**log, "status": "skipped", "reason": "mapped_max_qubits"}); break
            src["sha256"] = item.get("sha256") or hashlib.sha256(str(raw.data).encode()).hexdigest()
            u = unitary_part(raw)
            a = to_qcanopy_gates(u)
            if a.size() > cfg["max_gates"]:
                logs.append({**log, "status": "skipped", "reason": f"A has {a.size()} gates > max_gates"}); break
            b = compile_b(u, job["variant"], cfg["seed"])
            if b.size() > cfg["max_gates"]:
                logs.append({**log, "status": "skipped", "reason": f"B has {b.size()} gates > max_gates"}); break
            n = a.num_qubits
            rng = random.Random(f"{cfg['seed']}/{name}")
            tmp = ds.with_name(ds.name + ".tmp")
            shutil.rmtree(tmp, ignore_errors=True)
            (tmp / "cases").mkdir(parents=True)
            ga = write_qasm(a, tmp / "cases" / "a.qasm")
            verify = n <= cfg["verify_max_qubits"]
            sv_check = not verify and n <= cfg.get("statevector_max_qubits", 0)
            a_read = read_qasm3(tmp / "cases" / "a.qasm") if sv_check else None
            if verify:
                ref = Operator(u)
                # Exact, phase-sensitive check that the written A is the source circuit.
                if not np.allclose(Operator(read_qasm3(tmp / "cases" / "a.qasm")).data, ref.data, atol=1e-8):
                    raise RuntimeError("written A does not match the source circuit")
            cases = []
            plan = [("compiled", "equivalent")] + [(m, "non_equivalent") for m in cfg["mutations"]]
            for i, (kind, rel) in enumerate(plan):
                detail: dict = {}
                bb = b if kind == "compiled" else None
                if bb is None:
                    try:
                        bb, detail = mutate(b, kind, rng)
                    except ValueError as e:
                        log.setdefault("notes", []).append(f"{kind}: {e}"); continue
                fname = f"cases/case-{i:06d}.b.qasm"
                gb = write_qasm(bb, tmp / fname)
                ver = {"status": "by_construction", "method": None}
                if verify:
                    ok = Operator(read_qasm3(tmp / fname)).equiv(ref, atol=1e-8)
                    if ok != (rel == "equivalent"):
                        raise RuntimeError(f"{kind}: dense check says equivalent={ok}, label {rel}")
                    ver = {"status": "verified", "method": "dense_unitary_up_to_global_phase"}
                elif sv_check:
                    inf = random_state_infidelity(a_read, read_qasm3(tmp / fname), cfg["seed"])
                    if rel == "equivalent" and inf > STATEVECTOR_TOL:
                        raise RuntimeError(f"{kind}: random-state infidelity {inf:.3g} > {STATEVECTOR_TOL}")
                    ver = {"status": "by_construction", "method": "random_state_overlap",
                           "infidelity": inf}
                cases.append({"record_type": "case", "schema_version": 1, "case_id": f"case-{i:06d}",
                              "expected_relation": rel,
                              "transform": {"kind": kind, **({"detail": detail} if detail else {})},
                              "gates": {"a": ga, "b": gb}, "verification": ver,
                              "files": {"a": "cases/a.qasm", "b": fname}})
            header = {"record_type": "header", "schema_version": 1, "source": "benchmark-pairs",
                      "builder": "profiling/benchmarks/build_pairs.py", "builder_commit": job["commit"],
                      "format": "qasm", "dialect": "OpenQASM 3.0 + stdgates.inc (qcanopy gate set)",
                      "versions": job["versions"],
                      "config": {"suite": item["suite"], "family": item["family"], "size": item["size"],
                                 "variant": job["variant"], "qubits": n, "gates": ga, "pairs": len(cases)},
                      "compile": {"variant": job["variant"], "basis": IBM_BASIS, "optimization_level": 3,
                                  "seed_transpiler": cfg["seed"],
                                  "disabled_passes": list(EXACT_DISABLED_PASSES),
                                  "coupling": "line" if job["variant"] == "mapped" else None,
                                  "b_gates": b.size(),
                                  "b_two_qubit": sum(1 for x in b.data if x.operation.num_qubits == 2)},
                      "provenance": src}
            with (tmp / "manifest.jsonl").open("w") as f:
                for rec in [header, *cases]:
                    f.write(json.dumps(rec) + "\n")
            shutil.rmtree(ds, ignore_errors=True)
            for attempt in range(10):  # Windows bind mounts can briefly lock a fresh directory
                try:
                    tmp.rename(ds)
                    break
                except PermissionError:
                    if attempt == 9:
                        raise
                    time.sleep(0.5 * (attempt + 1))
            logs.append({**log, "status": "built", "qubits": n, "a_gates": ga, "b_gates": b.size(),
                         "cases": len(cases), "verified": verify, "statevector_checked": sv_check, "seconds": round(time.perf_counter() - t0, 2)})
        except Exception as e:  # noqa: BLE001 - record and move on to the next series
            logs.append({**log, "status": "error", "error": f"{type(e).__name__}: {e}"[:300]})
            break
    return logs


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("suite_toml", type=Path)
    ap.add_argument("--out", type=Path, default=None, help="default: generated/benchmarks/<name>")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--only", default="", help="comma-separated family names to build")
    args = ap.parse_args()

    cfg = tomllib.loads(args.suite_toml.read_text())
    out = args.out or REPO / "generated" / "benchmarks" / cfg["name"]
    out.mkdir(parents=True, exist_ok=True)
    only = {s for s in args.only.split(",") if s}
    commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"],
                            capture_output=True, text=True).stdout.strip() or None
    versions = {p: md.version(p) for p in ("qiskit", "mqt.bench") if _installed(p)}

    series: list[dict] = []
    if "mqtbench" in cfg:
        mb = cfg["mqtbench"]
        for fam in mb["families"]:
            if only and fam not in only:
                continue
            sizes = mb.get("sizes_override", {}).get(fam, mb["sizes"])
            opts = mb.get("options", {}).get(fam, {})
            series.append({"family": fam, "items": [
                {"suite": "mqtbench", "family": fam, "family_slug": fam, "size": s, "options": opts}
                for s in sizes]})
    if "feynman" in cfg:
        fy = cfg["feynman"]
        groups: dict[str, list] = {}
        for name, path, url in feynman_fetch(fy, out / "_sources"):
            fam = feynman_family(name)
            if only and fam not in only and name not in only:
                continue
            nq = sum(int(m) for m in re.findall(r"^\s*qreg\s+\w+\[(\d+)\]", path.read_text(), re.M))
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            groups.setdefault(fam, []).append({
                "suite": "feynman", "family": fam,
                "family_slug": re.sub(r"[^A-Za-z0-9]+", "", fam.replace("^", "")),
                "size": nq, "path": str(path), "sha256": sha,
                "source": {"suite": "feynman", "file": f"benchmarks/qasm/{name}.qasm", "name": name,
                           "url": url, "commit": fy["commit"], "license": "BSD-3-Clause",
                           "citation": "M. Amy. Formal Methods in Quantum Circuit Design. PhD thesis, "
                                       "University of Waterloo (2019). Circuits from Amy, Maslov, Mosca "
                                       "(2014) and Nam, Ross, Su, Childs, Maslov (2018)."}})
        for fam, items in groups.items():
            items.sort(key=lambda it: it["size"])
            # Several files of one family can share a qubit count; keep names distinct.
            for it in items:
                it["family_slug"] = re.sub(r"[^A-Za-z0-9]+", "", it["source"]["name"].replace("^", "e"))
            series.append({"family": fam, "items": items})

    jobs = [{"cfg": cfg, "out": str(out), "variant": v, "items": s["items"], "commit": commit,
             "versions": versions} for s in series for v in cfg["variants"]]
    print(f"[build] {len(jobs)} series -> {out}", flush=True)
    log_path = out / "build_log.jsonl"
    t0 = time.perf_counter()
    with log_path.open("a") as logf, cf.ProcessPoolExecutor(args.jobs) as pool:
        futs = {pool.submit(build_point, j): j for j in jobs}
        for fut in cf.as_completed(futs):
            j = futs[fut]
            try:
                logs = fut.result()
            except Exception as e:  # noqa: BLE001
                logs = [{"family": j["items"][0]["family"], "variant": j["variant"], "status": "error",
                         "error": f"worker crashed: {e}"}]
            for rec in logs:
                logf.write(json.dumps(rec) + "\n"); logf.flush()
                extra = rec.get("reason") or rec.get("error") or \
                    (f"{rec.get('qubits')}q A={rec.get('a_gates')} B={rec.get('b_gates')} "
                     f"{'verified' if rec.get('verified') else ''} {rec.get('seconds')}s" if rec["status"] == "built" else "")
                print(f"[build] {rec.get('dataset', rec.get('family'))}: {rec['status']} {extra}", flush=True)
    (out / "suite.json").write_text(json.dumps({"suite_toml": str(args.suite_toml), "config": cfg,
                                                "builder_commit": commit, "versions": versions}, indent=2))
    print(f"[build] done in {time.perf_counter() - t0:.0f}s; log: {log_path}")


def _installed(p: str) -> bool:
    try:
        md.version(p)
        return True
    except md.PackageNotFoundError:
        return False


if __name__ == "__main__":
    main()
