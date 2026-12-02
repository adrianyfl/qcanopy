"""Native fixed-library region rewriting for circuit-pair equivalence."""

from dataclasses import dataclass
import math
import os
from pathlib import Path
import tempfile
from time import perf_counter

from .boundary_links import BoundaryRuleIndex, match_boundary_links, replay_boundary_links
from .model import CircuitDAG, InputError, digest, param_json
from .qcanopy import sequence_to_dag
from .region_native import batch
from .region_partition import PartitionConfig, plan
from .region_rules import Catalog, apply_witness


@dataclass(frozen=True)
class RegionLimits:
    work_scale: float = 8
    max_steps: int = 32
    max_attempts: int = 4000000
    boundary_steps: int = 16
    boundary_radius: int = 16

    def validate(self):
        if not math.isfinite(self.work_scale) or self.work_scale <= 0:
            raise InputError("region work_scale must be positive")
        for field in ("max_steps", "max_attempts", "boundary_steps", "boundary_radius"):
            if type(getattr(self, field)) is not int or getattr(self, field) < 1:
                raise InputError("region limits must be positive integers")


def region_binary(path=None):
    if path is None:
        path = os.environ.get("QCANOPY_REGION_REWRITER")
    if path is None:
        path = Path(__file__).resolve().parents[2] / "build/src/rewrite/qcanopy_region_rewriter"
    binary = Path(path).expanduser().resolve()
    if not binary.is_file():
        raise InputError(
            "native region rewriter not found; build qcanopy_region_rewriter or set --region-binary"
        )
    return binary


