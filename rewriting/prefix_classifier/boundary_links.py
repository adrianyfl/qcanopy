"""Target-guided, fixed-library boundary links with optional partial consumption.

The catalog never grows. A one-gate occurrence points to a supplied member;
matching consumes a predecessor/successor-closed portion of that member and the
other circuit's boundary. Only its unmatched remainder is emitted on commit.
This is finite proof-directed extraction, not equality saturation or synthesis.
"""
from collections import Counter,defaultdict,deque
from dataclasses import dataclass
from functools import lru_cache
import math
from time import perf_counter

from .compiler_match import atom_key
from .guided import Rule,_assignments
from .inverse import cancel_inverses,replay_inverse_certificate
from .model import CircuitDAG,Variable,canonical_json,digest,param_json
from .pair import _Frontier


@lru_cache(maxsize=65536)
def _atom(op,params):
    from .model import Gate
    return atom_key(Gate('',op,(),params))


def _key(gate):return _atom(gate.op,gate.params)


class BoundaryRuleIndex:
    """Reusable index of trusted concrete members, retaining class witnesses."""
    def __init__(self,library,max_qubits=3,max_member_gates=32):
        self.library=library;self.index=defaultdict(list);self.by_witness={};seen=set();self.rule_count=0
        for cls in library.classes:
            if cls.num_qubits>max_qubits:continue
            members=[m for m in cls.members if len(m.dag.nodes)<=max_member_gates and not any(
                isinstance(p,Variable) for g in m.dag.nodes for p in g.params)]
            for goal in members:
                if len(goal.dag.nodes)!=1:continue
                gate=goal.dag.nodes[0]
                if len(gate.qubits)!=cls.num_qubits:continue
                for member in members:
                    if member.id==goal.id:continue
                    key=(_key(gate),cls.num_qubits)
                    # Identical concrete members can occur in multiple catalogs.
                    # Gate IDs are canonical within these templates; deduplication
                    # is conservative and never identifies different operators.
                    payload=canonical_json(member.dag.to_dict())
                    unique=(key,gate.qubits,payload)
                    if unique in seen:continue
                    rule=Rule(cls.id,goal,member,gate.qubits)
                    seen.add(unique);self.index[key].append(rule);self.by_witness[cls.id,goal.id,member.id]=rule;self.rule_count+=1
        for rules in self.index.values():rules.sort(key=lambda r:(len(r.target.dag.nodes),r.cid,r.target.id))


@dataclass
class _Budget:
    deadline:float
    attempts:int=0
    reads:int=0
    max_attempts:int=200000
    max_reads:int=1000000

    def expired(self):
        return self.attempts>=self.max_attempts or self.reads>=self.max_reads or perf_counter()>=self.deadline


def _read(pattern,dag,frontier,ports,head,index,budget,nesting=0,active=None):
    positions={q:frontier[q] for q in ports};following=dag.next if head else dag.prev
    order=pattern.order if head else tuple(reversed(pattern.order))
    deps=pattern.predecessors if head else pattern.successors
    matched={};consumed=[];folds=[]
    for gid in order:
        if budget.expired():break
        if any(p not in matched for p in deps[gid]):continue
        expected=pattern.by_id[gid];qs=tuple(ports[q] for q in expected.qubits)
        actual=positions[qs[0]];budget.reads+=1
        direct=actual is not None and (active is None or actual in active) and all(positions[q]==actual for q in qs)
        if direct:
            gate=dag.by_id[actual]
            direct=gate.qubits==qs and _key(gate)==_key(expected)
        ids=(actual,) if direct else ()
        if not ids and nesting and len(qs)==1:
            for rule in index.index.get((_key(expected),1),()):
                if budget.expired():break
                if len(rule.target.dag.nodes)>8:continue
                budget.attempts+=1
                inner=_read(rule.target.dag,dag,positions,qs,head,index,budget,0,active)
                if len(inner['matched'])==len(rule.target.dag.nodes):
                    ids=tuple(inner['actual'])
                    folds.append(dict(template_gate=gid,class_id=rule.cid,member_id=rule.target.id,actual_gate_ids=ids))
                    break
        if not ids:continue
        matched[gid]=list(ids);consumed.extend(ids)
        for actual_id in ids:
            for q in dag.by_id[actual_id].qubits:
                nxt=following.get((actual_id,q));positions[q]=nxt if active is None or nxt in active else None
    assert len(consumed)==len(set(consumed))
    return dict(matched=matched,actual=consumed,folds=folds)


