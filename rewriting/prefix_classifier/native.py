"""Export proof residuals to QCanopy's numerical one/two-qubit gate basis.

The proof DAG is never modified. Unsupported named gates are lowered only via
members of the supplied trusted catalog. Symbolic angles are evaluated with the
shared affine parser, never eval. Opaque matrices retain every original entry.
"""
import math

from .model import Gate,InputError,Variable,param_equal
from .parameters import angle_key
from .qcanopy import GATES,sequence_to_dag


def numeric_angle(value):
    if type(value) in (int,float):
        try:number=float(value)
        except OverflowError as exc:raise InputError('native angle is outside finite double range') from exc
        if not math.isfinite(number):raise InputError('native angle must be finite')
        return number
    key=angle_key(value)
    if key is None or any(symbol not in ('','pi') for symbol,_ in key):
        raise InputError('native export requires a bound affine angle: '+str(value))
    try:number=math.fsum(float(q)*(math.pi if symbol else 1) for symbol,q in key)
    except OverflowError as exc:raise InputError('native angle is outside finite double range') from exc
    if not math.isfinite(number):raise InputError('native angle must be finite')
    return number


class NativeExporter:
    def __init__(self,library):
        self.catalog={}
        for cls in library.classes:
            for goal in cls.members:
                if len(goal.dag.nodes)!=1:continue
                g=goal.dag.nodes[0]
                if len(g.qubits)!=cls.num_qubits:continue
                self.catalog.setdefault((g.op,len(g.qubits)),[]).append((cls,goal,g))

    def export(self,dag):
        witnesses=[];evaluated=[];limit=max(100000,32*len(dag.nodes))
        def lower(gate,stack=()):
            op,qs,params=gate.op,gate.qubits,gate.params
            if op in GATES:
                nq,np=GATES[op]
                if len(qs)!=nq or len(params)!=np:raise InputError('native gate has wrong arity: '+op)
                ps=[numeric_angle(p) for p in params]
                evaluated.extend(dict(op=op,original=p,numeric=v) for p,v in zip(params,ps) if isinstance(p,str))
                return [dict(name=op,qubits=list(qs),params=ps)]
            if op in ('unitary_1q','unitary_2q'):
                nq=1 if op=='unitary_1q' else 2
                if len(qs)!=nq or len(params)!=(2<<(2*nq)) or any(type(v) not in (int,float) or not math.isfinite(v) for v in params):
                    raise InputError('invalid opaque matrix in native residual')
                return [dict(name=op,qubits=list(qs),params=list(params))]
            if op=='u2' and len(qs)==1 and len(params)==2:
                witnesses.append(dict(rule='u2(phi,lam) = u(pi/2,phi,lam)',gate=gate.id))
                return lower(Gate(gate.id,'u',qs,('pi/2',)+params),stack)
            if op=='u1' and len(qs)==1 and len(params)==1:return lower(Gate(gate.id,'p',qs,params),stack)
            if op=='i' and not params:return lower(Gate(gate.id,'id',qs,()),stack)
            signature=(op,tuple(params),len(qs))
            if signature in stack or len(stack)>=16:raise InputError('cyclic native lowering for '+op)
            for cls,goal,pattern in self.catalog.get((op,len(qs)),()):
                if len(pattern.params)!=len(params):continue
                bindings={};valid=True
                for expected,actual in zip(pattern.params,params):
                    if isinstance(expected,Variable):
                        if expected.name in bindings and not param_equal(bindings[expected.name],actual):valid=False;break
                        bindings[expected.name]=actual
                    elif not param_equal(expected,actual):valid=False;break
                if not valid:continue
                ports=tuple(qs[pattern.qubits.index(q)] for q in range(cls.num_qubits))
                for member in sorted(cls.members,key=lambda m:(len(m.dag.nodes),m.id)):
                    if member.id==goal.id:continue
                    saved=(len(witnesses),len(evaluated));out=[]
                    try:
                        for mid in member.dag.order:
                            g=member.dag.by_id[mid]
                            ps=tuple(bindings[p.name] if isinstance(p,Variable) else p for p in g.params)
                            out.extend(lower(Gate(g.id,g.op,tuple(ports[q] for q in g.qubits),ps),stack+(signature,)))
                            if len(out)>limit:raise InputError('native lowering exceeds output gate limit')
                    except (InputError,KeyError):
                        del witnesses[saved[0]:];del evaluated[saved[1]:];continue
                    witnesses.append(dict(class_id=cls.id,source_member=goal.id,target_member=member.id,gate=gate.id))
                    return out
            raise InputError('no verified native-basis lowering for '+op)
        gates=[]
        for gid in dag.order:
            gates.extend(lower(dag.by_id[gid]))
            if len(gates)>limit:raise InputError('native residual exceeds output gate limit')
        # C++ compares modulo global phase, and measures phase on the full pair.
        output=sequence_to_dag(dag.num_qubits,gates,0)
        return output,dict(model_gates=len(dag.nodes),native_gates=len(output.nodes),lowering_witnesses=witnesses,
            evaluated_angles=evaluated,global_phase='discarded for modulo-phase residual checking',
            numeric_policy='Double evaluation for the numerical simulator only. Does not change the symbolic proof or enable approximate input matching.')


def native_pair_output(left,right,library):
    exporter=NativeExporter(library);a,aa=exporter.export(left);b,bb=exporter.export(right)
    return dict(schema='qnative-residuals/1',left=a.to_dict(),right=b.to_dict(),audit=dict(left=aa,right=bb))
