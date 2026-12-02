"""Bounded, phase-preserving local-prefix planning for one zero-input circuit.

No simulator runs here. Candidate components are causal downsets; chosen blocks
are wire-disjoint. Exact interned DAG tuples resolve hash collisions before states
can share a cache key. Expensive equivalence matching is
lazy and restricted to a few local windows.
"""
from collections import defaultdict
from dataclasses import asdict, dataclass, replace
import heapq
import math
from pathlib import Path
import time

from .model import CircuitDAG, ClassLibrary, InputError, canonical_json, digest, load_library, param_json, param_key, canonical_param_json
from .swaps import remove_swaps

EXACT_LIBRARY = Path(__file__).resolve().parents[1] / 'rules/verified/classes.exact.json'

@dataclass(frozen=True)
class ReuseLimits:
    max_qubits: int = 4
    max_gates: int = 128
    max_candidates: int = 4096
    discovery_seconds: float = .15
    semantic_seconds: float = .05
    max_semantic_windows: int = 2

    def validate(self):
        for name in ('max_qubits','max_gates','max_candidates','max_semantic_windows'):
            if type(getattr(self,name)) is not int or getattr(self,name)<1:
                raise InputError('invalid reuse limit: '+name)
        if self.max_qubits>4 or self.max_gates>256:
            raise InputError('reuse v1 supports at most 4 qubits / 256 gates per block')
        for name in ('discovery_seconds','semantic_seconds'):
            x=getattr(self,name)
            if type(x) not in (int,float) or not math.isfinite(x) or x<=0:
                raise InputError('invalid reuse time limit: '+name)

@dataclass(frozen=True)
class ReuseCost:
    # Rounded CPU estimates from the first attribution run, not a GPU model.
    dense_seconds_per_weighted_amplitude: float = 1e-9
    tensor_seconds_per_amplitude_block: float = 1.2e-9
    restore_seconds_per_amplitude_wire: float = 2.1e-10
    minimum_gain_seconds: float = .05
    cold_library_seconds: float = .12
    handoff_fixed_seconds: float = .0005
    handoff_seconds_per_gate: float = 2e-6
    cache_lookup_seconds: float = 1e-7
    cache_copy_seconds_per_amplitude: float = 1e-9

    def validate(self):
        for name,x in asdict(self).items():
            if type(x) not in (int,float) or not math.isfinite(x) or x<0:
                raise InputError('invalid cost coefficient: '+name)
        if self.dense_seconds_per_weighted_amplitude==0:
            raise InputError('dense cost must be positive')


@dataclass(frozen=True)
class ReuseEntryCost:
    """Cold JSON/RPC estimate for an external C++ caller, calibrated on v1 only."""
    startup_seconds: float = .045
    seconds_per_input_gate: float = 16e-6
    uncertainty_factor: float = 1.25
    margin_seconds: float = .020

    def threshold(self,gate_count):
        if type(gate_count) is not int or gate_count<0:raise InputError('invalid input gate count')
        for name,value in asdict(self).items():
            if type(value) not in (int,float) or not math.isfinite(value) or value<0:
                raise InputError('invalid entry cost: '+name)
        if self.uncertainty_factor<1:raise InputError('entry uncertainty factor must be at least one')
        return (self.startup_seconds+self.seconds_per_input_gate*gate_count)*self.uncertainty_factor+self.margin_seconds


def weighted_work(dag,ids):
    return sum(2 if len(dag.by_id[g].qubits)>1 else 1 for g in ids)


def canonical_payload(dag,ids,ports):
    """Full structural witness with FIXED ordered ports, independent of IDs/order."""
    ids=set(ids);position={q:i for i,q in enumerate(ports)}
    labels={g:canonical_json([dag.by_id[g].op,[position[q] for q in dag.by_id[g].qubits],
                              [canonical_param_json(p) for p in dag.by_id[g].params]]) for g in ids}
    degrees={g:len(set(dag.predecessors[g])&ids) for g in ids}
    ready=[(labels[g],g) for g in ids if not degrees[g]];heapq.heapify(ready);sequence=[]
    while ready:
        label,g=heapq.heappop(ready);sequence.append(label)
        for h in dag.successors[g]:
            if h in degrees:
                degrees[h]-=1
                if not degrees[h]:heapq.heappush(ready,(labels[h],h))
    return canonical_json(dict(width=len(ports),gates=sequence))


