#!/usr/bin/env python3
"""Build the stress-test pairs for the HTC comparison (profiling/htc/STRESS.md).

    python3 make_stress.py --qcanopy BUILD/src/cli/qcanopy --out DIR [--only deep,midbug,compiled]

Three kinds of pairs, 4 per (qubits, gates) point, all from `qcanopy generate` (mixed gate set,
mixed angles, prefix fraction 0.5: the gate-scaling settings) with new seeds:

  deep      the gate-scaling pairs, unchanged, at 30,000 and 100,000 gates (4-28 qubits).
            2 equivalent, 2 non-equivalent.
  midbug    non-equivalent pairs whose bug sits inside the circuit. The generator's own
            non-equivalent pairs append an X at the very end, where nothing follows it. Here B
            is an equivalent B with one X inserted after 10%, 30%, 50% or 70% of its gates.
            4 non-equivalent.
  compiled  B is A compiled by Qiskit (transpile, optimization level 3, basis u/cx, no coupling
            map; each u written as rz ry rz, gates qcanopy reads): every run of 1-qubit gates
            and every 2-qubit block is resynthesised, so B shares almost no gates with A. Two pairs are equivalent; in the other two, one X is inserted into
            B after 30% or 60% of its gates.

An X inserted at any point makes the pair non-equivalent: if B = R X L, where R L (B without
the X) is equivalent to A, then B equivalent to A would need R X L = R L up to phase, so X = I
up to phase. Qiskit's compiled B drops A's global phase; both tools count
"equivalent up to global phase" as equivalent.

Each point is one dataset directory (DIR/KIND/NAME/manifest.jsonl + cases/), in the format
check_profile.py and qcec_profile.py read, and is packed as DIR/inputs/NAME.tar.gz
(datasets/NAME/...) for the jobs. Needs qiskit for `compiled`.
"""
import argparse
import json
import random
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

GRIDS = {
    "deep": [(q, g) for q in (4, 8, 12, 16, 20, 24, 28) for g in (30000, 100000)],
    "midbug": [(q, g) for q in (8, 12, 16, 20, 24) for g in (300, 1000, 3000, 10000)] + [(28, 1000), (28, 10000)],
}
GRIDS["compiled"] = list(GRIDS["midbug"])
MIDBUG_AT = (0.1, 0.3, 0.5, 0.7)
COMPILED_BUG_AT = (None, None, 0.3, 0.6)   # None: equivalent
GATE = re.compile(r"^\s*(?!OPENQASM|include|qubit|qreg|creg|bit|gphase|barrier|measure)[a-z]")


def generate(binary, q, g, eq_fraction, seed, dest):
    subprocess.run([binary, "generate", "--format", "qasm", "--output", str(dest), "--qubits", str(q),
                    "--gates", str(g), "--pairs", "4", "--seed", str(seed), "--gate-set", "mixed",
                    "--angle-mode", "mixed", "--prefix-fraction", "0.5", "--equivalent-fraction",
                    str(eq_fraction), "--verify", "small"], check=True, stdout=subprocess.DEVNULL)


def read_manifest(d):
    lines = [json.loads(l) for l in (d / "manifest.jsonl").read_text().splitlines() if l.strip()]
    return lines[0], [l for l in lines[1:] if l.get("record_type") == "case"]


def write_manifest(d, header, cases):
    with open(str(d / "manifest.jsonl"), "w", newline="\n") as f:
        for r in [header] + cases:
            f.write(json.dumps(r) + "\n")


def gate_lines(text):
    lines = text.splitlines()
    return lines, [i for i, l in enumerate(lines) if GATE.match(l)]


def insert_x(text, frac, qubits, rng, qasm3):
    """Insert `x q[k];` after the first `frac` of the gate statements. Returns (text, info)."""
    lines, gi = gate_lines(text)
    at = int(round(frac * len(gi)))
    k = rng.randrange(qubits)
    pos = gi[at - 1] + 1 if at > 0 else gi[0]
    lines.insert(pos, "x q[{}];".format(k))
    return "\n".join(lines) + "\n", {"kind": "insert_x", "qubit": k, "after_gate": at, "of_gates": len(gi),
                                     "fraction": frac}


def n_gates(text):
    return len(gate_lines(text)[1])


STATEMENT = re.compile(r"^([A-Za-z]+)(?:\(([^)]*)\))?\s+(.*);$")


def read_generated(text):
    """The generator's OpenQASM 3 as a QuantumCircuit: one gate per line, numeric angles.
    (qiskit.qasm3.loads takes ~20 s for 10,000 gates.)"""
    import qiskit
    qc = None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("OPENQASM", "include", "//")):
            continue
        if line.startswith("qubit["):
            qc = qiskit.QuantumCircuit(qiskit.QuantumRegister(int(line[6:line.index("]")]), "q"))
            continue
        m = STATEMENT.match(line)
        if not m and line.startswith("gphase("):
            qc.global_phase += float(line[7:line.rindex(")")])
            continue
        name, params, args = m.group(1), m.group(2), m.group(3)
        if name == "gphase":
            qc.global_phase += float(params)
            continue
        ps = [float(x) for x in params.split(",")] if params else []
        qs = [int(x.strip()[2:-1]) for x in args.split(",")]
        getattr(qc, {"U": "u"}.get(name, name))(*ps, *qs)   # U and u differ only by a global phase
    return qc


