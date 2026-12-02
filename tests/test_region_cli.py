"""Native CLI integration: regional certificates, residual checks, and options."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile


exe = sys.argv[1]
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    a, b = [], []
    for _ in range(8):
        for q in range(4):
            a.extend([dict(name="x", qubits=[q], params=[]), dict(name="s", qubits=[q], params=[])])
            b.extend(dict(name=op, qubits=[q], params=[]) for op in ("h", "s", "s", "h", "s"))
        for q in range(3):
            gate = dict(name="cx", qubits=[q, q + 1], params=[])
            a.append(gate)
            b.append(gate)
    paths = []
    for name, gates in [
        ("a", a),
        ("b", b),
        ("negative", b + [dict(name="x", qubits=[0], params=[])]),
    ]:
        path = root / (name + ".json")
        path.write_text(json.dumps(dict(schema_version=1, n=4, global_phase=0, gates=gates)))
        paths.append(str(path))

    def run(command, right, flags, expected=0):
        p = subprocess.run([exe, *command, paths[0], right, *flags], capture_output=True, text=True)
        assert p.returncode == expected, (p.returncode, p.stdout, p.stderr)
        return json.loads(p.stdout) if "--json" in flags else None

    proofs = []
    for threads in (1, 4):
        flags = ["--rewrite-regions", "--rewrite-threads", str(threads), "--overlap", "--json"]
        output = run(["rewrite", "prove"], paths[1], flags)
        proof = output["proof"]
        stats = proof["region_statistics"]
        assert proof["verdict"] == "equivalent_up_to_global_phase", output
        assert stats["local"]["contractions"] > 0, output
        assert stats["local"]["active_threads"] == threads, output
        proofs.append(proof["proof"])
        run(
            ["check"],
            paths[1],
            flags + ["--method", "choi", "--device", "cpu", "--threads", "1", "--no-profile"],
        )
        negative = run(
            ["check"],
            paths[2],
            flags + ["--method", "choi", "--device", "cpu", "--threads", "1", "--no-profile"],
            1,
        )
        assert negative["equivalent"] is False, negative
    assert proofs[0] == proofs[1], "thread count changed the proof"
    for options in (
        ["--rewrite-threads", "2"],
        ["--rewrite-regions", "--rewrite-threads", "0"],
        ["--rewrite-regions", "--rewrite-threads", "65"],
        ["--rewrite-regions", "--boundary-guided"],
        ["--rewrite-regions", "--rewrite", "off"],
    ):
        run(["check"], paths[1], options, 2)
    # Python JSON API also resolves the built helper supplied by the C++ bridge.
print(
    "region CLI: deterministic threaded proofs, positive/negative checks and option guards passed"
)