def discover_prefixes(dag,limits):
    """Emit every small component cut, plus actual pre-interaction/cap endpoints.

    Exact structural node tuples are interned per gate. Rebuild only when
    components merge and local port numbers change. Hash buckets are guarded
    by exact interned DAG signatures, not cryptographic equality assumptions.
    This follows one topological schedule, not every possible downset.
    """
    limits.validate();start=time.perf_counter();stats=dict(cuts_seen=0,structural_hits=0,hash_collisions=0,
        merge_rebuilds=0,stop_reason='completed_bounded_trace',complete_for_bounds=True)
    comps=[dict(ports=(q,),ids=[],tail={q:0},active=True) for q in range(dag.num_qubits)]
    candidates=[];buckets=defaultdict(list);seen=set();blocked=set();intern={}
    def append(c,gid):
        g=dag.by_id[gid];indices={q:i for i,q in enumerate(c['ports'])}
        signature=(g.op,tuple((indices[q],c['tail'][q]) for q in g.qubits),
                   tuple(param_key(p) for p in g.params))
        token=intern.setdefault(signature,len(intern)+1)
        c['ids'].append(gid)
        for q in g.qubits:c['tail'][q]=token
    def emit(c,reason):
        if not c['ids'] or tuple(c['ids']) in seen:return
        if len(candidates)>=limits.max_candidates:
            stats.update(stop_reason='candidate_limit',complete_for_bounds=False);return
        seen.add(tuple(c['ids']));stats['cuts_seen']+=1
        root=(len(c['ports']),tuple(c['tail'][q] for q in c['ports']),len(c['ids']))
        hashkey=digest(root)
        bucket=buckets[hashkey];cachekey=None
        for signature,key in bucket:
            if signature==root:
                cachekey=key;stats['structural_hits']+=1;break
        if cachekey is None:
            if bucket:stats['hash_collisions']+=1
            cachekey='struct:'+hashkey+':'+str(len(bucket));bucket.append((root,cachekey))
        candidates.append(dict(gate_ids=list(c['ids']),qubit_map=list(c['ports']),cache_key=cachekey,
                               kind='structural_prefix',cut=reason,weighted_work=weighted_work(dag,c['ids'])))
    for gid in dag.order:
        if time.perf_counter()-start>limits.discovery_seconds:
            stats.update(stop_reason='discovery_time_limit',complete_for_bounds=False);break
        if len(candidates)>=limits.max_candidates:
            stats.update(stop_reason='candidate_limit',complete_for_bounds=False);break
        gate=dag.by_id[gid];parts=[]
        for q in gate.qubits:
            if all(comps[q] is not c for c in parts):parts.append(comps[q])
        ports=tuple(sorted({q for c in parts for q in c['ports']}))
        length=sum(len(c['ids']) for c in parts)+1
        if any(q in blocked for q in gate.qubits) or len(ports)>limits.max_qubits or length>limits.max_gates:
            for c in parts:emit(c,'before_external_interaction_or_cap')
            # Block only operands of an excluded gate, not the whole component.
            # Other wires may have independent pending prefix gates later in the
            # topological schedule; they can still extend this valid downset.
            blocked.update(gate.qubits)
            continue
        if len(parts)>1:
            for c in parts:emit(c,'before_component_merge')
            merged=dict(ports=ports,ids=[],tail={q:0 for q in ports},active=True)
            ids=sorted((g for c in parts for g in c['ids']),key=dag.rank.__getitem__)
            for old in ids:append(merged,old)
            stats['merge_rebuilds']+=1
        else:merged=parts[0]
        append(merged,gid)
        for q in ports:comps[q]=merged
        emit(merged,'each_actual_cut')
    for c in {id(c):c for c in comps}.values():emit(c,'final_component')
    stats['exact_interned_nodes']=len(intern);stats['collision_guard']='exact_DAG_tuple';stats['candidates']=len(candidates);stats['elapsed_seconds']=time.perf_counter()-start
    return candidates,stats


def select_prefixes(dag,candidates,cost):
    """Cost-first wire-disjoint packing; cache savings break otherwise equal ties."""
    dim=2**dag.num_qubits;unique={};frequency=defaultdict(set)
    for c in candidates:
        unique[(tuple(c['gate_ids']),tuple(c['qubit_map']),c['cache_key'])]=c
        frequency[c['cache_key']].add(tuple(c['qubit_map']))
    scored=[]
    for c in unique.values():
        k=len(c['qubit_map']);work=c.get('weighted_work',weighted_work(dag,c['gate_ids']))
        gain=work*(dim-2**k)*cost.dense_seconds_per_weighted_amplitude-dim*cost.tensor_seconds_per_amplitude_block
        if gain>0:scored.append((gain,c))
    best=[];bestvalue=-1
    for density in (True,False):
        ordered=sorted(scored,key=lambda p:(-p[0]/(len(p[1]['qubit_map']) if density else 1),-p[0],
            -len(frequency[p[1]['cache_key']]),p[1]['cache_key'],p[1]['gate_ids']))
        used=set();chosen=[];value=0
        for gain,c in ordered:
            if used.isdisjoint(c['qubit_map']):chosen.append(c);used.update(c['qubit_map']);value+=gain
        if value>bestvalue:best,bestvalue=chosen,value
    return best


