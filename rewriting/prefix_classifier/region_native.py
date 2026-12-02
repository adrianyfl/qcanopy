"""Native validation/assembly adapter; no per-contraction Python DAG rebuild.

The native worker independently replays each certificate and validates complete
wire interfaces before returning a stitched DAG. Python hydrates those checked
indices once. audit_output is an optional independent reference implementation,
kept outside production timing rather than dropping runtime validation.
"""

import json
from pathlib import Path
import subprocess
from time import perf_counter
from types import MappingProxyType

from .region_rules import apply_witness
from .model import CircuitDAG, Gate, InputError
from .qcanopy import sequence_to_dag


def hydrate(dag, blocks, catalog, out):
    if out.get("schema") != "qregion-result/1" or out.get("verified") is not True:
        raise ValueError("native result lacks verification")
    entries = out["regions"]
    body = out["stitched"]
    if len(entries) != len(blocks) or body["num_qubits"] != dag.num_qubits:
        raise ValueError("native interfaces differ")
    nodes = []
    proof = []
    offset = 0
    for i, (ids, result) in enumerate(zip(blocks, entries)):
        if result["id"] != i:
            raise ValueError("native region order differs")
        attributes = {g: dag.by_id[g] for g in ids}
        for event in result["events"]:
            rule = catalog.rules[event["rule"]]
            source = rule.source.dag.nodes[0]
            ports = event["ports"]
            if event["emitted"] in attributes:
                raise ValueError("native gate ID collision")
            attributes[event["emitted"]] = Gate(
                event["emitted"], source.op, tuple(ports[q] for q in source.qubits), source.params
            )
            proof.append(
                dict(
                    region=i,
                    class_id=rule.cid,
                    source_member=rule.source.id,
                    alternative_member=rule.target.id,
                    **event
                )
            )
        for gid in result["order"]:
            raw = body["nodes"][offset]
            source = attributes[gid]
            if raw["origin"] != gid or raw["id"] != "@stitched:" + str(offset).zfill(12):
                raise ValueError("native stitched provenance differs")
            if raw["atom"] != catalog.token(source) or tuple(raw["qubits"]) != source.qubits:
                raise ValueError("native stitched semantic fields differ")
            nodes.append(Gate(raw["id"], source.op, source.qubits, source.params))
            offset += 1
    if len(body["nodes"]) != len(nodes):
        raise ValueError("native stitched gate count differs")
    by_id = {g.id: g for g in nodes}
    prev = {}
    nxt = {}
    pred = {g.id: set() for g in nodes}
    succ = {g.id: set() for g in nodes}
    edges = []
    for a, b, q in body["edges"]:
        if not 0 <= a < b < len(nodes) or q not in nodes[a].qubits or q not in nodes[b].qubits:
            raise ValueError("native edge endpoints differ")
        x, y = nodes[a].id, nodes[b].id
        if (x, q) in nxt or (y, q) in prev:
            raise ValueError("native wire branches")
        nxt[x, q] = y
        prev[y, q] = x
        pred[y].add(x)
        succ[x].add(y)
        edges.append((x, y, q))
    # The native replay and stitch validator established the full chains and
    # topological order. Reuse original immutable Gate parameters exactly.
    order = tuple(g.id for g in nodes)
    result = CircuitDAG(
        dag.num_qubits,
        tuple(nodes),
        tuple(edges),
        dag.global_phase,
        MappingProxyType(by_id),
        MappingProxyType(prev),
        MappingProxyType(nxt),
        MappingProxyType({g: tuple(sorted(v)) for g, v in pred.items()}),
        MappingProxyType({g: tuple(sorted(v)) for g, v in succ.items()}),
        order,
        MappingProxyType({g: i for i, g in enumerate(order)}),
    )
    return result, proof


