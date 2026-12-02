"""Interval DP partitioning and quantum-wire interfaces.

Cuts are in one fixed topological order. Every interval is DAG-convex. Frontier
scores are search heuristics; complete wire interfaces, including idle/final
exports, are preserved separately. No assumption about separable states occurs.
"""

from collections import deque
from dataclasses import dataclass
import math
import statistics


@dataclass(frozen=True)
class PartitionConfig:
    overhead: float = 0.6
    work_weight: float = 0.1
    valley_weight: float = 0.8
    work_scale: float = 8
    valley_radius: int = 8
    locality_radius: float = 8


def frontiers(dag, config=PartitionConfig()):
    if not math.isfinite(config.locality_radius) or config.locality_radius <= 0:
        raise ValueError("invalid locality radius")
    n = len(dag.nodes)
    raw = [0.0] * (n + 2)
    local = [0.0] * (n + 2)
    for a, b, q in dag.edges:
        start, end = dag.rank[a] + 1, dag.rank[b] + 1
        raw[start] += 1
        raw[end] -= 1
        coupling = 2 if max(len(dag.by_id[a].qubits), len(dag.by_id[b].qubits)) > 1 else 1
        weight = coupling / (1 + (end - start - 1) / config.locality_radius)
        local[start] += weight
        local[end] -= weight
    for values in (raw, local):
        for c in range(1, n + 1):
            values[c] += values[c - 1]
    return dict(wire_frontier=raw[: n + 1], local_dependency_frontier=local[: n + 1])


def cut_costs(frontier, config=PartitionConfig()):
    n = len(frontier) - 1
    if n < 2:
        return [0.0] * (n + 1), [0.0] * (n + 1)
    values = frontier[1:n]
    median = max(1, statistics.median(values))
    valleys = [0.0] * (n + 1)
    r = config.valley_radius
    padded = [values[0]] * r + values + [values[-1]] * r
    prefix = [0.0]
    for v in padded:
        prefix.append(prefix[-1] + v)
    for c in range(1, n):
        left = frontier[max(1, c - 1)]
        right = frontier[min(n - 1, c + 1)]
        if frontier[c] <= left and frontier[c] < right:
            mean = (prefix[c - 1 + 2 * r + 1] - prefix[c - 1]) / (2 * r + 1)
            valleys[c] = max(0, 1 - frontier[c] / max(1, mean))
    costs = [frontier[c] / median - config.valley_weight * valleys[c] for c in range(n + 1)]
    costs[0] = costs[n] = 0
    return costs, valleys


def partition_ranges(frontier, config=PartitionConfig(), *, quadratic_reference=False):
    """Unconstrained W1+W2+W3 DP, monotone lower hull; O(N) arithmetic ops.

    There is deliberately no hard width/size constraint in this recurrence.
    Local rewrite work is independently resource-limited. The quadratic oracle
    is used only to test planning optimality, never to prove rewrite optimality.
    """
    n = len(frontier) - 1
    if n < 0:
        raise ValueError("frontier must include endpoint zero")
    if not all(math.isfinite(v) and v >= -1e-9 for v in frontier):
        raise ValueError("invalid frontier")
    if (
        config.overhead < 0
        or config.work_weight <= 0
        or config.work_scale <= 0
        or config.valley_weight < 0
        or config.valley_radius < 1
    ):
        raise ValueError("invalid DP configuration")
    if not n:
        return [], dict(score=0, cuts=[], valleys=[])
    q, valleys = cut_costs(frontier, config)
    k = config.work_weight / config.work_scale**2
    d = [0.0] * (n + 1)
    previous = [0] * (n + 1)
    hull = deque([(0, 0.0, 0.0)])
    value = lambda line, x: line[1] * x + line[2]
    for e in range(1, n + 1):
        if quadratic_reference:
            cost, s = min(((d[s] + k * (e - s) ** 2, -s) for s in range(e)))
            s = -s
        else:
            while len(hull) > 1 and value(hull[1], e) <= value(hull[0], e):
                hull.popleft()
            s = hull[0][0]
            cost = d[s] + k * (e - s) ** 2
        d[e] = cost + config.overhead + q[e]
        previous[e] = s
        line = (e, -2 * k * e, d[e] + k * e * e)
        while len(hull) > 1:
            a, b = hull[-2], hull[-1]
            if (b[2] - a[2]) * (b[1] - line[1]) >= (line[2] - b[2]) * (a[1] - b[1]):
                hull.pop()
            else:
                break
        hull.append(line)
    ranges = []
    e = n
    while e:
        s = previous[e]
        ranges.append((s, e))
        e = s
    ranges.reverse()
    return ranges, dict(
        score=d[n] + config.valley_weight * sum(valleys),
        cuts=[e for s, e in ranges[:-1]],
        cut_costs=q,
        valleys=valleys,
        arithmetic="float64",
        hard_size_constraints=False,
    )


def plan(dag, method="dp", config=PartitionConfig(), fixed_size=32):
    features = frontiers(dag, config)
    n = len(dag.nodes)
    if method == "whole":
        ranges = [(0, n)] if n else []
        audit = {}
    elif method == "fixed":
        ranges = [(s, min(s + fixed_size, n)) for s in range(0, n, fixed_size)]
        audit = {}
    elif method == "dp":
        ranges, audit = partition_ranges(features["local_dependency_frontier"], config)
    else:
        raise ValueError("unknown partition method")
    blocks = []
    for i, (s, e) in enumerate(ranges):
        ids = dag.order[s:e]
        selected = set(ids)
        ports = sorted({q for g in ids for q in dag.by_id[g].qubits})
        interface = []
        for q in ports:
            on_wire = [g for g in ids if q in dag.by_id[g].qubits]
            first, last = on_wire[0], on_wire[-1]
            incoming = dag.prev.get((first, q))
            outgoing = dag.next.get((last, q))
            assert incoming not in selected and outgoing not in selected
            interface.append(
                dict(
                    qubit=q, input_from=incoming, output_to=outgoing, final_output=outgoing is None
                )
            )
        blocks.append(
            dict(id=i, start=s, end=e, gate_ids=list(ids), ports=ports, wire_interface=interface)
        )
    return dict(
        method=method, topological_order=list(dag.order), blocks=blocks, features=features, dp=audit
    )