def attach_reuse_prefixes(dag, selected, candidates, cost):
    """Choose shared initial states INSIDE disjoint local execution blocks.

    An execution block can be A followed by a unique continuation. Caching A
    does not push that continuation back into full-state simulation. Each block
    receives at most one cached seed in this bounded greedy implementation.
    Seeds use the same ordered ports as their containing block. Candidate keys
    are exact structural signatures or supplied exact-unitary rule witnesses.
    """
    selected=[dict(c) for c in selected]
    blocks={tuple(c['qubit_map']): i for i,c in enumerate(selected)}
    block_ids=[set(c['gate_ids']) for c in selected]
    full_counts=defaultdict(int)
    for c in selected:full_counts[c['cache_key']]+=1
    groups=defaultdict(dict)
    for candidate in candidates:
        i=blocks.get(tuple(candidate['qubit_map']))
        if i is None or full_counts[selected[i]['cache_key']]>1:continue
        ids=candidate['gate_ids']
        if len(ids)>len(block_ids[i]) or not set(ids)<=block_ids[i]:continue
        groups[candidate['cache_key']][i]=candidate
    available=set(range(len(selected)));chosen=[]
    while available:
        best=None
        for key, occurrences in groups.items():
            entries=sorted((i,c) for i,c in occurrences.items() if i in available)
            if len(entries)<2:continue
            dim=2**len(entries[0][1]['qubit_map'])
            local=[weighted_work(dag,c['gate_ids'])*dim*cost.dense_seconds_per_weighted_amplitude
                   for _,c in entries]
            # Execution visits blocks in this same order: the first supplies A.
            overhead=len(entries)*cost.cache_lookup_seconds+(len(entries)+1)*dim*cost.cache_copy_seconds_per_amplitude
            gain=sum(local)-local[0]-overhead
            if gain<=0:continue
            score=(gain,len(entries),len(entries[0][1]['gate_ids']),key)
            if best is None or score>best[0]:best=(score,key,entries,overhead)
        if best is None:break
        score,key,entries,overhead=best
        for i,c in entries:
            if not dag.boundary(c['gate_ids'])[0]:raise InputError('cached state is not a causal prefix')
            selected[i]['reuse_prefix']=dict(gate_ids=list(c['gate_ids']),qubit_map=list(c['qubit_map']),
                cache_key=key,kind=c['kind'],**({'proof':c['proof']} if 'proof' in c else {}))
            available.remove(i)
        chosen.append(dict(cache_key=key,block_indices=[i for i,_ in entries],
            gates_per_occurrence=[len(c['gate_ids']) for _,c in entries],
            expected_cache_hits=len(entries)-1,estimated_saved_local_seconds=score[0],
            estimated_cache_overhead_seconds=overhead))
    return selected,chosen


def _local_view(dag,c):
    ports=c['qubit_map'];mapping={q:i for i,q in enumerate(ports)};ids=set(c['gate_ids'])
    return CircuitDAG.from_dict(dict(schema='qdag/1',num_qubits=len(ports),global_phase=0,
        nodes=[dict(id=g,op=dag.by_id[g].op,qubits=[mapping[q] for q in dag.by_id[g].qubits],params=[param_json(p) for p in dag.by_id[g].params]) for g in c['gate_ids']],
        edges=[dict(source=a,target=b,qubit=mapping[q]) for a,b,q in dag.edges if a in ids and b in ids]))


