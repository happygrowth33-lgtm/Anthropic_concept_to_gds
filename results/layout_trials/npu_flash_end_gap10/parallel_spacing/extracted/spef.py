"""Stream a paired SPEF comparison with exact record checks and capacitances in fF."""
import sys, json, itertools, hashlib, csv
from decimal import Decimal
from pathlib import Path
from collections import Counter

if not __debug__: raise ValueError("Assertions required")

def spef(path, digest):
    names = {}
    blocks = False
    namemap = False
    body = []
    with path.open('rb') as fh:
        for line in fh:
            if line.startswith(b"*DATE "):continue
            digest.update(line)
            if line.startswith(b"*D_NET "):
                blocks = True
                assert not body
                _, ident, cap = line.split()
                name = names[ident]
            if blocks:
                if body or line.startswith(b"*D_NET "):body.append(line)
                if line == b"*END\n":
                    yield name, Decimal(cap.decode())*1000, body
                    body=[]
            elif line.startswith(b"*NAME_MAP"):
                namemap = True
            elif line.startswith(b"*PORTS"):
                namemap = False
            elif namemap and line.strip():
                x,y=line.split()
                names[x]=y.decode().replace("\\","")
            elif line.startswith(b"*C_UNIT"):
                assert line.strip()==b"*C_UNIT 1 PF"
            elif line.startswith(b"*R_UNIT"):
                assert line.strip()==b"*R_UNIT 1 OHM"
    assert not body

def compare(parent, trial, edits, dst):
    selected = json.loads(edits.read_text())['edits']
    totals=Counter()
    seen=set()
    ids=[]
    left,right=hashlib.sha256(),hashlib.sha256()
    for p,t in zip(spef(parent,left),spef(trial,right),strict=True):
        net,c0,b=p
        n,c1,a=t
        assert n==net and n not in seen
        seen.add(net)
        kind=selected.get(net,{}).get('use','other')
        totals['records']+=1
        totals[kind]+=1
        if a!=b:
            totals['different']+=1
            totals[kind+'_different']+=1
        if c1!=c0:totals[kind+'_cap_changes']+=1
        if net in selected or a!=b:
            ids.append([net,kind,str(c0),str(c1),str(c1-c0),int(a!=b)])
    assert len(seen)==29402 and selected.keys()<=seen,(len(seen),set(selected)-seen)
    with dst.with_suffix('.csv').open('w') as f:
        w=csv.writer(f)
        w.writerow(['net','use','original_fF','candidate_fF','difference_fF','record_changed'])
        w.writerows(ids)
    info=dict(counts=dict(totals),original_except_date=left.hexdigest(),candidate_except_date=right.hexdigest(),
              same_except_date=(left.digest()==right.digest()),clocks=[row for row in ids if row[1]=='CLOCK'])
    print(totals,info["same_except_date"],info["clocks"])
    dst.with_suffix('.json').write_text(json.dumps(info,indent=2)+"\n")

if __name__=="__main__":compare(*map(Path,sys.argv[1:]))
