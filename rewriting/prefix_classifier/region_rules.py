"""Concrete fixed-member region rules and independent witness replay."""

from collections import Counter
from .boundary_links import BoundaryRuleIndex, _key
from .model import CircuitDAG, Gate, param_json


class Catalog:
    def __init__(self, library, reference, max_gates=16):
        self.index = BoundaryRuleIndex(library)
        self.tokens = {}
        self.rules = []
        self.specs = []
        self.skipped = Counter()
        goals = {_key(g) for g in reference.nodes}
        for rule in self.index.by_witness.values():
            pattern = rule.target.dag
            if _key(rule.source.dag.nodes[0]) not in goals:
                self.skipped["not_in_reference_vocabulary"] += 1
                continue
            if len(pattern.nodes) < 2 or len(pattern.nodes) > max_gates:
                self.skipped["size"] += 1
                continue
            seed = max(
                range(len(pattern.order)), key=lambda i: len(pattern.by_id[pattern.order[i]].qubits)
            )
            if pattern.num_qubits - len(pattern.by_id[pattern.order[seed]].qubits) > 1:
                self.skipped["unbound_ports"] += 1
                continue
            visited = {pattern.order[seed]}
            todo = list(visited)
            while todo:
                g = todo.pop()
                for v in (*pattern.predecessors[g], *pattern.successors[g]):
                    if v not in visited:
                        visited.add(v)
                        todo.append(v)
            if len(visited) != len(pattern.nodes):
                self.skipped["disconnected_pattern"] += 1
                continue
            source = rule.source.dag.nodes[0]
            self.rules.append(rule)
            self.specs.append(
                dict(
                    width=pattern.num_qubits,
                    seed=seed,
                    atom=self.token(source),
                    output=list(source.qubits),
                    pattern=[self.gate(pattern.by_id[g]) for g in pattern.order],
                )
            )

    def token(self, gate):
        key = _key(gate)
        if key not in self.tokens:
            self.tokens[key] = len(self.tokens)
        return self.tokens[key]

    def gate(self, gate):
        return dict(id=gate.id, atom=self.token(gate), qubits=list(gate.qubits))


def apply_witness(dag, rule, ports, actual, new_id):
    """Replay one complete template and collapse its exact external interface."""
    pattern = rule.target.dag
    if len(actual) != len(pattern.nodes) or len(set(actual)) != len(actual):
        raise ValueError("invalid witness cardinality")
    if len(ports) != pattern.num_qubits or len(set(ports)) != len(ports):
        raise ValueError("invalid wire map")
    if new_id in dag.by_id:
        raise ValueError("emitted gate ID collision")
    mapping = dict(zip(pattern.order, actual))
    selected = set(actual)
    for p, a in mapping.items():
        expected, gate = pattern.by_id[p], dag.by_id[a]
        if _key(expected) != _key(gate) or gate.qubits != tuple(ports[q] for q in expected.qubits):
            raise ValueError("template mismatch")
        for q in expected.qubits:
            nxt = pattern.next.get((p, q))
            if nxt is not None and dag.next.get((a, ports[q])) != mapping[nxt]:
                raise ValueError("non-adjacent wire match")
    source = rule.source.dag.nodes[0]
    gate = Gate(new_id, source.op, tuple(ports[q] for q in source.qubits), source.params)
    nodes = [dag.by_id[g] for g in dag.order if g not in selected] + [gate]
    edges = set()
    for a, b, q in dag.edges:
        x = new_id if a in selected else a
        y = new_id if b in selected else b
        if x != y:
            edges.add((x, y, q))
    payload = dag.to_dict()
    payload.update(
        nodes=[
            dict(id=g.id, op=g.op, qubits=list(g.qubits), params=[param_json(p) for p in g.params])
            for g in nodes
        ],
        edges=[dict(source=a, target=b, qubit=q) for a, b, q in sorted(edges)],
    )
    # Constructor verifies acyclicity, full port coverage, and immediate wires.
    return CircuitDAG.from_dict(payload)