def compile_b(a_text, seed):
    import qiskit
    import qiskit.qasm3
    from qiskit import transpile
    from qiskit.circuit.library import PermutationGate
    basis = ["u", "cx"]
    qc = read_generated(a_text)
    n = qc.num_qubits
    out = transpile(qc, basis_gates=basis, optimization_level=3, seed_transpiler=seed)
    lay = out.layout
    if lay is not None and lay.initial_index_layout() != list(range(n)):
        raise RuntimeError("transpile changed the initial layout")
    # Level 3 turns SWAP-like blocks into a relabelling of the outputs (ElidePermutations,
    # Split2QUnitaries). Undo it with explicit CX gates at the end, so B acts like A.
    if lay is not None and lay.final_index_layout() != list(range(n)):
        final = lay.final_index_layout()           # virtual qubit i ends on wire final[i]
        fix = qiskit.QuantumCircuit(n)
        fix.append(PermutationGate([final[i] for i in range(n)]), range(n))
        out.compose(transpile(fix, basis_gates=basis, optimization_level=0), inplace=True)
    # The same gates on a plain register "q" (a laid-out circuit is written with physical
    # qubits, $0, $1, ..., which qcanopy doesn't read), with each u(theta, phi, lambda) written
    # as rz(lambda) ry(theta) rz(phi): equal up to global phase, and gates qcanopy reads (its
    # gate set has no u or sx).
    clean = qiskit.QuantumCircuit(qiskit.QuantumRegister(n, "q"))
    for inst in out.data:
        qs = [clean.qubits[out.find_bit(b).index] for b in inst.qubits]
        op = inst.operation
        if op.name == "u":
            theta, phi, lam = (float(x) for x in op.params)
            if abs(lam) > 1e-15:
                clean.rz(lam, qs[0])
            if abs(theta) > 1e-15:
                clean.ry(theta, qs[0])
            if abs(phi) > 1e-15:
                clean.rz(phi, qs[0])
        elif op.name == "cx":
            clean.cx(*qs)
        else:
            raise RuntimeError("unexpected gate {} after compiling".format(op.name))
    if n <= 10:   # full-matrix check that B is A up to global phase
        from qiskit.quantum_info import Operator
        if not Operator(qc).equiv(Operator(clean)):
            raise RuntimeError("compiled circuit is not equivalent to A")
    return qiskit.qasm3.dumps(clean) + "\n", qiskit.__version__


def build(kind, q, g, binary, out, seed):
    name = "{}-q{}_g{}".format(kind, q, g)
    d = out / kind / name
    if d.exists():
        shutil.rmtree(str(d))
    tmp = out / "tmp" / name
    if tmp.exists():
        shutil.rmtree(str(tmp))
    tmp.parent.mkdir(parents=True, exist_ok=True)
    generate(binary, q, g, 0.5 if kind == "deep" else 1.0, seed, tmp)
    header, cases = read_manifest(tmp)
    header["config"].update({"stress_kind": kind, "seed": str(seed)})
    if kind == "deep":
        shutil.move(str(tmp), str(d))
        write_manifest(d, header, cases)
        return name
    rng = random.Random(seed)
    d.mkdir(parents=True)
    (d / "cases").mkdir()
    new = []
    for i, c in enumerate(cases):
        a_text = (tmp / c["files"]["a"]).read_text()
        b_text = (tmp / c["files"]["b"]).read_text()
        a_name, b_name = "cases/{}.a.qasm".format(c["case_id"]), "cases/{}.b.qasm".format(c["case_id"])
        rec = {"record_type": "case", "schema_version": 1, "case_id": c["case_id"], "seeds": c["seeds"],
               "files": {"a": a_name, "b": b_name}}
        if kind == "midbug":
            b_text, bug = insert_x(b_text, MIDBUG_AT[i], q, rng, True)
            rec.update(expected_relation="non_equivalent",
                       transform={"kind": "x_at_{:.0f}pct".format(100 * MIDBUG_AT[i]), "generator": c["transform"]},
                       negative_mutation=bug)
        else:
            b_text, qv = compile_b(a_text, seed * 10 + i)
            frac = COMPILED_BUG_AT[i]
            if frac is None:
                rec.update(expected_relation="equivalent", transform={"kind": "compiled", "qiskit": qv},
                           negative_mutation=None)
            else:
                b_text, bug = insert_x(b_text, frac, q, rng, True)
                rec.update(expected_relation="non_equivalent",
                           transform={"kind": "compiled_x_at_{:.0f}pct".format(100 * frac), "qiskit": qv},
                           negative_mutation=bug)
        (d / a_name).write_text(a_text)
        (d / b_name).write_text(b_text)
        rec["gates"] = {"a": n_gates(a_text), "b": n_gates(b_text)}
        new.append(rec)
    header["config"]["pairs"] = len(new)
    write_manifest(d, header, new)
    shutil.rmtree(str(tmp))
    return name


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--qcanopy", required=True, help="the qcanopy binary (for `qcanopy generate`)")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--only", default="deep,midbug,compiled")
    ap.add_argument("--max-qubits", type=int, default=99, help="only points up to this many qubits (testing)")
    ap.add_argument("--max-gates", type=int, default=10 ** 9, help="only points up to this many gates (testing)")
    args = ap.parse_args()
    (args.out / "inputs").mkdir(parents=True, exist_ok=True)
    base = {"deep": 41000, "midbug": 42000, "compiled": 43000}
    for kind in args.only.split(","):
        for q, g in GRIDS[kind]:
            if q > args.max_qubits or g > args.max_gates:
                continue
            name = build(kind, q, g, args.qcanopy, args.out, int("{}{:02d}{}".format(base[kind], q, g)))
            with tarfile.open(str(args.out / "inputs" / (name + ".tar.gz")), "w:gz") as tf:
                tf.add(str(args.out / kind / name), arcname="datasets/" + name)
            print(name, flush=True)


if __name__ == "__main__":
    main()
