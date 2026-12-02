"""Build concrete compiler-facing rules and verify each new member exactly."""
import hashlib
import itertools
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parents[1]))
from prefix_classifier import ClassLibrary
from prefix_classifier.qcanopy import sequence_to_dag
import exact


def matrix(op,params=()):
    if op=='u2':
        return exact.gate_matrix('u',('pi/2',)+params)
    if op in ('v','vdg'):
        return exact.gate_matrix('rx',('pi/2' if op=='v' else '-pi/2',))
    if op in ('cv','cvdg'):
        base=matrix('v' if op=='cv' else 'vdg')
        return tuple(tuple((exact.ONE if r==c else exact.ZERO) if not c&1 else
                           (base[r>>1][c>>1] if r&1 else exact.ZERO)
                           for c in range(4)) for r in range(4))
    return ORIGINAL_MATRIX(op,params)


ORIGINAL_MATRIX=exact.gate_matrix
exact.gate_matrix=matrix


def steps(member):
    return exact.from_dag(member['dag'])


def member(name,n,ops):
    gates=[dict(name=o,qubits=list(q),params=list(p)) for o,q,p in ops]
    return dict(id=name,dag=sequence_to_dag(n,gates).to_dict())


def compile_runs(m):
    """Fuse maximal adjacent single-qubit runs into an exactly equal U2/U."""
    from prefix_classifier import CircuitDAG
    d=CircuitDAG.from_dict(m['dag'],pattern=True)
    candidates=[]
    # A small finite target vocabulary, verified as matrices before insertion.
    angles=['0','pi/4','pi/2','3*pi/4','pi','5*pi/4','3*pi/2','7*pi/4']
    for op,values in [('u2',itertools.product(angles,repeat=2)),
                      ('u',itertools.product(('0','pi/2','pi','3*pi/2'),angles,angles))]:
        for params in values:
            candidates.append((op,params,exact.unitary(1,((op,(0,),params),))))
    replacements={}
    consumed=set()
    for gid in d.order:
        gate=d.by_id[gid]
        if gid in consumed or len(gate.qubits)!=1 or gate.params:
            continue
        q=gate.qubits[0]
        run=[]
        cur=gid
        while cur is not None:
            g=d.by_id[cur]
            if len(g.qubits)!=1 or g.params:
                break
            run.append(cur)
            cur=d.next.get((cur,q))
        if len(run)<2:
            continue
        value=exact.unitary(1,tuple((d.by_id[x].op,(0,),()) for x in run))
        found=next(((o,p) for o,p,v in candidates if value==v),None)
        if found:
            replacements[gid]=(found[0],(q,),found[1])
            consumed.update(run[1:])
    return tuple(replacements.get(g,(d.by_id[g].op,d.by_id[g].qubits,d.by_id[g].params))
                 for g in d.order if g not in consumed)


def phase_form(ops):
    mapping={'t':'pi/4','tdg':'-pi/4','s':'pi/2','sdg':'-pi/2','z':'pi'}
    return tuple(('p',q,(mapping[o],)) if o in mapping else (o,q,p) for o,q,p in ops)


def parity_template(n):
    out=[('h',(n-1,),())]
    denominator=1<<(n-1)
    for mask in range(1,1<<n):
        qs=[q for q in range(n) if mask>>q&1]
        pivot=qs[-1]
        edges=[('cx',(q,pivot),()) for q in qs[:-1]]
        sign='' if len(qs)%2 else '-'
        out.extend(edges)
        out.append(('p',(pivot,),(sign+'pi/'+str(denominator),)))
        out.extend(reversed(edges))
    return tuple(out+[('h',(n-1,),())])


