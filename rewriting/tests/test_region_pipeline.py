"""Production region search, certificate integrity, and compact catalog coverage."""

import copy
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from prefix_classifier import CircuitDAG, ClassLibrary
from prefix_classifier.boundary_links import BoundaryRuleIndex
from prefix_classifier.pipeline import compare_dags, load_pair_library
from prefix_classifier.region_native import audit_output, batch, hydrate
from prefix_classifier.region_partition import PartitionConfig, partition_ranges
from prefix_classifier.region_rules import Catalog
from prefix_classifier.regions import RegionLimits, replay_region_proof, rewrite_regions
from prefix_classifier.qcanopy import sequence_to_dag
from test_regions import dag, library

BINARY = os.environ.get("QCANOPY_REGION_REWRITER", "")


class PartitionTests(unittest.TestCase):
    def test_linear_dp_matches_quadratic_oracle(self):
        rng = random.Random(759)
        for size in (0, 1, 8, 31, 100):
            for scale in (1, 8, 32):
                frontier = (
                    [0]
                    + [rng.random() * 7 for _ in range(max(0, size - 1))]
                    + ([0] if size else [])
                )
                config = PartitionConfig(work_scale=scale)
                fast, a = partition_ranges(frontier, config)
                slow, b = partition_ranges(frontier, config, quadratic_reference=True)
                self.assertEqual(fast, slow)
                self.assertAlmostEqual(a["score"], b["score"], places=10)

    def test_compact_catalog_is_reproducible_and_keeps_all_usable_members(self):
        from rules.compiler.build_catalog import build

        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "active.json"
            result = build(output, active=True)
            shipped = Path(__file__).resolve().parents[1] / "rules/compiler/active.phase.json"
            self.assertEqual(output.read_bytes(), shipped.read_bytes())
            self.assertEqual(result["classes"], 27)
            self.assertEqual(BoundaryRuleIndex(load_pair_library()).rule_count, 182)


@unittest.skipUnless(BINARY and Path(BINARY).is_file(), "build and set QCANOPY_REGION_REWRITER")
class RegionPipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def fixture(self):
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
        return a, b

    def test_threads_preserve_result_and_proof_replays_from_original_input(self):
        a, b = self.fixture()
        results = []
        for threads in (1, 2, 4):
            result = rewrite_regions(
                a, b, library(), binary=BINARY, threads=threads, enable_overlap=True
            )
            self.assertEqual(result["verdict"], "equivalent_up_to_global_phase")
            self.assertGreater(result["region_statistics"]["local"]["contractions"], 0)
            self.assertTrue(replay_region_proof(a, b, library(), result))
            results.append((result["residual_left"], result["residual_right"], result["proof"]))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[1], results[2])

    def test_composite_proof_rejects_tampering(self):
        a, b = self.fixture()
        good = rewrite_regions(a, b, library(), binary=BINARY, enable_overlap=True)
        variants = []
        bad = copy.deepcopy(good)
        bad["input_fingerprints"][1] = "wrong"
        variants.append(bad)
        bad = copy.deepcopy(good)
        bad["boundary_input_fingerprints"][1] = "wrong"
        variants.append(bad)
        bad = copy.deepcopy(good)
        bad["proof"][0]["certificate"]["blocks"][0]["end"] += 1
        variants.append(bad)
        for key, value in [("class_id", "missing"), ("ports", [0, 0]), ("matched", ["missing"])]:
            bad = copy.deepcopy(good)
            events = [
                e for block in bad["proof"][0]["certificate"]["blocks"] for e in block["events"]
            ]
            events[0][key] = value
            variants.append(bad)
        for bad in variants:
            self.assertFalse(replay_region_proof(a, b, library(), bad))

    def test_native_certificate_validation_and_python_audit(self):
        a, b = self.fixture()
        blocks = [b.order[:1], b.order[1:]]
        cat = Catalog(library(), a)
        folder = self.root / "native"
        batch(b, blocks, cat, BINARY, folder, 4)
        output = json.loads((folder / "output.json").read_text())
        self.assertTrue(audit_output(b, blocks, cat, output))
        command = [BINARY, "--verify", str(folder / "request.json")]
        self.assertEqual(
            subprocess.run(command + [str(folder / "output.json")], capture_output=True).returncode,
            0,
        )
        for field, value in [("rule", 999999), ("ports", [0, 0]), ("matched", ["missing"])]:
            bad = copy.deepcopy(output)
            bad["regions"][1]["events"][0][field] = value
            path = folder / "bad.json"
            path.write_text(json.dumps(bad))
            self.assertNotEqual(
                subprocess.run(command + [str(path)], capture_output=True).returncode, 0
            )
        bad = copy.deepcopy(output)
        bad["verified"] = False
        with self.assertRaises(ValueError):
            hydrate(b, blocks, cat, bad)

    def test_symbolic_phase_idle_wires_and_empty_dag(self):
        one = sequence_to_dag(1, [dict(name="rx", qubits=[0], params=["pi"])])
        two = sequence_to_dag(1, [dict(name="rx", qubits=[0], params=["pi/2"])] * 2)
        lib = ClassLibrary.from_dict(
            dict(
                schema="qclass-library/1",
                equivalence="exact_unitary",
                classes=[
                    dict(
                        id="RX",
                        num_qubits=1,
                        members=[
                            dict(id="one", dag=one.to_dict()),
                            dict(id="two", dag=two.to_dict()),
                        ],
                    )
                ],
            )
        )
        a = sequence_to_dag(4, [dict(name="rx", qubits=[1], params=["pi"])])
        b = sequence_to_dag(4, [dict(name="rx", qubits=[1], params=["pi/2"])] * 2, phase="pi/7")
        result = rewrite_regions(a, b, lib, binary=BINARY)
        self.assertTrue(replay_region_proof(a, b, lib, result))
        empty = dag(4, [])
        changed, stats = batch(empty, [], Catalog(lib, a), BINARY, self.root / "empty", 4)
        self.assertEqual(changed, empty)
        self.assertEqual(stats["contractions"], 0)

    def test_no_anchor_skips_native_search_and_matches_guided(self):
        a = dag(2, [("h", [0])])
        b = dag(2, [("x", [0])])
        result = compare_dags(a, b, library(), region_rewrite=True, region_binary=BINARY)
        guided = compare_dags(a, b, library(), boundary_guided=True)
        self.assertEqual(result["proof"]["region_statistics"]["skipped"], "no_rule_anchor")
        self.assertEqual(result["proof"]["residual_left"], guided["proof"]["residual_left"])
        self.assertEqual(result["proof"]["residual_right"], guided["proof"]["residual_right"])
        self.assertTrue(replay_region_proof(a, b, library(), result["proof"]))

    def test_distinct_output_layouts_keep_swaps_and_invalid_options_fail(self):
        a = dag(2, [("h", [0])])
        b = dag(2, [("h", [0]), ("swap", [0, 1])])
        result = compare_dags(a, b, library(), region_rewrite=True, region_binary=BINARY)
        self.assertFalse(result["layout"]["cores_used"])
        self.assertEqual(result["proof"]["verdict"], "inconclusive")
        for options in (
            dict(boundary_guided=True, region_rewrite=True),
            dict(region_threads=2),
            dict(region_rewrite=True, region_threads=0, region_binary=BINARY),
        ):
            with self.assertRaises(ValueError):
                compare_dags(a, b, library(), **options)


if __name__ == "__main__":
    unittest.main()
