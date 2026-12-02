"""Exact canonical copies and certified angular input perturbations.

Rules are normalized exactly. Only declared angular slots in circuit gates may
be approximated. Opaque matrices/control descriptors are never angle-snapped.
No periodic wrapping, unitary synthesis, or pairwise epsilon union occurs.
"""
from fractions import Fraction
from functools import lru_cache
import json

from .model import CircuitDAG,ClassLibrary,digest
from .parameters import angle_key,canonical_parameter

FACTORS={'p':(1,), 'u1':(1,), 'rx':(Fraction(1,2),), 'ry':(Fraction(1,2),), 'rz':(Fraction(1,2),),
         'cp':(1,), 'mcp':(1,), 'crx':(Fraction(1,2),), 'cry':(Fraction(1,2),), 'crz':(Fraction(1,2),),
         'rxx':(Fraction(1,2),), 'ryy':(Fraction(1,2),), 'rzz':(Fraction(1,2),), 'rzx':(Fraction(1,2),),
         'u':(1,1,1),'u3':(1,1,1),'u2':(1,1)}


def parameter_factors(op,params):
    factors=FACTORS.get(op)
    if op.startswith('mqt:') and params:
        try:polarity=json.loads(params[0])
        except (TypeError,ValueError):return None
        if not isinstance(polarity,list) or any(p not in ('Type.Pos','Type.Neg') for p in polarity):return None
        base=FACTORS.get(op[4:])
        if base is not None:factors=(None,)+base
    return factors if factors is not None and len(factors)==len(params) else None


def atan_interval(inverse,terms):
    value=sum((Fraction((-1)**k,(2*k+1)*inverse**(2*k+1)) for k in range(terms)),Fraction())
    following=Fraction((-1)**terms,(2*terms+1)*inverse**(2*terms+1))
    return min(value,value+following),max(value,value+following)


@lru_cache(maxsize=1)
def pi_interval():
    a,b=atan_interval(5,85),atan_interval(239,25)
    return 16*a[0]-4*b[1],16*a[1]-4*b[0]


def exact_text(q):
    q=Fraction(q)
    return str(q.numerator) if q.denominator==1 else f'{q.numerator}/{q.denominator}'


def _from_terms(terms):
    pieces=[]
    for symbol,q in sorted(terms.items()):
        if not q:continue
        if symbol:
            text=symbol if abs(q.numerator)==1 else f'{abs(q.numerator)}*{symbol}'
            if q.denominator!=1:text+='/'+str(q.denominator)
        else:text=exact_text(abs(q))
        pieces.append(('-' if q<0 else '+' if pieces else '')+text)
    return canonical_parameter(''.join(pieces) if pieces else '0')


@lru_cache(maxsize=65536)
def _pi_anchor(value,epsilon):
    low,high=pi_interval()
    ratio=value/((low+high)/2)
    anchors={ratio.limit_denominator(64)}
    # QFT-style rotations also use very small pi / 2**k angles. A small-
    # denominator-only search misses these. Bound the dyadic numerator so that
    # this does not turn every arbitrary decimal into a huge pi fraction.
    for k in range(53):
        numerator=round(ratio*(1<<k))
        if abs(numerator)>64:break
        anchors.add(Fraction(numerator,1<<k))
    accepted=[]
    for anchor in anchors:
        a,b=sorted((anchor*low,anchor*high))
        error=max(abs(value-a),abs(value-b))
        if error<=epsilon:accepted.append((anchor,error))
    return min(accepted,key=lambda x:(x[1],x[0].denominator,abs(x[0].numerator))) if accepted else None


@lru_cache(maxsize=65536)
def _small_rational(value,epsilon):
    candidate=value.limit_denominator(4096)
    delta=abs(candidate-value)
    return (candidate,delta) if delta<=epsilon else None


def _decimal_anchor(value):
    """A fixed 15-significant-decimal-digit grid, rounded with exact integers."""
    if not value:return Fraction()
    sign=-1 if value<0 else 1;value=abs(value)
    order=len(str(value.numerator))-len(str(value.denominator))
    power=lambda e:Fraction(10**e) if e>=0 else Fraction(1,10**(-e))
    if value<power(order):order-=1
    scale=power(14-order);scaled=value*scale
    quotient,remainder=divmod(scaled.numerator,scaled.denominator)
    twice=2*remainder
    if twice>scaled.denominator or twice==scaled.denominator and quotient%2:quotient+=1
    return sign*Fraction(quotient)/scale


