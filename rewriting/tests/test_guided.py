import unittest

from prefix_classifier import CircuitDAG, ClassLibrary
from prefix_classifier.guided import boundary_index, guided_pair
from test_classifier import dag_data, library_data


def dag(ops):
    return CircuitDAG.from_dict(dag_data(1,[(str(i),op,[0]) for i,op in enumerate(ops)]))


class GuidedTests(unittest.TestCase):
    def setUp(self):
        self.index = boundary_index(ClassLibrary.from_dict(library_data()))

    def test_suffix_and_reversed_input_order(self):
        for left,right in [('tx','yhzh'),('yhzh','tx')]:
            a,b,events,_,_ = guided_pair(dag(left),dag(right),self.index,
                                         prefix_qubits=set(),suffix_qubits={0})
            self.assertEqual((len(a.nodes),len(b.nodes)),(1,1))
            self.assertEqual([e['net'] for e in events],[4])
            self.assertEqual(events[0]['boundary'],'suffix')

    def test_mask_and_mismatched_context(self):
        for prefix,right in [(set(),'hzh'),({0},'hyh')]:
            a,b,events,_,_ = guided_pair(dag('x'),dag(right),self.index,
                                         prefix_qubits=prefix,suffix_qubits=set())
            self.assertEqual((len(a.nodes),len(b.nodes)),(1,3))
            self.assertFalse(events)


class ContractionTests(unittest.TestCase):
    def setUp(self):
        from prefix_classifier.guided import contraction_index
        library = library_data()
        # Z = S S permits independent, nonrecursive contraction inside H Z H.
        z = next(c for c in library['classes'] if c['id']=='Z')
        z['members'].append({'id':'ss','dag':dag('ss').to_dict()})
        self.index = contraction_index(ClassLibrary.from_dict(library))

    def run_lift(self,left,right,prefix=True,suffix=False,nested=False):
        from prefix_classifier.guided import lift_b_to_a
        return lift_b_to_a(dag(left),dag(right),self.index,
                           prefix_qubits={0} if prefix else set(),
                           suffix_qubits={0} if suffix else set(),nested=nested)

    def test_complete_and_partial(self):
        a,b,events,_,_ = self.run_lift('xt','hzhy')
        self.assertEqual([len(a.nodes),len(b.nodes)],[1,1])
        self.assertEqual(events[0]['net'],4)
        for left,right in [('xt','hzy'),('hzh','x')]:
            a,b,events,_,_ = self.run_lift(left,right)
            self.assertFalse(events)
            self.assertEqual(len(b.nodes),len(right))

    def test_nested_certificate_suffix_and_mask(self):
        self.assertFalse(self.run_lift('tx','yhssh',False,True)[2])
        self.assertFalse(self.run_lift('tx','yhssh',False,False,True)[2])
        a,b,events,_,_ = self.run_lift('tx','yhssh',False,True,True)
        self.assertEqual((len(a.nodes),len(b.nodes)),(1,1))
        self.assertEqual(events[0]['boundary'],'suffix')
        self.assertEqual(events[0]['folds'][0]['class_id'],'Z')
        self.assertEqual(events[0]['net'],5)