def _splice(dag,gid,rule,ports,remaining,serial):
    """Replace a single boundary gate; omitted ports retain their identity wire."""
    data=dag.to_dict();nodes=[];edges=[];last={};created=[]
    prefix=f'@link{serial}:'
    while any(g.startswith(prefix) for g in dag.by_id):prefix+='x'
    ordered=[]
    for old in dag.order:
        if old!=gid:ordered.append(dag.by_id[old]);continue
        from .model import Gate
        for mid in rule.target.dag.order:
            if mid not in remaining:continue
            gate=rule.target.dag.by_id[mid];newid=prefix+mid;created.append(newid)
            ordered.append(Gate(newid,gate.op,tuple(ports[q] for q in gate.qubits),gate.params))
    for g in ordered:
        nodes.append(dict(id=g.id,op=g.op,qubits=list(g.qubits),params=[param_json(p) for p in g.params]))
        for q in g.qubits:
            if q in last:edges.append(dict(source=last[q],target=g.id,qubit=q))
            last[q]=g.id
    data.update(nodes=nodes,edges=edges)
    return CircuitDAG.from_dict(data),created


def _peel(a,b,trace,prefix_qubits,suffix_qubits):
    count=0
    for head,mask in ((True,prefix_qubits),(False,suffix_qubits)):
        aa,bb=(a.head,b.head) if head else (a.tail,b.tail);todo=deque(range(a.dag.num_qubits));pairs=[]
        while todo:
            q=todo.popleft();x,y=aa[q],bb[q]
            if x is None or y is None:continue
            ga,gb=a.dag.by_id[x],b.dag.by_id[y]
            if not set(ga.qubits)<=mask or ga.qubits!=gb.qubits:continue
            if any(aa[w]!=x or bb[w]!=y for w in ga.qubits):continue
            if _key(ga)!=_key(gb):continue
            a.remove([x]);b.remove([y]);pairs.append([x,y]);todo.extend(ga.qubits);count+=2
        if pairs:trace.append(dict(kind='boundary_atoms',side='prefix' if head else 'suffix',gate_pairs=pairs))
    return count