def verify_parity(n,ops):
    """Exact full diagonal matrix between the two Hadamards, in pi/2^(n-1) units."""
    assert ops[0]==ops[-1]==('h',(n-1,),())
    for column in range(1<<n):
        state=column
        phase=0
        for op,qs,params in ops[1:-1]:
            if op=='cx':
                assert len(qs)==2 and not params
                if state>>qs[0]&1:state^=1<<qs[1]
            elif op=='p':
                assert len(qs)==1 and len(params)==1
                assert params[0] in ('pi/'+str(1<<(n-1)),'-pi/'+str(1<<(n-1)))
                if state>>qs[0]&1:phase+=-1 if params[0][0]=='-' else 1
            else:raise AssertionError(op)
        expected=(1<<(n-1)) if column==(1<<n)-1 else 0
        assert state==column and phase%(1<<n)==expected
    # Thus the middle diagonal is exactly controlled Z. H Z H = X on its target.
    return dict(method='exact complete diagonal unitary, integer phase arithmetic; H Z H = X',
                columns_checked=1<<n,equivalence='exact')


def build(out):
    base=json.loads((ROOT/'classes.phase.json').read_text())
    original_members=sum(len(c['members']) for c in base['classes'])
    classes={c['id']:c for c in base['classes']}
    checks=[]
    added=[]
    proposals={}
    for cid in ('eq_b5b02ccb38ea17cb',):
        c=classes[cid]
        proposals[cid]=[]
        for i,m in enumerate(list(c['members'])):
            if len(m['dag']['nodes'])==1:continue
            fused=compile_runs(m)
            proposals[cid].append(member('compiler_fused_'+str(i),c['num_qubits'],fused))
            proposals[cid].append(member('compiler_phase_'+str(i),c['num_qubits'],phase_form(fused)))
    cv_ops=(('h',(1,),()),('t',(1,),()),('cx',(0,1),()),('tdg',(1,),()),
            ('cx',(0,1),()),('h',(1,),()))
    for name,ops in [('cv',cv_ops),('cvdg',tuple(({'t':'tdg','tdg':'t'}.get(o,o),q,p)
                                              for o,q,p in reversed(cv_ops)))]:
        cid='compiler_'+name
        classes[cid]=dict(id=cid,num_qubits=2,parameters=[],members=[member('goal',2,((name,(0,1),()),))])
        proposals[cid]=[member('decomposition',2,ops),member('fused',2,compile_runs(member('tmp',2,ops))),
                        member('phase',2,phase_form(ops))]
    # Universal U2 fusion at arbitrary real parameters. Variables stay symbolic.
    cid='compiler_u2'
    classes[cid]=dict(id=cid,num_qubits=1,parameters=['phi','lam'],members=[])
    left=member('u2',1,(('u2',(0,),('phi','lam')),))
    left['dag']['nodes'][0]['params']=[{'var':'phi'},{'var':'lam'}]
    right=member('u_then',1,(('u',(0,),('pi/2','phi','lam')),))
    right['dag']['nodes'][0]['params']=['pi/2',{'var':'phi'},{'var':'lam'}]
    classes[cid]['members']=[left,right]
    # Same-variable representation is sufficient for the current fixed schema.
    checks.append(dict(class_id=cid,result=exact.compare(exact.unitary(1,steps(classes[cid]['members'][0])),
                                                        exact.unitary(1,steps(classes[cid]['members'][1])))))
    added.append(cid)
    # Explicit small fusion classes can also be reused inside a larger match.
    words = [((('t',(0,),()),('h',(0,),())), ('u2',('0','5*pi/4'))),
             ((('h',(0,),()),('t',(0,),())), ('u2',('pi/4','pi'))),
             ((('h',(0,),()),('tdg',(0,),())), ('u2',('7*pi/4','pi')))]
    for i,(word,(op,params)) in enumerate(words):
        cid='compiler_single_fusion_'+str(i)
        classes[cid]=dict(id=cid,num_qubits=1,parameters=[],members=[
            member('word',1,word),member('fused',1,((op,(0,),params),))])
        result=exact.compare(exact.unitary(1,steps(classes[cid]['members'][0])),
                             exact.unitary(1,steps(classes[cid]['members'][1])))
        assert result=='exact'
        checks.append(dict(class_id=cid,result=result))
        added.append(cid)
    proposals['eq_69713a424c6902a5']=[member('compiler_periodic_phase',1,(('p',(0,),('9*pi/4',)),))]
    for cid,ms in proposals.items():
        c=classes[cid]
        reference=exact.unitary(c['num_qubits'],steps(c['members'][0]))
        seen={steps(m) for m in c['members']}
        for m in ms:
            if steps(m) in seen:continue
            result=exact.compare(reference,exact.unitary(c['num_qubits'],steps(m)))
            assert result=='exact',(cid,m['id'],result)
            checks.append(dict(class_id=cid,member=m['id'],result=result))
            c['members'].append(m);seen.add(steps(m))
        added.append(cid)
    for n in range(4,7):
        cid='compiler_mcx_'+str(n)
        ops=parity_template(n)
        c=dict(id=cid,num_qubits=n,parameters=[],members=[
            member('goal',n,(('mcx_'+str(n),tuple(range(n)),()),)),member('parity',n,ops)])
        checks.append(dict(class_id=cid,**verify_parity(n,ops)))
        classes[cid]=c;added.append(cid)
    for cid in added:
        if cid.startswith('compiler_mcx'):continue
        for m in classes[cid]['members']:
            for o,qs,p in steps(m):
                v=matrix(o,p)
                for r in range(len(v)):
                    for c in range(len(v)):
                        value=exact.ZERO
                        for k in range(len(v)):value=exact.add(value,exact.mul(exact.conj(v[k][r]),v[k][c]))
                        assert value==(exact.ONE if r==c else exact.ZERO)
    result=dict(base,classes=sorted(classes.values(),key=lambda c:c['id']))
    ClassLibrary.from_dict(result)
    out.mkdir(exist_ok=True,parents=True)
    path=out/'classes.compiler.phase.json';path.write_text(json.dumps(result,separators=(',',':')))
    delta=dict(base,classes=[classes[c] for c in added])
    (out/'classes.compiler.delta.json').write_text(json.dumps(delta,indent=2))
    report=dict(classes=len(classes),new_classes=len(classes)-len(base['classes']),
                new_members=sum(len(c['members']) for c in classes.values())-original_members,
                delta_sha256=hashlib.sha256((out/'classes.compiler.delta.json').read_bytes()).hexdigest(),
                checks=checks,tolerance=None,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                semantics='Exact symbolic identities. No decimal-to-pi snapping. Multi-control templates are full-unitary, require no initialized ancilla.',
                origin='Observed U2/phase fusion and unsupported controlled V and multi-control X; formulas checked against the MQT Core gate definitions.')
    (out/'verification.json').write_text(json.dumps(report,indent=2))
    print(len(checks),'exact checks;',len(classes),'classes')


def verify_catalog(path):
    """Re-read a catalog and independently evaluate all of its supplied members."""
    data=json.loads(path.read_text())
    ClassLibrary.from_dict(data)
    count=0
    for cls in data['classes']:
        if cls['id'].startswith('compiler_mcx_'):
            n=cls['num_qubits']
            assert steps(cls['members'][0])==(('mcx_'+str(n),tuple(range(n)),()),)
            for m in cls['members'][1:]:
                verify_parity(n,steps(m))
                count+=1
        else:
            reference=exact.unitary(cls['num_qubits'],steps(cls['members'][0]))
            for m in cls['members'][1:]:
                result=exact.compare(reference,exact.unitary(cls['num_qubits'],steps(m)))
                assert result=='exact' or (result=='projective' and data['equivalence']=='up_to_global_phase')
                count+=1
    print(json.dumps(dict(file=str(path),relations=count,numeric_tolerance=None,
                          sha256=hashlib.sha256(path.read_bytes()).hexdigest())))


if __name__=='__main__':
    if sys.argv[1]=='--verify':
        verify_catalog(Path(sys.argv[2]))
    else:
        build(Path(sys.argv[1]))
