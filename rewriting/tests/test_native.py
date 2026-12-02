import cmath
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from prefix_classifier import ClassLibrary,InputError,load_library
from prefix_classifier.native import NativeExporter,numeric_angle
from prefix_classifier.qcanopy import sequence_to_dag,parse_qcanopy_ir,GATES

ROOT=Path(__file__).resolve().parents[1]


def dag(n,gates):return sequence_to_dag(n,[dict(name=op,qubits=list(qs),params=list(ps)) for op,qs,ps in gates])


def evolve(d,column):
    """Small independent full-basis check; no QCEC/native simulator dependency."""
    v=[0j]*(1<<d.num_qubits);v[column]=1
    for gid in d.order:
        g=d.by_id[gid];op=g.op;ps=g.params;size=1<<len(g.qubits)
        if op=='cx':m=[[complex(r==(c^2 if c&1 else c)) for c in range(4)] for r in range(4)]
        elif op=='cz':m=[[complex(r==c)*(-1 if c==3 else 1) for c in range(4)] for r in range(4)]
        elif op=='swap':m=[[complex(r==((c&1)*2+(c>>1))) for c in range(4)] for r in range(4)]
        else:
            fixed={'id':[[1,0],[0,1]],'h':[[1/math.sqrt(2),1/math.sqrt(2)],[1/math.sqrt(2),-1/math.sqrt(2)]],
                'x':[[0,1],[1,0]],'y':[[0,-1j],[1j,0]],'z':[[1,0],[0,-1]],'s':[[1,0],[0,1j]],'sdg':[[1,0],[0,-1j]],
                't':[[1,0],[0,cmath.exp(1j*math.pi/4)]],'tdg':[[1,0],[0,cmath.exp(-1j*math.pi/4)]],
                'sx':[[(1+1j)/2,(1-1j)/2],[(1-1j)/2,(1+1j)/2]],
                'sxdg':[[(1-1j)/2,(1+1j)/2],[(1+1j)/2,(1-1j)/2]]}
            if op in fixed:m=fixed[op]
            elif op=='p':m=[[1,0],[0,cmath.exp(1j*ps[0])]]
            elif op=='rz':m=[[cmath.exp(-.5j*ps[0]),0],[0,cmath.exp(.5j*ps[0])]]
            elif op=='rx':
                c,s=math.cos(ps[0]/2),math.sin(ps[0]/2);m=[[c,-1j*s],[-1j*s,c]]
            elif op=='ry':
                c,s=math.cos(ps[0]/2),math.sin(ps[0]/2);m=[[c,-s],[s,c]]
            elif op=='u':
                t,p,l=ps;c,s=math.cos(t/2),math.sin(t/2);m=[[c,-cmath.exp(1j*l)*s],[cmath.exp(1j*p)*s,cmath.exp(1j*(p+l))*c]]
            else:raise AssertionError(op)
        out=[0j]*len(v);mask=sum(1<<q for q in g.qubits)
        for c,z in enumerate(v):
            local=sum(((c>>q)&1)<<i for i,q in enumerate(g.qubits))
            for r in range(size):
                address=(c&~mask)|sum(((r>>i)&1)<<q for i,q in enumerate(g.qubits))
                out[address]+=m[r][local]*z
        v=out
    return v


class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.library=load_library(ROOT/'rules/verified/classes.phase.json')

    def test_symbolic_u2_and_fraction_export_leave_proof_input_unchanged(self):
        d=dag(1,[('u2',[0],['pi/4',0]),('rx',[0],['1/2'])]);before=d.to_dict()
        out,audit=NativeExporter(self.library).export(d)
        self.assertEqual(out.by_id['g0'].op,'u');self.assertEqual(out.by_id['g0'].params,(math.pi/2,math.pi/4,0))
        self.assertEqual(out.by_id['g1'].params,(.5,));self.assertEqual(before,d.to_dict())
        self.assertTrue(audit['lowering_witnesses'])

    def test_ccx_lowering_preserves_every_input_and_physical_port(self):
        d=dag(3,[('ccx',[2,0,1],[])]);out,audit=NativeExporter(self.library).export(d)
        self.assertTrue(all(g.op in GATES and len(g.qubits)<=2 for g in out.nodes))
        phase=evolve(out,0)[0]
        for col in range(8):
            target=col^2 if col&4 and col&1 else col
            vector=evolve(out,col)
            for row,z in enumerate(vector):self.assertLess(abs(z-(phase if row==target else 0)),1e-12)
        self.assertTrue(audit['lowering_witnesses'])

    def test_opaque_matrix_is_not_synthesized_or_rounded(self):
        matrix=[[0,0],[1,0],[1,0],[0,0]]
        d=parse_qcanopy_ir(dict(schema_version=1,n=1,global_phase=.2,gates=[dict(name='unitary_1q',qubits=[0],params=[],matrix=matrix)]),allow_opaque_matrices=True)
        out,audit=NativeExporter(self.library).export(d)
        self.assertEqual(out.nodes[0].op,'unitary_1q');self.assertEqual(out.nodes[0].params,d.nodes[0].params)
        self.assertFalse(audit['lowering_witnesses']);self.assertEqual(out.global_phase,0)

    def test_unbound_or_unsupported_values_are_rejected(self):
        for v in ('theta','sin(pi)',float('inf')):
            with self.assertRaises(InputError):numeric_angle(v)
        with self.assertRaises(InputError):NativeExporter(ClassLibrary((),'exact_unitary')).export(dag(1,[('unknown',[0],[])]))

    def test_cli_native_output_keeps_symbolic_proof_residual(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory);a=dag(1,[('u2',[0],['pi/4',0])]);b=dag(1,[('z',[0],[])])
            for name,value in (('a',a.to_dict()),('b',b.to_dict()),('classes',dict(schema='qclass-library/1',equivalence='exact_unitary',classes=[]))):
                (p/(name+'.json')).write_text(json.dumps(value))
            r=subprocess.run([sys.executable,str(ROOT/'run.py'),'pair','--left',str(p/'a.json'),'--right',str(p/'b.json'),
                '--classes',str(p/'classes.json'),'--native-output','-o',str(p/'out.json')],capture_output=True,text=True)
            self.assertEqual(r.returncode,2,r.stderr);data=json.loads((p/'out.json').read_text())
            self.assertEqual(data['proof']['residual_left']['nodes'][0]['op'],'u2')
            self.assertEqual(data['native_residuals']['left']['nodes'][0]['op'],'u')
            self.assertEqual(data['native_residuals']['schema'],'qnative-residuals/1')


if __name__=='__main__':unittest.main()