def match_boundary_links(left,right,index,*,allow_partial=False,allow_nested=False,
                         seconds=.05,max_steps=256,max_attempts=200000,max_reads=1000000,
                         prefix_qubits=None,suffix_qubits=None,enable_inverse=True):
    """Return a conservative residual pair and replayable fixed-member links.

    Only left is virtually rewritten toward right. Both boundary directions are
    supported. Every committed link strictly decreases combined residual gates.
    Small canonical aliases are the exact conventions in compiler_match.atom_key.
    Approximate parameter normalization is an explicit caller-owned input step.
    """
    if left.num_qubits!=right.num_qubits:raise ValueError('pair qubit counts differ')
    if not math.isfinite(seconds) or seconds<=0 or max_steps<1 or max_attempts<1 or max_reads<1:raise ValueError('positive search limits required')
    n=left.num_qubits
    masks=[set(range(n)) if v is None else set(v) for v in (prefix_qubits,suffix_qubits)]
    if any(type(q) is not int or not 0<=q<n for v in masks for q in v):raise ValueError('invalid boundary mask')
    started=perf_counter();budget=_Budget(started+seconds,max_attempts=max_attempts,max_reads=max_reads)
    a,b=left,right;proof=[];stats=Counter();stop='no_positive_link'
    # Only boundary segments of B are subsequently deleted, so surviving wire
    # adjacency in B never changes. Its complete inverse pass is needed once.
    # Keep B as a frontier view instead of rebuilding a large DAG after each link.
    if enable_inverse:
        inv=cancel_inverses(b)
        if inv.witnesses:
            proof.append(dict(kind='inverse_identity',circuit='B',certificate=inv.to_dict(include_core=False)))
            b=inv.core_dag
    bf=_Frontier(b)
    for step in range(max_steps):
        af=_Frontier(a)
        if _peel(af,bf,proof,*masks):a=af.snapshot()
        if not a.nodes and not bf.active:stop='proved';break
        if enable_inverse:
            inv=cancel_inverses(a)
            if inv.witnesses:
                proof.append(dict(kind='inverse_identity',circuit='A',certificate=inv.to_dict(include_core=False)))
                a=inv.core_dag;continue
        if budget.expired():stop='budget_limit';break
        af=_Frontier(a);best=None
        for head,mask in ((True,masks[0]),(False,masks[1])):
            source=af.head if head else af.tail;target=bf.head if head else bf.tail
            for gid in dict.fromkeys(source):
                if gid is None:continue
                gate=a.by_id[gid]
                if not set(gate.qubits)<=mask or any(source[q]!=gid for q in gate.qubits):continue
                for rule in index.index.get((_key(gate),len(gate.qubits)),()):
                    if budget.expired():break
                    for ports in _assignments(gate,rule):
                        if budget.expired():break
                        budget.attempts+=1
                        view=_read(rule.target.dag,bf.dag,target,ports,head,index,budget,1 if allow_nested else 0,bf.active)
                        matched=set(view['matched']);remaining=set(rule.target.dag.by_id)-matched
                        if not matched or remaining and not allow_partial:continue
                        gain=1+len(view['actual'])-len(remaining)
                        if gain<=0:continue
                        score=(gain,len(view['actual']),-len(remaining))
                        if best is None or score>best[0]:best=(score,gid,rule,ports,head,view,remaining)
        if best is None:
            if budget.expired():stop='budget_limit'
            break
        score,gid,rule,ports,head,view,remaining=best
        before=len(a.nodes)+len(bf.active)
        a,created=_splice(a,gid,rule,ports,remaining,step)
        bf.remove(view['actual'])
        gain=before-len(a.nodes)-len(bf.active);assert gain==score[0] and gain>0
        proof.append(dict(kind='boundary_link',side='prefix' if head else 'suffix',source_gate=gid,
            class_id=rule.cid,source_member=rule.source.id,alternative_member=rule.target.id,qubit_map=list(ports),
            template_to_actual=view['matched'],folds=view['folds'],remaining_template_gates=sorted(remaining),
            emitted_gate_ids=created,net_removed=gain,serial=step))
        stats['links']+=1;stats['partial_links']+=bool(remaining);stats['nested_folds']+=len(view['folds'])
    else:stop='step_limit'
    b=bf.snapshot()
    return dict(strategy='boundary_guided_fixed_library',verdict='equivalent_up_to_global_phase' if not a.nodes and not b.nodes else 'inconclusive',
        residual_left=a.to_dict(),residual_right=b.to_dict(),proof=proof,
        input_fingerprints=[digest(left.to_dict()),digest(right.to_dict())],
        boundary_masks=[sorted(v) for v in masks],
        statistics=dict(stats,attempts=budget.attempts,gate_reads=budget.reads,rules=index.rule_count,
                        stop_reason=stop,seconds=perf_counter()-started),
        semantics='Fixed class/member definitions; exact atom keys and supplied equivalences. Partial boundary links emit only unmatched member gates; no e-graph or numerical oracle. Each committed link has positive net gate reduction.')