def batch(dag, blocks, catalog, binary, folder, threads, *, max_steps=32, max_attempts=4096):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    blocks = [tuple(ids) for ids in blocks]
    if tuple(g for ids in blocks for g in ids) != dag.order:
        raise ValueError("regions must partition the entire topological order")
    if not dag.nodes:
        return dag, dict(
            regions=0,
            threads=threads,
            active_threads=0,
            serialization_seconds=0,
            native_wall_seconds=0,
            decode_seconds=0,
            kernel_seconds=0,
            replay_stitch_seconds=0,
            native_assembly_seconds=0,
            native_replay_cpu_seconds=0,
            region_cpu_seconds=0,
            attempts=0,
            gate_reads=0,
            limited_regions=0,
            rejected_cycles=0,
            contractions=0,
            removed_gates=0,
            certificate_replayed=True,
            certificate_validator="cpp_independent_replay",
            region_output_lengths=[],
            proof=[],
            certificate=dict(
                schema="qregion-stage/1",
                num_qubits=dag.num_qubits,
                input_gates=0,
                output_gates=0,
                blocks=[],
            ),
        )
    started = perf_counter()
    regions = [
        dict(id=i, qubits=dag.num_qubits, gates=[catalog.gate(dag.by_id[g]) for g in ids])
        for i, ids in enumerate(blocks)
    ]
    request = dict(
        schema="qregion-request/1",
        threads=threads,
        max_steps=max_steps,
        max_attempts=max_attempts,
        rules=catalog.specs,
        regions=regions,
    )
    (folder / "request.json").write_text(json.dumps(request, separators=(",", ":")))
    serialization = perf_counter() - started
    tick = perf_counter()
    try:
        subprocess.run(
            [str(binary), str(folder / "request.json"), str(folder / "output.json")],
            check=True,
            capture_output=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired as exc:
        raise InputError("native region rewriting exceeded 30 seconds") from exc
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode(errors="replace").strip().splitlines()
        raise InputError(
            "native region rewriting failed" + (": " + detail[-1] if detail else "")
        ) from exc
    native = perf_counter() - tick
    tick = perf_counter()
    out = json.loads((folder / "output.json").read_text())
    changed, proof = hydrate(dag, blocks, catalog, out)
    grouped = [[] for _ in blocks]
    for event in proof:
        grouped[event["region"]].append(
            {k: v for k, v in event.items() if k not in ("region", "rule")}
        )
    cursor = 0
    certificates = []
    for i, ids in enumerate(blocks):
        certificates.append(
            dict(
                start=cursor,
                end=cursor + len(ids),
                order=out["regions"][i]["order"],
                events=grouped[i],
            )
        )
        cursor += len(ids)
    certificate = dict(
        schema="qregion-stage/1",
        num_qubits=dag.num_qubits,
        input_gates=len(dag.nodes),
        output_gates=len(changed.nodes),
        blocks=certificates,
    )
    stats = dict(
        regions=len(blocks),
        threads=threads,
        active_threads=out["threads"],
        serialization_seconds=serialization,
        native_wall_seconds=native,
        decode_seconds=out["decode_seconds"],
        kernel_seconds=out["kernel_seconds"],
        replay_stitch_seconds=perf_counter() - tick,
        native_assembly_seconds=out["assembly_seconds"],
        native_replay_cpu_seconds=out["replay_cpu_seconds"],
        region_cpu_seconds=out["search_cpu_seconds"],
        attempts=sum(x["attempts"] for x in out["regions"]),
        gate_reads=sum(x["reads"] for x in out["regions"]),
        limited_regions=sum(x["limited"] for x in out["regions"]),
        rejected_cycles=sum(x["rejected_cycles"] for x in out["regions"]),
        contractions=len(proof),
        removed_gates=len(dag.nodes) - len(changed.nodes),
        certificate_replayed=True,
        certificate_validator="cpp_independent_replay",
        region_output_lengths=[len(x["order"]) for x in out["regions"]],
        proof=proof,
        certificate=certificate,
    )
    return changed, stats


def audit_output(dag, blocks, catalog, out):
    """Independent Python reference replay. Not the migrated runtime path."""
    pieces = []
    for ids, result in zip(blocks, out["regions"]):
        selected = set(ids)
        raw = dag.to_dict()
        raw["nodes"] = [x for x in raw["nodes"] if x["id"] in selected]
        raw["edges"] = [
            x for x in raw["edges"] if x["source"] in selected and x["target"] in selected
        ]
        raw["global_phase"] = 0
        piece = CircuitDAG.from_dict(raw)
        for event in result["events"]:
            piece = apply_witness(
                piece,
                catalog.rules[event["rule"]],
                event["ports"],
                event["matched"],
                event["emitted"],
            )
        order = result["order"]
        rank = {g: i for i, g in enumerate(order)}
        if (
            len(rank) != len(piece.nodes)
            or set(rank) != set(piece.by_id)
            or any(rank[a] >= rank[b] for a, b, _ in piece.edges)
        ):
            raise ValueError("audit order invalid")
        pieces.extend(piece.by_id[g] for g in order)
    reference = sequence_to_dag(
        dag.num_qubits,
        [dict(name=g.op, qubits=list(g.qubits), params=list(g.params)) for g in pieces],
        dag.global_phase,
    )
    raw = reference.to_dict()
    names = {"g" + str(k): "@stitched:" + str(k).zfill(12) for k in range(len(reference.nodes))}
    for g in raw["nodes"]:
        g["id"] = names[g["id"]]
    for e in raw["edges"]:
        e["source"] = names[e["source"]]
        e["target"] = names[e["target"]]
    reference = CircuitDAG.from_dict(raw)
    native, _ = hydrate(dag, blocks, catalog, out)
    if native.to_dict() != reference.to_dict():
        raise ValueError("independent Python audit differs")
    # Also checks every hydrated field, not only the serialized gates/edges.
    checked = CircuitDAG.from_dict(native.to_dict())
    if native != checked:
        raise ValueError("hydrated indices differ from validated constructor")
    return True
