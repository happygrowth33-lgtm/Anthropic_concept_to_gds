"""Plan non-overlapping substitutions on two nets at the SRAM boundary."""
from corridor import base,ref,create
from pathlib import Path
import sys,hashlib
if not __debug__:raise RuntimeError()
def lines(points):
    result=[]
    for (k,x,y),(l,a,b) in zip(points,points[1:]):
        h=min(k,l)
        if k!=l:
            assert abs(k-l)==1 and (x,y)==(a,b)
            item=f'M{h} ( {a} {b} ) VIA{h}{h+1}'
        else:
            assert (x==a)!=(y==b) and (x==a)==bool(k%2)
            part=f'* {max(y,b)}' if x==a else f'{max(x,a)} *'
            item=f'M{k} ( {min(x,a)} {min(y,b)} ) ( {part} )'
        result.append('      NEW '+item)
    return result
def update(body,drop,points):
    rows=body.rstrip().removesuffix(';').rstrip().splitlines()
    assert max(drop)<=len(rows)
    return '\n'.join([s.rstrip() for i,s in enumerate(rows,1) if i not in drop]+lines(points))+' ;\n'
def route(k):
    return [tuple(map(int,s.split())) for s in (base/f'{k}-v48.txt').read_text().splitlines()]
def change(net,body):
    assert hashlib.sha256(body.encode()).hexdigest()==ref[net]
    if net=='net38876':return update(body,[86,88,177],route('b')[:-2])
    if net=='u_wr.u_ld.u_enc0.i_data[78]':
        return update(body,[30,32,33,34,35,68,69,70,71],[(6,109136,189520)]+route('g')[3:-3]+[(6,108252,198160)])
    return body
if __name__=='__main__':create(*map(Path,sys.argv[1:]),change)
