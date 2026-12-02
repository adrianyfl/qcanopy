"""Whole-state regression through the real single-circuit CLI and Python planner."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

exe=sys.argv[1]
with tempfile.TemporaryDirectory() as directory:
    path=Path(directory)/'reuse.qasm'
    lines=['OPENQASM 3.0;','include "stdgates.inc";','qubit[8] q;','gphase(0.37);']
    for offset,tail in zip((0,2,4,6),('x','y','z','s')):
        for _ in range(8):
            lines += [f'h q[{offset}];',f'cx q[{offset}],q[{offset+1}];',
                      f't q[{offset+1}];',f'cz q[{offset}],q[{offset+1}];']
        lines += [f'{tail} q[{offset}];']
    lines += ['swap q[0],q[7];']
    path.write_text('\n'.join(lines)+'\n')
    def run(*flags):
        p=subprocess.run([exe,'sim',str(path),'--device','cpu','--threads','1','--all','--no-profile','--json',*flags],
                         capture_output=True,text=True,check=True)
        return json.loads(p.stdout)
    baseline=run()
    options=('--reuse-prefix','--reuse-force','--overlap')
    reused=run(*options)
    uncached=run(*options,'--reuse-no-cache')
    local=run(*options,'--reuse-mode','local')
    assert reused['reuse']['seed_computations']==1,reused
    assert reused['reuse']['seed_cache_hits']==3,reused
    assert reused['reuse']['reused_gate_applications']==96,reused
    assert uncached['reuse']['seed_cache_hits']==0 and uncached['reuse']['seed_computations']==4,uncached
    assert local['reuse']['seed_cache_hits']==0,local
    def vector(x):return {a['index']:complex(a['re'],a['im']) for a in x['amplitudes']}
    reference=vector(baseline)
    for result in (reused,uncached,local):
        assert result['reuse']['error']=='',result
        values=vector(result)
        assert max(abs(reference.get(i,0)-values.get(i,0)) for i in reference.keys()|values.keys())<1e-12
    for flags in (('--reuse-prefix','--input','haar:1'),('--reuse-no-cache',)):
        p=subprocess.run([exe,'sim',str(path),*flags],capture_output=True,text=True)
        assert p.returncode==2,p.stderr
print('single-circuit CLI: cache reuse, phase, SWAP mapping and input guards passed')