def replay_boundary_links(left,right,index,result,*,prefix_qubits=None,suffix_qubits=None):
    """Check links from recorded members/cuts, independently of search ranking.

    Verification needs neither a simulator nor an equivalence oracle. It checks
    exact atom conventions, template closure, nested class membership and all
    chronological wire adjacencies. A different valid representative is not
    accepted in place of the precise recorded witness.
    """
    try:
        if result['input_fingerprints']!=[digest(left.to_dict()),digest(right.to_dict())]:return False
        n=left.num_qubits;masks=[set(range(n)) if m is None else set(m) for m in (prefix_qubits,suffix_qubits)]
        if result['boundary_masks']!=[sorted(m) for m in masks]:return False
        a,b=left,right
        for entry in result['proof']:
            if entry['kind']=='inverse_identity':
                d=a if entry['circuit']=='A' else b
                if not replay_inverse_certificate(d,entry['certificate']):return False
                inv=cancel_inverses(d)
                if inv.to_dict(include_core=False)!=entry['certificate']:return False
                if entry['circuit']=='A':a=inv.core_dag
                else:b=inv.core_dag
                continue
            head=entry['side']=='prefix';mask=masks[0 if head else 1];af,bf=_Frontier(a),_Frontier(b)
            front_a=af.head if head else af.tail;front_b=bf.head if head else bf.tail
            if entry['kind']=='boundary_atoms':
                for x,y in entry['gate_pairs']:
                    ga,gb=a.by_id[x],b.by_id[y]
                    if ga.qubits!=gb.qubits or atom_key(ga)!=atom_key(gb) or not set(ga.qubits)<=mask:return False
                    if any(front_a[q]!=x or front_b[q]!=y for q in ga.qubits):return False
                    af.remove([x]);bf.remove([y])
                a,b=af.snapshot(),bf.snapshot();continue
            if entry['kind']!='boundary_link':return False
            rule=index.by_witness[entry['class_id'],entry['source_member'],entry['alternative_member']]
            gid=entry['source_gate'];gate=a.by_id[gid];ports=tuple(entry['qubit_map'])
            if atom_key(gate)!=atom_key(rule.source.dag.nodes[0]):return False
            if ports not in tuple(_assignments(gate,rule)) or not set(ports)<=mask:return False
            if any(front_a[q]!=gid for q in gate.qubits):return False
            pattern=rule.target.dag;mapping=entry['template_to_actual'];matched=set(mapping)
            remaining=set(pattern.by_id)-matched
            if sorted(remaining)!=entry['remaining_template_gates'] or not matched:return False
            deps=pattern.predecessors if head else pattern.successors
            if any(p not in matched for g in matched for p in deps[g]):return False
            pos={q:front_b[q] for q in ports};following=b.next if head else b.prev
            consumed=[];folds={f['template_gate']:f for f in entry['folds']}
            order=pattern.order if head else tuple(reversed(pattern.order))
            for mid in order:
                if mid not in matched:continue
                expected=pattern.by_id[mid];qs=tuple(ports[q] for q in expected.qubits);ids=mapping[mid]
                if mid in folds:
                    fold=folds[mid];cls=next(c for c in index.library.classes if c.id==fold['class_id'])
                    member=next(m for m in cls.members if m.id==fold['member_id'])
                    if cls.num_qubits!=1 or list(fold['actual_gate_ids'])!=ids:return False
                    if not any(len(m.dag.nodes)==1 and atom_key(m.dag.nodes[0])==atom_key(expected) for m in cls.members):return False
                    view=_read(member.dag,b,pos,qs,head,index,_Budget(perf_counter()+10),0)
                    if len(view['matched'])!=len(member.dag.nodes) or view['actual']!=ids:return False
                else:
                    if len(ids)!=1:return False
                    other=b.by_id[ids[0]]
                    if other.qubits!=qs or atom_key(other)!=atom_key(expected):return False
                    if any(pos[q]!=ids[0] for q in qs):return False
                for x in ids:
                    if x in consumed:return False
                    consumed.append(x)
                    for q in b.by_id[x].qubits:pos[q]=following.get((x,q))
            before=len(a.nodes)+len(b.nodes)
            a,created=_splice(a,gid,rule,ports,remaining,entry['serial']);bf.remove(consumed);b=bf.snapshot()
            if created!=entry['emitted_gate_ids'] or before-len(a.nodes)-len(b.nodes)!=entry['net_removed'] or entry['net_removed']<=0:return False
        return a.to_dict()==result['residual_left'] and b.to_dict()==result['residual_right']
    except (KeyError,ValueError,TypeError,StopIteration,AssertionError):return False