def _boundary_windows(order, lengths, radius):
    cursor = 0
    cuts = []
    for length in lengths[:-1]:
        cursor += length
        cuts.append(cursor)
    intervals = []
    for i, c in enumerate(cuts):
        s = max(0, c - radius, (cuts[i - 1] + c) // 2 if i else 0)
        e = min(len(order), c + radius, (c + cuts[i + 1]) // 2 if i + 1 < len(cuts) else len(order))
        if s < e:
            intervals.append((s, e))
    windows = []
    cursor = 0
    for s, e in intervals:
        if cursor < s:
            windows.append(order[cursor:s])
        windows.append(order[s:e])
        cursor = e
    if cursor < len(order):
        windows.append(order[cursor:])
    return windows


def rewrite_regions(
    left,
    right,
    library,
    *,
    threads=1,
    binary=None,
    limits=None,
    enable_overlap=False,
    enable_inverse=True,
    seconds=1
):
    """Optimize B's unitary regions, then cancel the complete pair's boundaries.

    Circuits must already share physical wire coordinates. Local substitutions
    retain every wire interface and apply to arbitrary, including entangled,
    inputs. The native worker independently replays each supplied-rule witness.
    """
    if left.num_qubits != right.num_qubits:
        raise InputError("pair qubit counts differ")
    if type(enable_inverse) is not bool or type(enable_overlap) is not bool:
        raise InputError("inverse and overlap flags must be boolean")
    if type(threads) is not int or not 1 <= threads <= 64:
        raise InputError("rewrite threads must be between 1 and 64")
    limits = limits or RegionLimits()
    limits.validate()
    binary = region_binary(binary)
    started = perf_counter()
    catalog = Catalog(library, left)
    seeds = {
        (r["pattern"][r["seed"]]["atom"], len(r["pattern"][r["seed"]]["qubits"]))
        for r in catalog.specs
    }
    eligible = any((catalog.token(g), len(g.qubits)) in seeds for g in right.nodes)
    if not eligible:
        result = match_boundary_links(
            left,
            right,
            BoundaryRuleIndex(library),
            allow_partial=enable_overlap,
            seconds=seconds,
            enable_inverse=enable_inverse,
        )
        result.update(
            strategy="region_guided_fixed_library",
            boundary_input_fingerprints=result["input_fingerprints"],
            region_statistics=dict(
                threads=threads,
                method="dp",
                work_scale=limits.work_scale,
                skipped="no_rule_anchor",
                local=dict(regions=0, active_threads=0, contractions=0),
                boundary=None,
                total_seconds=perf_counter() - started,
            ),
        )
        return result
    partition = plan(right, config=PartitionConfig(work_scale=limits.work_scale))
    planning = perf_counter() - started
    blocks = [b["gate_ids"] for b in partition["blocks"]]
    allowance = min(limits.max_attempts, max(100000, len(right.nodes) * 64))
    stages = []
    with tempfile.TemporaryDirectory(prefix="qcanopy-regions-") as folder:
        changed, local = batch(
            right,
            blocks,
            catalog,
            binary,
            Path(folder) / "local",
            threads,
            max_steps=limits.max_steps,
            max_attempts=max(1, allowance // max(1, len(blocks))),
        )
        stages.append(local.pop("certificate"))
        local.pop("proof", None)
        repair = None
        if len(blocks) > 1 and local["contractions"]:
            windows = _boundary_windows(
                changed.order, local["region_output_lengths"], limits.boundary_radius
            )
            changed, repair = batch(
                changed,
                windows,
                Catalog(library, left, max_gates=32),
                binary,
                Path(folder) / "boundary",
                threads,
                max_steps=limits.boundary_steps,
                max_attempts=max(1, allowance // max(1, len(windows))),
            )
            stages.append(repair.pop("certificate"))
            repair.pop("proof", None)
    tick = perf_counter()
    index = BoundaryRuleIndex(library)
    result = match_boundary_links(
        left,
        changed,
        index,
        allow_partial=enable_overlap,
        seconds=seconds,
        enable_inverse=enable_inverse,
    )
    if not replay_boundary_links(left, changed, index, result):
        raise InputError("final boundary proof failed validation")
    final = perf_counter() - tick
    boundary_fingerprints = result["input_fingerprints"]
    result.update(
        strategy="region_guided_fixed_library",
        input_fingerprints=[boundary_fingerprints[0], digest(right.to_dict())],
        boundary_input_fingerprints=boundary_fingerprints,
        proof=[dict(kind="region_stage", circuit="B", certificate=c) for c in stages]
        + result["proof"],
        region_statistics=dict(
            threads=threads,
            method="dp",
            work_scale=limits.work_scale,
            planning_seconds=planning,
            local=local,
            boundary=repair,
            final_matching_seconds=final,
            total_seconds=perf_counter() - started,
            active_rules=len(catalog.rules),
            excluded_rules=dict(catalog.skipped),
        ),
    )
    return result


def _replay_stage(dag, certificate, index):
    if (
        certificate["schema"] != "qregion-stage/1"
        or certificate["num_qubits"] != dag.num_qubits
        or certificate["input_gates"] != len(dag.nodes)
    ):
        raise ValueError("region certificate input differs")
    cursor = 0
    gates = []
    for block in certificate["blocks"]:
        s, e = block["start"], block["end"]
        if type(s) is not int or type(e) is not int or s != cursor or not s < e <= len(dag.nodes):
            raise ValueError("invalid region partition")
        ids = dag.order[s:e]
        selected = set(ids)
        raw = dag.to_dict()
        raw["nodes"] = [g for g in raw["nodes"] if g["id"] in selected]
        raw["edges"] = [
            v for v in raw["edges"] if v["source"] in selected and v["target"] in selected
        ]
        raw["global_phase"] = 0
        piece = CircuitDAG.from_dict(raw)
        for event in block["events"]:
            rule = index.by_witness[
                event["class_id"], event["source_member"], event["alternative_member"]
            ]
            piece = apply_witness(piece, rule, event["ports"], event["matched"], event["emitted"])
        order = block["order"]
        rank = {g: i for i, g in enumerate(order)}
        if (
            len(order) != len(piece.nodes)
            or len(rank) != len(order)
            or set(rank) != set(piece.by_id)
            or any(rank[a] >= rank[b] for a, b, _ in piece.edges)
        ):
            raise ValueError("invalid region output order")
        gates.extend(piece.by_id[g] for g in order)
        cursor = e
    if cursor != len(dag.nodes) or len(gates) != certificate["output_gates"]:
        raise ValueError("region coverage differs")
    rebuilt = sequence_to_dag(
        dag.num_qubits,
        [
            dict(name=g.op, qubits=list(g.qubits), params=[param_json(p) for p in g.params])
            for g in gates
        ],
        dag.global_phase,
    )
    raw = rebuilt.to_dict()
    names = {"g" + str(i): "@stitched:" + str(i).zfill(12) for i in range(len(gates))}
    for g in raw["nodes"]:
        g["id"] = names[g["id"]]
    for v in raw["edges"]:
        v["source"] = names[v["source"]]
        v["target"] = names[v["target"]]
    return CircuitDAG.from_dict(raw)


def replay_region_proof(left, right, library, result):
    """Independently replay regional and boundary witnesses without native code."""
    try:
        if result["input_fingerprints"] != [digest(left.to_dict()), digest(right.to_dict())]:
            return False
        index = BoundaryRuleIndex(library)
        changed = right
        boundary = []
        seen_boundary = False
        for event in result["proof"]:
            if event["kind"] == "region_stage":
                if seen_boundary or event["circuit"] != "B":
                    return False
                changed = _replay_stage(changed, event["certificate"], index)
            else:
                seen_boundary = True
                boundary.append(event)
        global_result = dict(
            result, input_fingerprints=result["boundary_input_fingerprints"], proof=boundary
        )
        return replay_boundary_links(left, changed, index, global_result)
    except (KeyError, ValueError, TypeError, IndexError, StopIteration):
        return False
