"""Exact parameter keys shared by matching, grouping, inverse rules and egg.

No eval, epsilon equality, trigonometric guessing, or angle wrapping. Floats
retain their exact binary value. Audited approximate normalization is separate.
"""
import ast
from fractions import Fraction
from functools import lru_cache
import json
import math
import re

_PI={'pi','π','PI','Pi','M_PI'}
_TAU={'tau','τ','TAU'}


@lru_cache(maxsize=65536)
def _parse(source):
    if not source or len(source)>2048:return None
    source=source.strip().replace('−','-').replace('–','-').replace('×','*').replace('·','*')
    source=re.sub(r'\b(?:math|np|numpy)\.(pi|tau)\b',r'\1',source)
    try:
        tree=ast.parse(source,mode='eval')
        if sum(1 for _ in ast.walk(tree))>128:return None
        def scale(a,q):return {k:v*q for k,v in a.items() if v*q}
        def visit(n):
            if isinstance(n,ast.Constant) and type(n.value) in (int,float):
                token=ast.get_source_segment(source,n).replace('_','')
                exponent=re.search(r'[eE]([+-]?\d+)$',token)
                if len(token)>256 or (exponent and abs(int(exponent[1]))>4096):raise ValueError()
                q=Fraction(token)
                return {'':q} if q else {}
            if isinstance(n,ast.Name):
                if n.id in _PI:return {'pi':Fraction(1)}
                if n.id in _TAU:return {'pi':Fraction(2)}
                if n.id in ('nan','inf','Infinity'):raise ValueError()
                return {n.id:Fraction(1)}
            if isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.USub,ast.UAdd)):
                return scale(visit(n.operand),-1 if isinstance(n.op,ast.USub) else 1)
            if isinstance(n,ast.BinOp):
                a,b=visit(n.left),visit(n.right)
                if isinstance(n.op,(ast.Add,ast.Sub)):
                    out=dict(a);sign=-1 if isinstance(n.op,ast.Sub) else 1
                    for k,v in b.items():out[k]=out.get(k,0)+sign*v
                    return {k:v for k,v in out.items() if v}
                if isinstance(n.op,ast.Mult):
                    if set(a)<={''}:return scale(b,a.get('',0))
                    if set(b)<={''}:return scale(a,b.get('',0))
                if isinstance(n.op,ast.Div) and set(b)<={''} and b.get('',0):return scale(a,1/b[''])
                if isinstance(n.op,ast.Pow) and set(a)<={''} and set(b)<={''}:
                    power=b.get('',Fraction())
                    if power.denominator!=1 or abs(power)>16:raise ValueError()
                    q=a.get('',Fraction())**int(power)
                    if q.numerator.bit_length()+q.denominator.bit_length()>16384:raise ValueError()
                    return {'':q} if q else {}
            raise ValueError()
        return tuple(sorted(visit(tree.body).items()))
    except (ValueError,SyntaxError,TypeError,ZeroDivisionError,RecursionError,OverflowError):return None


def angle_key(value):
    if type(value) in (int,float):
        if type(value) is float and not math.isfinite(value):return None
        q=Fraction(value)
        return (('',q),) if q else ()
    return _parse(value) if isinstance(value,str) else None


def canonical_parameter(value):
    key=angle_key(value)
    if key is None:return value
    if not key:return 0
    if len(key)==1 and key[0][0]=='':
        q=key[0][1]
        return q.numerator if q.denominator==1 else f'{q.numerator}/{q.denominator}'
    parts=[]
    for symbol,q in key:
        sign='-' if q<0 else '+';q=abs(q)
        if not symbol:term=str(q.numerator) if q.denominator==1 else f'{q.numerator}/{q.denominator}'
        else:
            term=symbol if q.numerator==1 else f'{q.numerator}*{symbol}'
            if q.denominator!=1:term+='/'+str(q.denominator)
        parts.append((sign if parts or sign=='-' else '')+term)
    return ''.join(parts)


def parameter_key(value):
    key=angle_key(value)
    if key is not None:return ('affine',tuple((s,str(q.numerator),str(q.denominator)) for s,q in key))
    return ('opaque',type(value).__name__,json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False))