def _semantic_candidates(dag,selected,library,limits,enable_overlap,start):
    from .engine import classify,Limits
    from .overlap import OverlapLimits
    from .inverse import cancel_inverses
    from .qcanopy import sequence_to_dag
    def normal_payload(view):
        nodes=[dict(name=view.by_id[g].op,qubits=list(view.by_id[g].qubits),params=[param_json(p) for p in view.by_id[g].params]) for g in view.order if not (view.by_id[g].op=='id' and len(view.by_id[g].qubits)==1 and not view.by_id[g].params)]
        rebuilt=sequence_to_dag(view.num_qubits,nodes)
        return canonical_payload(rebuilt,rebuilt.order,range(view.num_qubits))
    alternatives=[];stats=dict(windows=0,matches=0,overlap_candidates=0,identity_reductions=0)
    # Analyze only a few otherwise unshared, small selected blocks. Whole-region
    # class/composition payloads are retained; no projective class is accepted.
    counts=defaultdict(int)
    for c in selected:counts[c['cache_key']]+=1
    todo=sorted((c for c in selected if counts[c['cache_key']]==1 and len(c['gate_ids'])<=16),
                key=lambda c:-weighted_work(dag,c['gate_ids'])*2**len(c['qubit_map']))
    for c in todo[:limits.max_semantic_windows]:
        remaining=limits.semantic_seconds-(time.perf_counter()-start)
        if remaining<=0:break
        local=_local_view(dag,c);stats['windows']+=1
        # Identity recognition is part of this rule path, not a required extra API.
        reduced=cancel_inverses(local)
        p=normal_payload(reduced.core_dag)
        alternatives.append(dict(c,cache_key='exact-normal-form:'+p,kind='identity_rule' if reduced.witnesses else 'exact_view',proof=reduced.to_dict()))
        stats['identity_reductions']+=len(reduced.witnesses)
        r=classify(local,library,Limits(max_qubits=min(local.num_qubits,4),max_gates=16,max_rounds=4,max_matches=500,max_regions=600,max_match_attempts=20000,max_extension_attempts=10000,time_limit_seconds=max(.001,remaining)),
                   enable_overlap=enable_overlap,overlap_limits=OverlapLimits(max_qubits=min(local.num_qubits,4),max_original_gates=16,max_virtual_gates=20,max_views=64,max_candidates=32,max_match_attempts=10000,max_graph_steps=20000,time_limit_seconds=max(.001,remaining/2),focus='prefix') if enable_overlap else None)
        full=set(local.order)
        for m in r['matches']:
            if set(m['gate_ids'])==full:
                ports=[c['qubit_map'][q] for q in m['qubit_map']]
                alternatives.append(dict(c,qubit_map=ports,cache_key='exact-class:'+canonical_json([
                    m['class_id'],{k:canonical_param_json(v) for k,v in m['bindings'].items()}]),kind='class_rule',proof=m));stats['matches']+=1
        for a in r.get('rewrite_candidates',[]):
            if set(a['original_gate_ids'])!=full:continue
            alt=CircuitDAG.from_dict(a['alternative_dag'])
            # Preserve the view's ordered wires, including ports unused after I.
            p=normal_payload(alt)
            alternatives.append(dict(c,qubit_map=[c['qubit_map'][q] for q in a['qubit_map']],cache_key='exact-normal-form:'+p,kind='overlap_rule',proof=a));stats['overlap_candidates']+=1
    return alternatives,stats


