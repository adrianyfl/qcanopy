"""Regressions for exact parameter policy and nested compiler block certificates."""
import math
import unittest

from prefix_classifier import ClassLibrary
from prefix_classifier.compiler_match import atom_key, compiler_index, compiler_lift
from prefix_classifier.model import Gate
from test_classifier import library_data
from test_guided import dag


class CompilerMatchingTests(unittest.TestCase):
    def test_symbolic_periodicity_does_not_snap_decimals(self):
        t = Gate('t', 't', (0,))
        self.assertEqual(atom_key(t), atom_key(Gate('p', 'p', (0,), ('9*pi/4',))))
        self.assertNotEqual(atom_key(t), atom_key(Gate('p', 'p', (0,), (math.pi/4,))))
        self.assertEqual(atom_key(Gate('a', 'u2', (0,), ('0', '5*pi/4'))),
                         atom_key(Gate('b', 'u', (0,), ('pi/2', 0, '13*pi/4'))))

    def test_one_layer_fold_is_needed_inside_a_larger_template(self):
        data = library_data()
        z = next(c for c in data['classes'] if c['id'] == 'Z')
        z['members'].append(dict(id='ss', dag=dag('ss').to_dict()))
        index = compiler_index(ClassLibrary.from_dict(data))
        for nested in (False, True):
            a, b, events, _, _ = compiler_lift(dag('xt'), dag('hsshy'), index,
                                              prefix_qubits={0}, suffix_qubits=set(), nested=nested)
            self.assertEqual(bool(events), nested)
            if nested:
                self.assertEqual((len(a.nodes), len(b.nodes)), (1, 1))
                self.assertEqual(events[0]['folds'][0]['class_id'], 'Z')
        self.assertFalse(compiler_lift(dag('xt'), dag('hsshy'), index,
                                      prefix_qubits=set(), suffix_qubits=set(), nested=True)[2])
