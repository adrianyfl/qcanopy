import json
from pathlib import Path
import random
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from prefix_classifier import ClassLibrary, InputError
from prefix_classifier.qcanopy import sequence_to_dag
from prefix_classifier.swaps import remove_swaps
from prefix_classifier.reuse import (ReuseLimits, ReuseCost, ReuseEntryCost, plan_reuse, discover_prefixes,
                                     canonical_payload, EXACT_LIBRARY, attach_reuse_prefixes)

ROOT=Path(__file__).resolve().parents[1]
def dag(n,ops):return sequence_to_dag(n,[dict(name=op,qubits=list(qs),params=[]) for op,qs in ops])

class ReusePlannerTests(unittest.TestCase):
    def test_shared_seed_is_kept_inside_different_longer_blocks(self):
        ops=[]
        for offset,tail in zip((0,2,4,6),('x','y','z','s')):
            ops.extend([('h',(offset,)),('cx',(offset,offset+1)),('t',(offset+1,)),('cz',(offset,offset+1))]*8)
            ops.append((tail,(offset,)))
        d=dag(8,ops);before=d.to_dict()
        args=dict(execution_policy='always',semantic_policy='never',limits=ReuseLimits(max_qubits=2))
        old=plan_reuse(d,reuse_strategy='local',**args)
        new=plan_reuse(d,**args)
        self.assertEqual(len(old['blocks']),4);self.assertEqual(len(new['blocks']),4)
        self.assertEqual([b['gate_ids'] for b in old['blocks']],[b['gate_ids'] for b in new['blocks']])
        self.assertEqual(new['statistics']['expected_seed_cache_hits'],3)
        self.assertEqual(len(new['reuse_groups']),1)
        for block in new['blocks']:
            self.assertEqual(len(block['gate_ids']),33)
            self.assertEqual(len(block['reuse_prefix']['gate_ids']),32)
            self.assertTrue(set(block['reuse_prefix']['gate_ids'])<set(block['gate_ids']))
        self.assertEqual(d.to_dict(),before)

    def test_seed_balance_can_choose_longer_lower_fanout_group(self):
        # A (10 gates) occurs four times. A+B (40 gates) occurs only twice.
        ops=[];selected=[];candidates=[]
        for q in range(4):
            begin=len(ops);word=['h','t']*5
            if q<2:word+=['s','h']*15
            else:word+=['x' if q==2 else 'y']*30
            word+=['z' if q%2 else 'x']
            ops.extend((op,(q,)) for op in word)
            ids=['g'+str(i) for i in range(begin,len(ops))]
            selected.append(dict(gate_ids=ids,qubit_map=[q],cache_key='unique'+str(q),kind='structural_prefix'))
            candidates.append(dict(gate_ids=ids[:10],qubit_map=[q],cache_key='A',kind='structural_prefix'))
            if q<2:candidates.append(dict(gate_ids=ids[:40],qubit_map=[q],cache_key='AB',kind='structural_prefix'))
        _,groups=attach_reuse_prefixes(dag(4,ops),selected,candidates,
                                      ReuseCost(cache_lookup_seconds=0,cache_copy_seconds_per_amplitude=0))
        self.assertEqual(groups[0]['cache_key'],'AB')
        self.assertEqual(groups[0]['block_indices'],[0,1])
        self.assertEqual(groups[1]['cache_key'],'A')
        self.assertEqual(groups[1]['block_indices'],[2,3])

    def test_tiny_seed_is_rejected_when_cache_overhead_exceeds_saved_work(self):
        d=dag(4,[('h',(q,)) for q in range(4)])
        cs,_=discover_prefixes(d,ReuseLimits(max_qubits=1))
        selected=[dict(c,cache_key='unique'+str(i)) for i,c in enumerate(cs)]
        _,groups=attach_reuse_prefixes(d,selected,cs,ReuseCost())
        self.assertFalse(groups)

    def test_auto_tiny_direct_and_no_library_load(self):
        d=dag(4,[('h',(0,)),('cx',(0,1))]);before=d.to_dict()
        with patch('prefix_classifier.reuse.load_library',side_effect=AssertionError('eager library')):
            p=plan_reuse(d,enable_overlap=True)
        self.assertEqual(p['execution'],'direct');self.assertIsNone(p['swap_removal'])
        self.assertFalse(p['blocks']);self.assertEqual(d.to_dict(),before)
    def test_all_actual_cuts_include_non_checkpoint_length_after_swap(self):
        ops=[('h',(0,)),('cx',(0,1))]+[('h',(i%2,)) for i in range(17)]+[('swap',(0,1)),('z',(0,)),('x',(1,)),('cx',(1,2))]
        core=remove_swaps(dag(8,ops)).core_dag
        cs,stats=discover_prefixes(core,ReuseLimits(max_qubits=2))
        self.assertTrue(any(len(c['gate_ids'])==21 and len(c['qubit_map'])==2 for c in cs))
        self.assertTrue(all(core.boundary(c['gate_ids'])[0] for c in cs))
    def test_identical_local_prefixes_share_structural_keys(self):
        d=dag(8,[('h',(0,)),('s',(0,)),('x',(0,)),('h',(1,)),('s',(1,)),('x',(1,)),('cx',(0,2)),('cx',(1,3))])
        cs,_=discover_prefixes(d,ReuseLimits(max_qubits=1));keys=[c['cache_key'] for c in cs if len(c['gate_ids'])==3]
        self.assertEqual(len(keys),2);self.assertEqual(keys[0],keys[1])
    def test_hash_collision_checks_full_payload(self):
        d=dag(8,[('h',(0,)),('x',(1,))])
        with patch('prefix_classifier.reuse.digest',return_value='collision'):
            cs,s=discover_prefixes(d,ReuseLimits(max_qubits=1))
        self.assertNotEqual(cs[0]['cache_key'],cs[1]['cache_key']);self.assertGreater(s['hash_collisions'],0)
    def test_dependencies_and_disjoint_selection(self):
        rng=random.Random(759);ops=[]
        for _ in range(80):
            qs=tuple(rng.sample(range(8),2)) if rng.random()<.4 else (rng.randrange(8),)
            ops.append(('cx' if len(qs)==2 else 'h',qs))
        d=dag(8,ops);before=d.to_dict()
        p=plan_reuse(d,execution_policy='always',semantic_policy='never')
        used=set();core=remove_swaps(d).core_dag
        for b in p['blocks']:
            self.assertTrue(used.isdisjoint(b['qubit_map']));used.update(b['qubit_map'])
            self.assertTrue(core.boundary(b['gate_ids'])[0])
        self.assertEqual(d.to_dict(),before)
    def test_every_shared_fingerprint_has_equal_exact_unitary(self):
        sys.path.insert(0,str(ROOT/'rules/verified'))
        import exact
        ops=[]
        local=[('h',(0,)),('s',(1,)),('cx',(0,1)),('t',(0,)),('h',(1,)),('cz',(1,0))]
        for offset in [0,2]:
            ops.extend((op,tuple(q+offset for q in qs)) for op,qs in local)
        full=dag(8,ops)
        cs,_=discover_prefixes(full,ReuseLimits(max_qubits=2))
        groups={}
        for c in cs:
            ports=c['qubit_map']
            steps=tuple((full.by_id[g].op,tuple(ports.index(q) for q in full.by_id[g].qubits),()) for g in c['gate_ids'])
            matrix=exact.unitary(len(ports),steps)
            if c['cache_key'] in groups:self.assertEqual(exact.compare(groups[c['cache_key']],matrix),'exact')
            else:groups[c['cache_key']]=matrix
        self.assertLess(len(groups),len(cs))

    def test_phase_only_library_rejected_for_state_reuse(self):
        lib=ClassLibrary.from_dict(dict(schema='qclass-library/1',equivalence='up_to_global_phase',classes=[]))
        with self.assertRaises(InputError):plan_reuse(dag(4,[('h',(0,))]),lib)
    def test_forced_semantic_branch_unifies_verified_whole_blocks(self):
        members=[]
        for name,ops in [('x',['x']),('hzh',['h','z','h']),('xhh',['x','h','h'])]:
            members.append(dict(id=name,dag=dag(1,[(op,(0,)) for op in ops]).to_dict()))
        lib=ClassLibrary.from_dict(dict(schema='qclass-library/1',equivalence='exact_unitary',classes=[dict(id='X',num_qubits=1,members=members)]))
        d=dag(8,[('h',(0,)),('z',(0,)),('h',(0,)),('x',(1,)),('h',(1,)),('h',(1,))])
        p=plan_reuse(d,lib,execution_policy='always',semantic_policy='always',limits=ReuseLimits(semantic_seconds=1))
        self.assertTrue(p['statistics']['semantic_triggered'])
        self.assertEqual(len(p['blocks']),2)
        self.assertEqual(p['blocks'][0]['cache_key'],p['blocks'][1]['cache_key'])
    def test_bounded_partial_result_and_validation(self):
        d=dag(8,[('h',(0,))]*20)
        _,s=discover_prefixes(d,ReuseLimits(max_candidates=2))
        self.assertFalse(s['complete_for_bounds'])
        for kwargs in [dict(enable_overlap='yes'),dict(semantic_policy='invalid'),dict(limits=ReuseLimits(max_qubits=6)),dict(cost=ReuseCost(minimum_gain_seconds=float('nan')))]:
            with self.assertRaises(InputError):plan_reuse(d,**kwargs)
    def test_post_decision_excludes_already_paid_planning_time(self):
        d=dag(16,[('h',(0,))]*64)
        real_discover=discover_prefixes
        def slow_discover(dag,limits):
            time.sleep(.02)
            return real_discover(dag,limits)
        with patch('prefix_classifier.reuse.discover_prefixes',side_effect=slow_discover):
            new=plan_reuse(d,cost=ReuseCost(minimum_gain_seconds=0),semantic_policy='never')
            old=plan_reuse(d,cost=ReuseCost(minimum_gain_seconds=0),semantic_policy='never',post_policy='legacy_sunk')
        self.assertEqual(new['execution'],'prefix')
        self.assertEqual(old['execution'],'direct')
        self.assertGreater(new['statistics']['planning_seconds'],new['statistics']['estimated_execution_savings_seconds'])
        self.assertLess(new['statistics']['estimated_remaining_optimized_seconds'],new['statistics']['estimated_direct_seconds'])
    def test_entry_cost_accounts_for_cold_rpc_size_and_margin(self):
        model=ReuseEntryCost()
        self.assertAlmostEqual(model.threshold(3000),.13625)
        self.assertGreater(model.threshold(10000),model.threshold(3000))
        self.assertGreater(model.threshold(3000),.076)
        for count in [-1,True]:
            with self.assertRaises(InputError):model.threshold(count)
        with self.assertRaises(InputError):ReuseEntryCost(uncertainty_factor=.5).threshold(3000)

    def test_cli_does_not_overwrite_implicit_catalog(self):
        before=EXACT_LIBRARY.read_bytes()
        r=subprocess.run([sys.executable,str(ROOT/'run.py'),'plan-reuse','--dag',str(ROOT/'examples/circuit.json'),'-o',str(EXACT_LIBRARY)],capture_output=True,text=True)
        self.assertEqual(r.returncode,1);self.assertEqual(EXACT_LIBRARY.read_bytes(),before)

if __name__=='__main__':unittest.main()
