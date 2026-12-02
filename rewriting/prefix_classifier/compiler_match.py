"""Exact concrete compiler templates with optional one-layer sub-block matching."""
from collections import Counter, defaultdict
from fractions import Fraction
from time import perf_counter

from .guided import Rule, _assignments
from .inverse import angle_key
from .model import Variable, param_key
from .pair import _Frontier, _peel


def phase_key(value):
    """Retain literal rationals and reduce only the symbolic pi component modulo 2pi."""
    key = angle_key(value)
    if key is None:
        return ('literal', type(value).__name__, str(value))
    terms = dict(key)
    pi = terms.pop('pi', Fraction(0)) + terms.pop('π', Fraction(0))
    pi %= 2
    if pi:
        terms['pi'] = pi
    return tuple(sorted(terms.items()))


def atom_key(gate):
    op, params = gate.op, gate.params
    phases = {'id': 0, 't': 'pi/4', 'tdg': '-pi/4', 's': 'pi/2',
              'sdg': '-pi/2', 'z': 'pi'}
    if op in phases and not params:
        return 'p', (phase_key(phases[op]),)
    if op == 'p' and len(params) == 1:
        return op, (phase_key(params[0]),)
    if op == 'h' and not params:
        return 'u2', (phase_key(0), phase_key('pi'))
    if op == 'u2' and len(params) == 2:
        return op, tuple(phase_key(p) for p in params)
    # U(pi/2, phi, lam) and U2(phi, lam) are exactly identical.
    if op == 'u' and len(params) == 3 and angle_key(params[0]) == angle_key('pi/2'):
        return 'u2', tuple(phase_key(p) for p in params[1:])
    return op, tuple(param_key(p) for p in params)


def compiler_index(library):
    index = defaultdict(list)
    for cls in library.classes:
        concrete = [m for m in cls.members if not any(
            isinstance(p, Variable) for g in m.dag.nodes for p in g.params)]
        for goal in concrete:
            if len(goal.dag.nodes) != 1:
                continue
            gate = goal.dag.nodes[0]
            if len(gate.qubits) != cls.num_qubits:
                continue
            for block in concrete:
                if len(block.dag.nodes) > 1:
                    index[atom_key(gate), len(gate.qubits)].append(
                        Rule(cls.id, goal, block, gate.qubits))
    return index


def read_template(pattern, dag, frontier, ports, head, nested_index):
    positions = {q: frontier[q] for q in ports}
    following = dag.next if head else dag.prev
    order = pattern.order if head else tuple(reversed(pattern.order))
    deps = pattern.predecessors if head else pattern.successors
    matched, consumed, folds = set(), [], []
    for gid in order:
        if any(p not in matched for p in deps[gid]):
            continue
        gate = pattern.by_id[gid]
        wires = tuple(ports[q] for q in gate.qubits)
        actual = positions[wires[0]]
        direct = actual is not None and all(positions[q] == actual for q in wires)
        if direct:
            other = dag.by_id[actual]
            direct = other.qubits == wires and atom_key(other) == atom_key(gate)
        ids = (actual,) if direct else ()
        if not direct and len(wires) == 1:
            for rule in nested_index.get((atom_key(gate), 1), ()):
                if len(rule.target.dag.nodes) > 8:
                    continue
                local = (wires[0],)
                trial, _, count = read_template(rule.target.dag, dag, positions, local, head, {})
                if count == len(rule.target.dag.nodes):
                    ids = tuple(trial)
                    folds.append(dict(class_id=rule.cid, member=rule.target.id, gates=ids))
                    break
        if not ids:
            continue
        for actual_id in ids:
            for q in dag.by_id[actual_id].qubits:
                positions[q] = following.get((actual_id, q))
        consumed.extend(ids)
        matched.add(gid)
    return consumed, folds, len(matched)


def compiler_lift(a, b, index, *, prefix_qubits, suffix_qubits, nested=False,
                  seconds=.08, max_steps=64):
    deadline = perf_counter() + seconds
    stats, events = Counter(), []
    for _ in range(max_steps):
        fronts = [_Frontier(d) for d in (a, b)]
        best = None
        for head, mask in ((True, prefix_qubits), (False, suffix_qubits)):
            af, bf = [(f.head if head else f.tail) for f in fronts]
            for gid in dict.fromkeys(af):
                if gid is None:
                    continue
                gate = a.by_id[gid]
                if any(q not in mask or af[q] != gid for q in gate.qubits):
                    continue
                for rule in index.get((atom_key(gate), len(gate.qubits)), ()):
                    for ports in _assignments(gate, rule):
                        if perf_counter() >= deadline:
                            return a, b, events, dict(stats), 'time_limit'
                        ids, folds, count = read_template(rule.target.dag, b, bf, ports, head,
                                                         index if nested else {})
                        stats['trials'] += 1
                        stats['best_partial_percent'] = max(stats['best_partial_percent'],
                                                           100 * count // len(rule.target.dag.nodes))
                        if count == len(rule.target.dag.nodes) and (best is None or len(ids) > len(best[2])):
                            best = gid, rule, ids, folds, ports, head
        if best is None:
            return a, b, events, dict(stats), 'no_complete_block'
        gid, rule, ids, folds, ports, head = best
        fronts[0].remove([gid])
        fronts[1].remove(ids)
        trace = []
        _peel(*fronts, trace, prefix_qubits, suffix_qubits)
        a, b = [f.snapshot() for f in fronts]
        extra = 2 * sum(len(t['gate_pairs']) for t in trace)
        events.append(dict(class_id=rule.cid, member=rule.target.id, a_gate=gid, b_gates=ids,
                           folds=folds, wires=ports, boundary='prefix' if head else 'suffix',
                           net=1 + len(ids) + extra, structural=trace))
    return a, b, events, dict(stats), 'step_limit'
