"""Greedy pair-boundary rewriting with a fixed concrete rule catalog."""
from collections import defaultdict
from dataclasses import dataclass
from time import perf_counter

from .model import param_equal
from .overlap import _replace
from .pair import _Frontier, structural_peel


@dataclass(frozen=True)
class Rule:
    cid: str
    source: object
    target: object
    anchor: tuple


def boundary_index(library):
    """Index fully bound source anchors and possible target heads/tails."""
    index = defaultdict(list)
    for cls in library.classes:
        members = [m for m in cls.members if not any(g.params for g in m.dag.nodes)]
        for head in (True, False):
            def ends(m):
                parents = m.dag.predecessors if head else m.dag.successors
                return [g for g in m.dag.nodes if not parents[g.id]]
            for source in members:
                for gate in ends(source):
                    if len(gate.qubits) != cls.num_qubits:
                        continue
                    for target in members:
                        if target.id == source.id:
                            continue
                        for op in sorted({g.op for g in ends(target)}):
                            index[head,gate.op,op].append(Rule(cls.id,source,target,gate.qubits))
    return index


def consume(pattern, circuit, front, ports, head):
    pos = {q:front[q] for q in ports}
    order = pattern.order if head else reversed(pattern.order)
    deps = pattern.predecessors if head else pattern.successors
    following = circuit.next if head else circuit.prev
    matched = {}
    for gid in order:
        if any(p not in matched for p in deps[gid]):
            continue
        gate = pattern.by_id[gid]
        qs = tuple(ports[q] for q in gate.qubits)
        actual = pos[qs[0]]
        if actual is None or any(pos[q] != actual for q in qs):
            continue
        other = circuit.by_id[actual]
        if other.op != gate.op or other.qubits != qs or len(other.params) != len(gate.params):
            continue
        if not all(param_equal(a,b) for a,b in zip(other.params,gate.params)):
            continue
        matched[gid] = actual
        for q in qs:
            pos[q] = following.get((actual,q))
    return tuple(matched.values())


def guided_pair(a,b,index,*,prefix_qubits,suffix_qubits,both=True,seconds=.08,max_steps=64):
    """Input DAGs already share a coordinate system and have been structurally peeled."""
    deadline = perf_counter()+seconds
    dags = [a,b]
    events = []
    trials = 0
    for _ in range(max_steps):
        fronts = [_Frontier(d) for d in dags]
        best = None
        for side in (0,1) if both else (0,):
            src,dst = dags[side],dags[1-side]
            for head,allowed in ((True,prefix_qubits),(False,suffix_qubits)):
                f = fronts[side].head if head else fronts[side].tail
                t = fronts[1-side].head if head else fronts[1-side].tail
                for gid in dict.fromkeys(f):
                    if gid is None:
                        continue
                    gate = src.by_id[gid]
                    if any(q not in allowed or f[q]!=gid for q in gate.qubits):
                        continue
                    ops = {dst.by_id[t[q]].op for q in gate.qubits if t[q] is not None}
                    for op in sorted(ops):
                        for rule in index.get((head,gate.op,op),()):
                            if perf_counter()>=deadline:
                                return (*dags,events,trials,'time_limit')
                            assignments = [gate.qubits]
                            if gate.op=='ccx' and len(gate.qubits)==3:
                                x,y,z = gate.qubits
                                assignments.append((y,x,z))
                            for assignment in assignments:
                                ports = tuple(assignment[rule.anchor.index(i)] for i in range(len(assignment)))
                                # A CCX may exchange controls for a one-gate LHS only.
                                if assignment!=gate.qubits:
                                    if len(rule.source.dag.nodes)!=1 or gate.params:
                                        continue
                                    consumed = (gid,)
                                else:
                                    consumed = consume(rule.source.dag,src,f,ports,head)
                                if len(consumed)!=len(rule.source.dag.nodes):
                                    continue
                                trials+=1
                                hits = consume(rule.target.dag,dst,t,ports,head)
                                gain = len(consumed)-len(rule.target.dag.nodes)+2*len(hits)
                                if hits and gain>0 and (best is None or gain>best[0]):
                                    best = gain,side,head,rule,ports,consumed
        if best is None:
            return (*dags,events,trials,'no_gain')
        gain,side,head,rule,ports,consumed = best
        size = sum(len(d.nodes) for d in dags)
        dags[side],_ = _replace(dags[side],consumed,rule.target,ports,{},'@guided:')
        peel = structural_peel(*dags,prefix_qubits=prefix_qubits,suffix_qubits=suffix_qubits)
        dags = [peel['left'],peel['right']]
        net = size-sum(len(d.nodes) for d in dags)
        assert net>=gain
        events.append(dict(circuit='AB'[side],boundary='prefix' if head else 'suffix',
                           class_id=rule.cid,source=rule.source.id,target=rule.target.id,
                           wires=ports,consumed=consumed,net=net,peeled=peel['removed']))
    return (*dags,events,trials,'step_limit')


