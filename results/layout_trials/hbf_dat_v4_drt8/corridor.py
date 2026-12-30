"""Apply the selected grid proposals to the unmodified source. Collapse redundant U-turns."""
from change import create
import sys,hashlib
from pathlib import Path
if not __debug__:raise RuntimeError()
base=Path(__file__).resolve().parent/'candidates'
ref={k:v for v,k in (row.split() for row in (base/'nets.sha').read_text().splitlines())}
cases={
'net21600':('a',[*range(10,15),*range(16,23),24,*range(38,43),*range(44,51),56]),
'net38876':('both',[86,88,177]),
'net20962':('c',[18,28,29,30,31,33,53,64,65,66,67]),
'u_wr.u_ld.u_enc1.i_data[69]':('e',[10,11,12,16,24,27,28,35]),
'u_wr.u_ld.u_enc1.i_data[95]':('f',[19,43,44,46,70,91,92,96])}
def path(key):
    points=[tuple(map(int,l.split())) for l in (base/(key+'14.txt')).read_text().splitlines()]
    if key=='both':points=points[:-2]
    if key=='c':
        points=[(5,107676,229840)]+points[7:-2]
        points[-1]=(6,108636,242704)
    if key=='e':
        points=points[:-2];points[-1]=(6,108048,228816)
    if key=='f':
        points=points[2:];points[0]=(6,108636,199952)
    assert len(points)%2==0
    result=[]
    for (k,x,y),(l,a,b) in zip(points,points[1:]):
        h=min(k,l)
        if k!=l:
            assert (x,y)==(a,b) and abs(k-l)==1
            result.append(f'      NEW M{h} ( {x} {y} ) VIA{h}{h+1}')
        else:
            assert (x==a)!=(y==b) and (x==a)==bool(k%2)
            part=f'* {max(y,b)}' if x==a else f'{max(x,a)} *'
            result.append(f'      NEW M{k} ( {min(x,a)} {min(y,b)} ) ( {part} )')
    return result
def change(net,body):
    assert hashlib.sha256(body.encode()).hexdigest()==ref[net]
    if net not in cases:return body
    key,drop=cases[net]
    old=body.rstrip().removesuffix(';').rstrip().splitlines()
    assert max(drop)<=len(old)
    rows=[s.rstrip() for i,s in enumerate(old,1) if i not in drop]
    return '\n'.join(rows+path(key))+' ;\n'
if __name__=='__main__':create(*map(Path,sys.argv[1:]),change)
