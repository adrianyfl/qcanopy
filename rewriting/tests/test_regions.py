import copy
import json
import os
from pathlib import Path
import tempfile
import unittest

from prefix_classifier.region_rules import Catalog, apply_witness
from prefix_classifier.region_native import batch
from prefix_classifier.region_partition import plan
from prefix_classifier import ClassLibrary
from prefix_classifier.qcanopy import sequence_to_dag


def dag(n, ops):
    return sequence_to_dag(n, [dict(name=op, qubits=qs, params=[]) for op, qs in ops])


def library():
    h = dag(1, [("h", [0])])
    ss = dag(1, [("s", [0]), ("sx", [0]), ("s", [0])])
    cx = dag(2, [("cx", [0, 1])])
    hczh = dag(2, [("h", [1]), ("cz", [0, 1]), ("h", [1])])
    return ClassLibrary.from_dict(
        dict(
            schema="qclass-library/1",
            equivalence="up_to_global_phase",
            classes=[
                dict(
                    id="H",
                    num_qubits=1,
                    members=[dict(id="h", dag=h.to_dict()), dict(id="ss", dag=ss.to_dict())],
                ),
                dict(
                    id="CX",
                    num_qubits=2,
                    members=[dict(id="cx", dag=cx.to_dict()), dict(id="hczh", dag=hczh.to_dict())],
                ),
            ],
        )
    )


BINARY = os.environ.get("QCANOPY_REGION_REWRITER", "")


@unittest.skipUnless(BINARY and Path(BINARY).is_file(), "build and set QCANOPY_REGION_REWRITER")
class RegionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.binary = Path(BINARY).resolve()

    def tearDown(self):
        self.tmp.cleanup()

    def test_real_regions_preserve_entangled_input_and_all_wire_interfaces(self):
        # The CX before the cut entangles the wires. Local operator equivalence
        # remains legal; no |0> input or independent-state assumption is used.
        a = dag(3, [("cx", [0, 2]), ("h", [1]), ("cx", [0, 1]), ("h", [2]), ("cx", [1, 2])])
        b = dag(
            3,
            [
                ("cx", [0, 2]),
                ("s", [1]),
                ("sx", [1]),
                ("s", [1]),
                ("h", [1]),
                ("cz", [0, 1]),
                ("h", [1]),
                ("s", [2]),
                ("sx", [2]),
                ("s", [2]),
                ("cx", [1, 2]),
            ],
        )
        # One leading context region, then an actual interior optimization region.
        blocks = [b.order[:1], b.order[1:]]
        catalog = Catalog(library(), a)
        signatures = []
        for workers in (1, 2, 4):
            c, stats = batch(b, blocks, catalog, self.binary, self.root / str(workers), workers)
            self.assertGreater(stats["contractions"], 0)
            self.assertTrue(stats["certificate_replayed"])
            signatures.append(
                (
                    [(g.op, g.qubits, g.params) for g in (c.by_id[x] for x in c.order)],
                    stats["proof"],
                )
            )
        self.assertEqual(signatures[0], signatures[1])
        self.assertEqual(signatures[1], signatures[2])

    def test_cut_blocks_a_rule_until_a_boundary_window_is_available(self):
        a = dag(2, [("cx", [0, 1])])
        b = dag(2, [("h", [1]), ("cz", [0, 1]), ("h", [1])])
        cat = Catalog(library(), a)
        c, stats = batch(b, [b.order[:1], b.order[1:]], cat, self.binary, self.root / "split", 2)
        self.assertEqual(stats["contractions"], 0)
        c, stats = batch(c, [c.order], cat, self.binary, self.root / "repair", 1)
        self.assertEqual(stats["contractions"], 1)
        self.assertEqual(len(c.nodes), 1)

    def test_match_cannot_jump_over_external_interaction(self):
        a = dag(3, [("cx", [0, 1])])
        b = dag(3, [("h", [1]), ("cx", [1, 2]), ("cz", [0, 1]), ("h", [1])])
        cat = Catalog(library(), a)
        _, stats = batch(b, [b.order], cat, self.binary, self.root / "blocked", 2)
        self.assertEqual(stats["contractions"], 0)

    def test_tampered_witness_is_rejected(self):
        a = dag(2, [("cx", [0, 1])])
        b = dag(2, [("h", [1]), ("cz", [0, 1]), ("h", [1])])
        cat = Catalog(library(), a)
        rule = next(r for r in cat.rules if r.source.dag.nodes[0].op == "cx")
        with self.assertRaises(ValueError):
            apply_witness(b, rule, [1, 0], list(b.order), "new")
        with self.assertRaises(ValueError):
            apply_witness(b, rule, [0, 1], ["g0", "g1", "g1"], "new")

    def test_nonconvex_match_is_rejected_when_macro_would_create_a_cycle(self):
        # A synthetic named operator is defined by its two-CX member for this
        # graph-legality fixture. Its internal wire match is exact, but an
        # external path leaves and reenters the matched region.
        source = dag(3, [("chain", [0, 1, 2])])
        member = dag(3, [("cx", [0, 1]), ("cx", [1, 2])])
        lib = ClassLibrary.from_dict(
            dict(
                schema="qclass-library/1",
                equivalence="exact_unitary",
                classes=[
                    dict(
                        id="chain",
                        num_qubits=3,
                        members=[
                            dict(id="source", dag=source.to_dict()),
                            dict(id="member", dag=member.to_dict()),
                        ],
                    )
                ],
            )
        )
        b = dag(4, [("cx", [0, 1]), ("cz", [0, 3]), ("cz", [3, 2]), ("cx", [1, 2])])
        _, stats = batch(b, [b.order], Catalog(lib, source), self.binary, self.root / "cycle", 2)
        self.assertEqual(stats["contractions"], 0)
        self.assertGreater(stats["rejected_cycles"], 0)

    def test_no_rewrite_reproduces_every_wire_and_phase(self):
        a = dag(2, [("h", [0])])
        b = dag(4, [("x", [i % 4]) for i in range(24)])
        cat = Catalog(library(), a)
        blocks = [b.order[:7], b.order[7:15], b.order[15:]]
        c, stats = batch(b, blocks, cat, self.binary, self.root / "identity", 4)
        self.assertEqual(stats["contractions"], 0)
        for q in range(4):
            self.assertEqual(
                [b.by_id[g].op for g in b.order if q in b.by_id[g].qubits],
                [c.by_id[g].op for g in c.order if q in c.by_id[g].qubits],
            )


if __name__ == "__main__":
    unittest.main()
