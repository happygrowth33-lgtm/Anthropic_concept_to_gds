"""Read back every DEF record, require unchanged headers and all segments in the ECO."""
import re,sys,json,hashlib
from pathlib import Path
from collections import Counter

def parse(line):
    if line.startswith('+ ROUTED'): line=line[len('+ ROUTED'):].strip()
    elif line.startswith('NEW '): line=line[4:]
    key,x,y,op=re.fullmatch(r'(M[1-7]) \( (\d+) (\d+) \) (.+)',line).groups()
    if op.startswith('RECT'):return [key,x,y,'patch',*op.split()[2:-1]]
    if op.startswith('VIA'):return [key,x,y,'via',op]
    xx,yy=re.fullmatch(r'\( (\d+|\*) (\d+|\*) \)',op).groups()
    return [key,x,y,'wire',x if xx=='*' else xx,y if yy=='*' else yy]

def load(path,nets):
    allhash,other=hashlib.sha256(),hashlib.sha256()
    selected={}
    with path.open('rb') as f:
        inside=False
        for line in f:
            other.update(line)
            allhash.update(line)
            if line.startswith(b'NETS '):inside=True
            if line.startswith(b'END NETS'):inside=False
            if not inside or not line.startswith(b'    - '):continue
            pin=line.split()[1].decode()
            if pin not in nets:continue
            assert pin not in selected
            selected[pin]=[]
            for record in f:
                allhash.update(record)
                raw=record.decode().split(';')[0].strip()
                if raw:selected[pin].append(parse(raw))
                if b';' in record:break
    assert set(selected)==nets
    return allhash.hexdigest(),other.hexdigest(),selected

def stats(records):
    count=Counter(r[3] for r in records)
    assert sum(count.values())==len(records)
    return dict(**count,nm=sum(abs(int(a[0])-int(x))+abs(int(a[1])-int(y)) for layer,x,y,op,*a in records if op=='wire'))
def compare(source,test,plan,out):
    lines=[r.split('\t') for r in plan.read_text().splitlines()]
    nets={r[0] for r in lines}
    old,rest,routes=load(source,nets)
    new,same,updated=load(test,nets)
    assert rest==same and old!=new,(rest,same,old,new)
    moves={}
    for n in sorted(nets):
        expected=Counter(tuple(r[1:]) for r in lines if r[0]==n)
        got=Counter(tuple(r) for r in updated[n])
        assert expected==got,(n,expected-got,got-expected)
        assert {tuple(r) for r in routes[n] if r[0]=='M1'}=={tuple(r) for r in updated[n] if r[0]=='M1'}
        moves[n]=dict(original=stats(routes[n]),trial=stats(updated[n]))
    doc=dict(source_def=old,trial_def=new,unchanged_def=rest,signals=moves)
    out.write_text(json.dumps(doc,indent=2)+'\n')
    print('EXACT_ROUTES',moves)
if __name__=='__main__':compare(*map(Path,sys.argv[1:]))
