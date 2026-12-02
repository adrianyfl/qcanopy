import math
import unittest
from fractions import Fraction

from prefix_classifier import CircuitDAG,ClassLibrary,Limits,classify,normalize_dag,normalize_library
from prefix_classifier.model import param_equal,param_key,canonical_param_json
from prefix_classifier.parameters import angle_key
from prefix_classifier.normalization import normalize_inputs
from prefix_classifier.pair import prove_pair,structural_peel
from prefix_classifier.pipeline import compare_dags
from prefix_classifier.qcanopy import sequence_to_dag
from prefix_classifier.reuse import canonical_payload,discover_prefixes,ReuseLimits


def dag(op,p,width=1,q=0):
    return sequence_to_dag(width,[dict(name=op,qubits=[q],params=[p])])


class ParameterTests(unittest.TestCase):
    def test_exact_spellings_share_comparison_and_keys(self):
        groups=[(0,-0.0,'0','-0.0','0e12','2-2'),(.5,'0.50','1/2','2**-1'),
                ('pi/2','π/2','PI/2','0.5*pi','pi*0.5','tau/4','math.pi/2','np.pi/2'),
                ('-pi/4','−π/4','-(pi/4)','0-pi/4'),
                ('theta+pi/2','pi/2+theta','theta+pi-pi/2'),('1e-3','1/1000')]
        for group in groups:
            for a in group:
                for b in group:
                    self.assertTrue(param_equal(a,b),(a,b))
                    self.assertEqual(param_key(a),param_key(b))
                    self.assertEqual(canonical_param_json(a),canonical_param_json(b))

    def test_distinct_values_symbols_and_controlled_phases_stay_distinct(self):
        for a,b in [('theta','phi'),('pi/4',math.pi/4),('pi','3*pi'),(.1,'0.1'),('2*pi',0),(True,1)]:
            self.assertFalse(param_equal(a,b),(a,b))
        self.assertIsNone(angle_key('__import__("os").system("echo no")'))
        self.assertIsNone(angle_key('sin(theta)'))
        self.assertIsNone(angle_key('theta*phi'))
        self.assertIsNone(angle_key('1e999999999'))

    def test_structural_match_and_reuse_keys_use_exact_normal_forms(self):
        a,b=dag('p',0),dag('p','-0.0')
        self.assertTrue(structural_peel(a,b)['equivalent'])
        self.assertEqual(canonical_payload(a,a.order,(0,)),canonical_payload(b,b.order,(0,)))
        data=sequence_to_dag(2,[dict(name='rx',qubits=[0],params=[.5]),dict(name='rx',qubits=[1],params=['1/2'])])
        candidates,_=discover_prefixes(data,ReuseLimits())
        singles=[c for c in candidates if len(c['gate_ids'])==1]
        self.assertEqual(singles[0]['cache_key'],singles[1]['cache_key'])

    def test_parameterized_class_bindings_and_composition_keys_are_canonical(self):
        pattern=dict(schema='qdag/1',num_qubits=1,
            nodes=[dict(id='p',op='rz',qubits=[0],params=[{'var':'theta'}])],edges=[])
        lib=ClassLibrary.from_dict(dict(schema='qclass-library/1',equivalence='exact_unitary',classes=[
            dict(id='RZ',num_qubits=1,parameters=['theta'],members=[dict(id='a',dag=pattern),dict(id='b',dag=pattern)])]))
        data=sequence_to_dag(2,[dict(name='rz',qubits=[0],params=[.5]),dict(name='rz',qubits=[1],params=['1/2'])])
        r=classify(data,lib,Limits(time_limit_seconds=2))
        self.assertTrue(all(param_equal(m['bindings']['theta'],'1/2') for m in r['matches']))
        self.assertTrue(any(len(g['region_ids'])>=2 for g in r['composition_groups']))

    def test_literal_library_rules_share_the_input_parameter_policy(self):
        pattern=sequence_to_dag(1,[dict(name='u2',qubits=[0],params=['0','π'])])
        h=sequence_to_dag(1,[dict(name='h',qubits=[0],params=[])])
        lib=ClassLibrary.from_dict(dict(schema='qclass-library/1',equivalence='exact_unitary',classes=[
            dict(id='H',num_qubits=1,members=[dict(id='u2',dag=pattern.to_dict()),dict(id='h',dag=h.to_dict())])]))
        exact=sequence_to_dag(1,[dict(name='u2',qubits=[0],params=[0,'pi'])])
        numeric=sequence_to_dag(1,[dict(name='u2',qubits=[0],params=[0,math.pi])])
        self.assertTrue(classify(exact,lib)['matches'])
        self.assertFalse(classify(numeric,lib)['matches'])
        result=classify(numeric,lib,parameter_tolerance=1e-12)
        self.assertTrue(result['matches'])
        self.assertEqual(result['input_relation'],'bounded_parameter_perturbation')

    def test_tolerant_inputs_are_labeled_and_original_inputs_stay_unchanged(self):
        a,b=dag('p','pi/4'),dag('p',math.pi/4);saved=b.to_dict()
        lib=ClassLibrary((),'up_to_global_phase')
        self.assertEqual(prove_pair(a,b,lib)['verdict'],'inconclusive')
        r=prove_pair(a,b,lib,parameter_tolerance=1e-12)
        self.assertEqual(r['verdict'],'equivalent_with_parameter_error')
        self.assertEqual(r['normalized_verdict'],'equivalent_up_to_global_phase')
        self.assertGreater(Fraction(r['normalization']['combined_operator_norm_error_upper_rational']),0)
        self.assertEqual(saved,b.to_dict())
        r=compare_dags(a,b,lib,parameter_tolerance=1e-12)
        self.assertEqual(r['proof']['verdict'],'equivalent_with_parameter_error')

    def test_rational_pi_and_decimal_storage_normalize_idempotently(self):
        for value in (.1,'0.1',.125,'1/8',math.pi/32,'theta+3.141592653589793'):
            a=dag('p',value);b,audit=normalize_dag(a,1e-12);c,again=normalize_dag(b,1e-12)
            self.assertEqual(b.to_dict(),c.to_dict());self.assertFalse(again['changes'])
            self.assertLessEqual(Fraction(audit['operator_norm_error_upper_rational']),Fraction('1e-12'))
        self.assertEqual(normalize_dag(dag('p',.1),1e-12)[0].nodes[0].params,('1/10',))
        self.assertEqual(normalize_dag(dag('p','0.1'),1e-12)[0].nodes[0].params,('1/10',))
        self.assertEqual(normalize_dag(dag('p',math.pi/32),1e-12)[0].nodes[0].params,('pi/32',))
        for power in (7,15,40,45):
            value=math.pi/(1<<power)
            self.assertEqual(normalize_dag(dag('p',value),1e-12)[0].nodes[0].params,('pi/'+str(1<<power),))

    def test_opaque_matrix_parameters_are_not_angle_snapped(self):
        a=sequence_to_dag(1,[dict(name='unitary_1q',qubits=[0],params=[math.pi,.1,.5,0])])
        b,audit=normalize_dag(a,1e-12)
        self.assertEqual(a.to_dict(),b.to_dict());self.assertFalse(audit['changes'])

    def test_normalization_does_not_wrap_controlled_rotation(self):
        a=sequence_to_dag(2,[dict(name='crx',qubits=[0,1],params=[2*math.pi])])
        b,_=normalize_dag(a,1e-12)
        self.assertEqual(b.nodes[0].params,('2*pi',))

    def test_negative_control_descriptors_are_preserved(self):
        a=sequence_to_dag(2,[dict(name='mqt:rx',qubits=[0,1],params=['["Type.Neg"]',math.pi/2])])
        b,audit=normalize_dag(a,1e-12)
        self.assertEqual(b.nodes[0].params,('["Type.Neg"]','pi/2'))
        self.assertEqual(audit['approximate_changes'],1)
        self.assertFalse(audit['unsupported'])

    def test_exact_zero_phase_pattern_spelling_is_accepted(self):
        data=dag('p',0).to_dict();data['global_phase']='0.0'
        self.assertTrue(param_equal(CircuitDAG.from_dict(data,pattern=True).global_phase,0))


if __name__=='__main__':unittest.main()