def plan_reuse(dag,library=None,*,limits=None,cost=None,enable_overlap=False,
               semantic_policy='auto',execution_policy='auto',post_policy='remaining',reuse_strategy='balanced'):
    """Return qreuse-plan/1 for zero-input local-prefix state initialization.

    Auto policies are CPU estimates, not correctness claims or speed guarantees.
    'always' is an explicit ablation; OFF never invokes overlap. The immutable
    original DAG must be retained if execution is 'direct'.
    """
    start=time.perf_counter();limits=limits or ReuseLimits();cost=cost or ReuseCost();limits.validate();cost.validate()
    if type(enable_overlap) is not bool:raise InputError('enable_overlap must be boolean')
    if semantic_policy not in ('auto','always','never') or execution_policy not in ('auto','always') or post_policy not in ('remaining','legacy_sunk'):
        raise InputError('invalid reuse policy')
    if reuse_strategy not in ('balanced','local'):raise InputError('invalid single-circuit reuse strategy')
    if library is not None and library.equivalence!='exact_unitary':raise InputError('state reuse requires exact_unitary rules with preserved phase')
    stats=dict(semantic_requested=semantic_policy,overlap_enabled=enable_overlap,reuse_strategy=reuse_strategy)
    direct_work=weighted_work(dag,dag.order);dim=2**dag.num_qubits
    direct_est=direct_work*dim*cost.dense_seconds_per_weighted_amplitude
    if execution_policy=='auto' and direct_est<cost.minimum_gain_seconds:
        return dict(schema='qreuse-plan/1',task='single_circuit_simulation',execution='direct',decision_reason='circuit_below_planning_threshold',
                    blocks=[],reuse_groups=[],swap_removal=None,statistics=dict(stats,planning_seconds=time.perf_counter()-start),cost=asdict(cost),limits=asdict(limits))
    prepared=remove_swaps(dag);core=prepared.core_dag
    candidates,discovery=discover_prefixes(core,limits);stats['discovery']=discovery
    selected=select_prefixes(core,candidates,cost)
    # Maximal possible gain from reducing repeated SMALL-state computations.
    local_upper=sum(weighted_work(core,c['gate_ids'])*2**len(c['qubit_map']) for c in selected)*cost.dense_seconds_per_weighted_amplitude
    search_estimate=limits.semantic_seconds+(0 if library is not None else cost.cold_library_seconds)
    run_semantic=semantic_policy=='always' or (semantic_policy=='auto' and local_upper>search_estimate)
    if semantic_policy=='never':run_semantic=False
    stats.update(local_cache_gain_upper_estimate_seconds=local_upper,semantic_cost_estimate_seconds=search_estimate,
                 semantic_triggered=run_semantic,semantic_gate_reason='requested' if semantic_policy=='always' else ('benefit_exceeds_search_estimate' if run_semantic else 'small_state_gain_below_search_cost'))
    if run_semantic:
        semantic_start=time.perf_counter();library=library or load_library(EXACT_LIBRARY)
        extra,info=_semantic_candidates(core,selected,library,limits,enable_overlap,semantic_start)
        candidates+=extra;selected=select_prefixes(core,candidates,cost)
        stats['semantic']=dict(info,elapsed_seconds=time.perf_counter()-semantic_start)
    reuse_groups=[]
    if reuse_strategy=='balanced':
        selected,reuse_groups=attach_reuse_prefixes(core,selected,candidates,cost)
    cache_gain=sum(g['estimated_saved_local_seconds'] for g in reuse_groups)
    prefix_work=sum(weighted_work(core,c['gate_ids']) for c in selected)
    local_work=sum(weighted_work(core,c['gate_ids'])*2**len(c['qubit_map']) for c in selected)
    changed=prepared.output_wire_to_core!=tuple(range(core.num_qubits))
    restore=dim*core.num_qubits*cost.restore_seconds_per_amplitude_wire if changed else 0
    core_work=weighted_work(core,core.order)
    base_core_est=core_work*dim*cost.dense_seconds_per_weighted_amplitude+restore
    with_prefix=(core_work-prefix_work)*dim*cost.dense_seconds_per_weighted_amplitude+local_work*cost.dense_seconds_per_weighted_amplitude+len(selected)*dim*cost.tensor_seconds_per_amplitude_block+restore-cache_gain
    if base_core_est<with_prefix:selected=[];reuse_groups=[];with_prefix=base_core_est
    elapsed=time.perf_counter()-start
    execution='prefix' if selected else 'swap_only'
    handoff=cost.handoff_fixed_seconds+len(core.nodes)*cost.handoff_seconds_per_gate
    remaining_optimized=with_prefix+handoff
    reason='optimized_remaining_execution_is_cheaper'
    if execution_policy=='auto':
        # Planning time is already paid. Only future execution/serialization costs
        # belong in this decision. Entry profitability is the caller's earlier gate.
        reject=(direct_est-with_prefix<elapsed+cost.minimum_gain_seconds) if post_policy=='legacy_sunk' else (remaining_optimized>=direct_est)
        if reject:
            execution='direct';selected=[];reuse_groups=[];reason='legacy_sunk_cost_rejection' if post_policy=='legacy_sunk' else 'direct_remaining_execution_is_cheaper'
    for c in selected:
        if not core.boundary(c['gate_ids'])[0]:raise InputError('internal non-prefix candidate')
    stats.update(planning_seconds=time.perf_counter()-start,candidates=len(candidates),selected_blocks=len(selected),
                 estimated_direct_seconds=direct_est,estimated_optimized_seconds=with_prefix,
                 estimated_execution_savings_seconds=direct_est-with_prefix,
                 reuse_groups=len(reuse_groups),expected_seed_cache_hits=sum(g['expected_cache_hits'] for g in reuse_groups),
                 estimated_seed_cache_savings_seconds=sum(g['estimated_saved_local_seconds'] for g in reuse_groups),
                 post_policy=post_policy,estimated_remaining_handoff_seconds=handoff,
                 estimated_remaining_optimized_seconds=remaining_optimized)
    return dict(schema='qreuse-plan/1',task='single_circuit_simulation',execution=execution,decision_reason=reason,blocks=selected,reuse_groups=reuse_groups,
                swap_removal=prepared.to_dict(),statistics=stats,cost=asdict(cost),limits=asdict(limits),
                notes=['Input DAG and rule catalog are immutable.','Plans assume all-zero initial input and preserve phase.',
                       'Direct execution uses the original DAG, not the SWAP-free core.',
                       'Entry should include full expected planning/RPC cost; post-planning decisions exclude sunk cost.',
                       'This is a bounded trace and heuristic packing, not complete extraction.'])
