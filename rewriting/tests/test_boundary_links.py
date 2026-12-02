import copy
import math
import unittest

from prefix_classifier import ClassLibrary,CircuitDAG
from prefix_classifier.boundary_links import BoundaryRuleIndex,match_boundary_links,replay_boundary_links
from prefix_classifier.qcanopy import sequence_to_dag
from prefix_classifier.pair import prove_pair


def dag(word,wire=0,n=1):
    return sequence_to_dag(n,[dict(name=op,qubits=[wire],params=[]) for op in word])


def index():
    return BoundaryRuleIndex(ClassLibrary.from_dict(dict(schema='qclass-library/1',equivalence='exact_unitary',classes=[
        dict(id='X',num_qubits=1,members=[dict(id='x',dag=dag(['x']).to_dict()),dict(id='hzh',dag=dag(['h','z','h']).to_dict())])])) )


class BoundaryLinkTests(unittest.TestCase):
    def test_partial_prefix_retains_remainder_then_cancels_inverse(self):
        a,b=dag(['x','h']),dag(['h','z']);idx=index()
        off=match_boundary_links(a,b,idx);self.assertEqual(off['verdict'],'inconclusive')
        on=match_boundary_links(a,b,idx,allow_partial=True)
        self.assertEqual(on['verdict'],'equivalent_up_to_global_phase')
        self.assertEqual(on['statistics']['partial_links'],1)
        self.assertTrue(replay_boundary_links(a,b,idx,on))

    def test_partial_suffix(self):
        a,b=dag(['h','x']),dag(['z','h']);idx=index()
        r=match_boundary_links(a,b,idx,allow_partial=True,prefix_qubits=set())
        self.assertEqual(r['verdict'],'equivalent_up_to_global_phase')
        self.assertTrue(replay_boundary_links(a,b,idx,r,prefix_qubits=set()))

    def test_zero_gain_expansion_is_not_committed(self):
        a,b=dag(['x']),dag(['h']);idx=index()
        r=match_boundary_links(a,b,idx,allow_partial=True)
        self.assertEqual(r['statistics'].get('links',0),0)
        self.assertTrue(replay_boundary_links(a,b,idx,r))

    def test_wire_roles_masks_and_inputs_are_preserved(self):
        a,b=dag(['x','h'],0,2),dag(['h','z'],1,2);idx=index();saved=a.to_dict()
        r=match_boundary_links(a,b,idx,allow_partial=True)
        self.assertEqual(r['verdict'],'inconclusive');self.assertEqual(a.to_dict(),saved)
        a,b=dag(['x','h']),dag(['h','z'])
        r=match_boundary_links(a,b,idx,allow_partial=True,prefix_qubits=set(),suffix_qubits=set())
        self.assertEqual(r['verdict'],'inconclusive')

    def test_tampered_member_mapping_remainder_and_gain_are_rejected(self):
        a,b=dag(['x','h']),dag(['h','z']);idx=index()
        r=match_boundary_links(a,b,idx,allow_partial=True)
        for field,value in [('class_id','not-a-class'),('net_removed',100),('remaining_template_gates',[]),('template_to_actual',{})]:
            bad=copy.deepcopy(r);link=next(e for e in bad['proof'] if e['kind']=='boundary_link');link[field]=value
            self.assertFalse(replay_boundary_links(a,b,idx,bad),field)

    def test_remainder_may_drop_control_ports(self):
        goal=sequence_to_dag(2,[dict(name='cx',qubits=[0,1],params=[])])
        # A synthetic semantic fixture uses CX = H(target) CZ H(target).
        member=sequence_to_dag(2,[dict(name='h',qubits=[1],params=[]),dict(name='cz',qubits=[0,1],params=[]),dict(name='h',qubits=[1],params=[])])
        lib=ClassLibrary.from_dict(dict(schema='qclass-library/1',equivalence='exact_unitary',classes=[
            dict(id='CX',num_qubits=2,members=[dict(id='cx',dag=goal.to_dict()),dict(id='hczh',dag=member.to_dict())])]))
        b=sequence_to_dag(2,[dict(name='h',qubits=[1],params=[]),dict(name='cz',qubits=[0,1],params=[])])
        idx=BoundaryRuleIndex(lib);r=match_boundary_links(goal,b,idx,allow_partial=True)
        self.assertEqual(len(r['residual_left']['nodes']),1)
        self.assertEqual(r['residual_left']['nodes'][0]['qubits'],[1])
        self.assertTrue(replay_boundary_links(goal,b,idx,r))

    def test_nested_fold_has_a_replayable_class_witness(self):
        data=index().library.to_dict();data['classes'].append(dict(id='Z',num_qubits=1,members=[
            dict(id='z',dag=dag(['z']).to_dict()),dict(id='ss',dag=dag(['s','s']).to_dict())]))
        idx=BoundaryRuleIndex(ClassLibrary.from_dict(data));a,b=dag(['x','h']),dag(['h','s','s'])
        r=match_boundary_links(a,b,idx,allow_partial=True,allow_nested=True)
        self.assertEqual(r['verdict'],'equivalent_up_to_global_phase')
        self.assertEqual(r['statistics']['nested_folds'],1)
        self.assertTrue(replay_boundary_links(a,b,idx,r))

    def test_pair_opt_in_uses_partial_fixed_members(self):
        a,b=dag(['x','h']),dag(['h','z']);idx=index()
        r=prove_pair(a,b,idx.library,boundary_guided=True,enable_overlap=True)
        self.assertEqual(r['strategy'],'boundary_guided_fixed_library')
        self.assertEqual(r['verdict'],'equivalent_up_to_global_phase')

    def test_pair_parameter_normalization_preserves_the_opt_in_strategy(self):
        a=sequence_to_dag(1,[dict(name='u2',qubits=[0],params=[0,math.pi])]);b=dag(['h'])
        r=prove_pair(a,b,index().library,boundary_guided=True,enable_overlap=True,parameter_tolerance=1e-12)
        self.assertEqual(r['strategy'],'boundary_guided_fixed_library')
        self.assertEqual(r['verdict'],'equivalent_with_parameter_error')


if __name__=='__main__':unittest.main()