def contraction_index(library):
    """Index verified many-to-one contractions by the desired one-gate operation."""
    index = defaultdict(list)
    for cls in library.classes:
        for member in cls.members:
            if len(member.dag.nodes) != 1:
                continue
            goal = member.dag.nodes[0]
            if goal.params or len(goal.qubits) != cls.num_qubits:
                continue
            for block in cls.members:
                if len(block.dag.nodes) <= 1 or any(g.params for g in block.dag.nodes):
                    continue
                index[goal.op, len(goal.qubits)].append(Rule(cls.id, member, block, goal.qubits))
    return index


def _assignments(gate, rule):
    ports = gate.qubits
    yield tuple(ports[rule.anchor.index(i)] for i in range(len(ports)))
    if gate.op == 'ccx' and len(ports) == 3:
        swapped = (ports[1], ports[0], ports[2])
        yield tuple(swapped[rule.anchor.index(i)] for i in range(3))


def _read_block(rule, ports, dag, frontier, head, nested_index):
    """Walk B without mutation. A partial read is diagnostic evidence only."""
    pos = {q: frontier[q] for q in ports}
    following = dag.next if head else dag.prev
    pattern = rule.target.dag
    order = pattern.order if head else reversed(pattern.order)
    deps = pattern.predecessors if head else pattern.successors
    matched, consumed, folds = set(), [], []
    for gid in order:
        if any(p not in matched for p in deps[gid]):
            continue
        gate = pattern.by_id[gid]
        wires = tuple(ports[q] for q in gate.qubits)
        first = pos[wires[0]]
        direct = first is not None and all(pos[q] == first for q in wires)
        if direct:
            actual = dag.by_id[first]
            direct = actual.op == gate.op and actual.qubits == wires and not actual.params
        if direct:
            ids = (first,)
        else:
            ids = ()
            for inner in nested_index.get((gate.op,len(wires)), ()):
                local = tuple(wires[inner.anchor.index(i)] for i in range(len(wires)))
                trial = consume(inner.target.dag, dag, pos, local, head)
                if len(trial) == len(inner.target.dag.nodes):
                    ids = trial
                    folds.append(dict(class_id=inner.cid, block=inner.target.id, goal=inner.source.id,
                                      wires=local, gates=trial))
                    break
            if not ids:
                continue
        for actual_id in ids:
            for q in dag.by_id[actual_id].qubits:
                pos[q] = following.get((actual_id,q))
        consumed.extend(ids)
        matched.add(gid)
    return consumed, folds, len(matched)


def lift_b_to_a(a,b,index,*,prefix_qubits,suffix_qubits,nested=False,seconds=.08,max_steps=64):
    """Use A's boundary gates as goals. Only delete certified whole blocks from B."""
    from collections import Counter
    from .pair import _peel

    deadline = perf_counter()+seconds
    events = []
    stats = Counter()
    distinct = set()
    for _ in range(max_steps):
        fronts = [_Frontier(d) for d in (a,b)]
        best = None
        for head,allowed in ((True,prefix_qubits),(False,suffix_qubits)):
            af,bf = [f.head if head else f.tail for f in fronts]
            for gid in dict.fromkeys(af):
                if gid is None:
                    continue
                g = a.by_id[gid]
                if g.params or any(q not in allowed or af[q]!=gid for q in g.qubits):
                    continue
                for rule in index.get((g.op,len(g.qubits)),()):
                    for ports in _assignments(g,rule):
                        if perf_counter()>=deadline:
                            return a,b,events,dict(stats),'time_limit'
                        ids,folds,num = _read_block(rule,ports,b,bf,head,index if nested else {})
                        stats['trials'] += 1
                        if num:
                            distinct.add((gid,head))
                            stats['distinct_partial_or_complete_anchors'] = len(distinct)
                        stats['best_partial_percent'] = max(stats['best_partial_percent'],
                                                           100*num//len(rule.target.dag.nodes))
                        if num==len(rule.target.dag.nodes) and (best is None or len(ids)>len(best[3])):
                            best = (head,gid,rule,ids,ports,folds)
        if best is None:
            return a,b,events,dict(stats),'no_complete_block'
        head,gid,rule,ids,ports,folds = best
        fronts[0].remove([gid])
        fronts[1].remove(ids)
        trace = []
        _peel(*fronts,trace,prefix_qubits,suffix_qubits)
        extra = 2*sum(len(t['gate_pairs']) for t in trace)
        a,b = [f.snapshot() for f in fronts]
        events.append(dict(boundary='prefix' if head else 'suffix',class_id=rule.cid,
                           goal=rule.source.id,block=rule.target.id,wires=ports,
                           a_gate=gid,b_gates=ids,folds=folds,structural=trace,
                           peeled=1+len(ids)+extra,net=1+len(ids)+extra))
    return a,b,events,dict(stats),'step_limit'