def normalize_parameter(value,epsilon=Fraction()):
    key=angle_key(value)
    if key is None:return value,Fraction(),'opaque'
    terms=dict(key);constant=terms.get('',Fraction())
    if epsilon and constant:
        pi=_pi_anchor(constant,epsilon)
        if pi:
            coefficient,error=pi
            terms.pop('',None);terms['pi']=terms.get('pi',Fraction())+coefficient
            return _from_terms(terms),error,'pi_anchor'
        small=_small_rational(constant,epsilon)
        rational,error=small if small else (_decimal_anchor(constant),None)
        if error is None:error=abs(rational-constant)
        # Keep fixed-point normalization idempotent across anchor priorities.
        pi_crossed=rational!=constant and _pi_anchor(rational,epsilon) is not None
        rational_crossed=small is None and rational!=constant and _small_rational(rational,epsilon) is not None
        if error<=epsilon and not pi_crossed and not rational_crossed:
            terms['']=rational
            return _from_terms(terms),error,('rational_anchor' if small else 'decimal_anchor') if error else 'exact'
    return canonical_parameter(value),Fraction(),'exact'


def normalize_dag(dag,angular_tolerance=0):
    epsilon=Fraction(str(angular_tolerance))
    if epsilon<0:raise ValueError('parameter tolerance must be nonnegative')
    data=dag.to_dict();changes=[];bound=Fraction();unsupported=[]
    for node in data['nodes']:
        params=node.get('params',[]);factors=parameter_factors(node['op'],params)
        if factors is None:
            if params:unsupported.append(dict(gate=node['id'],op=node['op'],reason='not a declared angular parameter interface'))
            continue
        for slot,value in enumerate(params):
            if factors[slot] is None:continue
            replacement,error,kind=normalize_parameter(value,epsilon)
            if kind=='opaque':unsupported.append(dict(gate=node['id'],op=node['op'],slot=slot,value=value,reason='unsupported exact expression'))
            if type(value) is type(replacement) and value==replacement:continue
            params[slot]=replacement;norm=error*factors[slot];bound+=norm
            changes.append(dict(gate=node['id'],op=node['op'],slot=slot,original=value,normalized=replacement,kind=kind,
                angular_error_upper_rational=exact_text(error),operator_norm_error_upper_rational=exact_text(norm)))
    normalized=CircuitDAG.from_dict(data)
    return normalized,dict(epsilon=exact_text(epsilon),changes=changes,
        exact_changes=sum(Fraction(c['angular_error_upper_rational'])==0 for c in changes),
        approximate_changes=sum(Fraction(c['angular_error_upper_rational'])>0 for c in changes),
        unsupported=unsupported,input_fingerprint=digest(dag.to_dict()),output_fingerprint=digest(data),
        operator_norm_error_upper_rational=exact_text(bound),operator_norm_error_upper_approx=float(bound),
        semantics='Approximate changes are input perturbations, not exact equalities. Reported operator-norm bound uses a telescoping sum; exact rules apply to the normalized circuit. No modulo wrapping or approximate unions. Explicit global phase is preserved.')


def normalize_library(library):
    data=library.to_dict();changes=[]
    for cls in data['classes']:
        for member in cls['members']:
            for gate in member['dag']['nodes']:
                for slot,value in enumerate(gate.get('params',[])):
                    if isinstance(value,dict):continue
                    replacement=canonical_parameter(value)
                    if type(value) is type(replacement) and value==replacement:continue
                    gate['params'][slot]=replacement
                    changes.append(dict(class_id=cls['id'],member_id=member['id'],gate=gate['id'],slot=slot,
                                        original=value,normalized=replacement))
    return ClassLibrary.from_dict(data),dict(changes=changes,approximate_changes=0,
        classes_before=len(library.classes),classes_after=len(data['classes']),
        members_before=sum(len(c.members) for c in library.classes),members_after=sum(len(c['members']) for c in data['classes']),
        input_fingerprint=digest(library.to_dict()),output_fingerprint=digest(data),
        semantics='Exact expression canonicalization only; verified rules are never independently angle-snapped.')


def normalize_inputs(dags,library,angular_tolerance=0):
    pairs=[normalize_dag(d,angular_tolerance) for d in dags]
    lib,audit=normalize_library(library)
    bound=sum((Fraction(p[1]['operator_norm_error_upper_rational']) for p in pairs),Fraction())
    return tuple(p[0] for p in pairs),lib,dict(circuits=[p[1] for p in pairs],library=audit,
        angular_tolerance=exact_text(Fraction(str(angular_tolerance))),
        combined_operator_norm_error_upper_rational=exact_text(bound),combined_operator_norm_error_upper_approx=float(bound),
        exact=not bound)
