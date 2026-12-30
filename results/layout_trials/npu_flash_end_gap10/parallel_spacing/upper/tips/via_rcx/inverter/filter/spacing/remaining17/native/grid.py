"""Isolate all VDD shapes from complete, identified I126 and R3 DEFs and validate their delta."""
import hashlib,sys,json
from pathlib import Path
from collections import Counter
if not __debug__:raise ValueError("Enable assertions")
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def extract(p):
    with p.open('rb') as src:
        prefix=[next(src) for _ in range(6)]
        for line in src:
            if line.startswith(b'VIAS '):break
        vias=[line]
        for line in src:
            vias.append(line)
            if line.startswith(b'END VIAS'):break
        for line in src:
            if line.startswith(b'SPECIALNETS '):break
        assert line==b'SPECIALNETS 2 ;\n'
        assert next(src)==b'    - VDD ( PIN VDD ) ( * VDD ) + USE POWER\n'
        grid=[]
        for line in src:
            if line.startswith(b'    - VSS '):break
            grid.append(line)
        assert line==b'    - VSS ( PIN VSS ) ( * VSS ) + USE GROUND\n'
        gnd=hashlib.sha256()
        for line in src:
            if line.startswith(b'END SPECIALNETS'):break
            gnd.update(line)
        assert line==b'END SPECIALNETS\n'
    return b''.join(prefix),b''.join(vias),grid,gnd.hexdigest()
def main(base,candidate,patch,out):
    s,t=sha(base),sha(candidate)
    assert s=='c7a8f95ea45ddf9c464512c1fbdd209557629cebcdb4ff8dcf131967d7b2cd35'
    assert t=='0f4948a29a305471ead13ceb280afbecb3341ce4d70a2745087545fe6a18c30c'
    a,vi,old,g0=extract(base)
    b,vj,new,g1=extract(candidate)
    assert a==b and vi==vj and g0==g1
    assert len(old)==len(new) and old[0]==new[0] and old[-1]==new[-1]
    assert sum(b'+ ROUTED' in l for l in old)==1
    pairs=Counter((x.lstrip(),y.lstrip()) for x,y in zip(old,new,strict=True) if x!=y)
    assert len(pairs)==sum(pairs.values())==272
    expected=Counter((bytes.fromhex(x),bytes.fromhex(y)) for _,k,_,x,y in json.loads(patch.read_text())['changes'] if k=='POWER')
    assert pairs==expected
    fmt=b'SPECIALNETS 1 ;\n    - VDD + USE POWER\n'
    tail=b'END SPECIALNETS\nEND DESIGN\n'
    pre=a+vi+b'COMPONENTS 0 ;\nEND COMPONENTS\n'+fmt
    out.mkdir(exist_ok=True)
    for name,pre0,rows in [('old',pre,old),('new',pre,new),('power',a+fmt,new)]:
        with (out/(name+'.def')).open('wb') as f:f.write(pre0);f.writelines(rows);f.write(tail)
    k=Counter(x.split()[1].decode()+'_'+('via' if x.split()[2]==b'0' else 'wire') for x,y in pairs)
    report=dict(source=s,target=t,power_records=len(new),changes=dict(k),supply_operations=272,
                via_definitions=hashlib.sha256(vi).hexdigest(),vss_unchanged=g0)
    (out/'grid.json').write_text(json.dumps(report,indent=1)+'\n')
    print("Compared",len(new),k,g0,flush=True)
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
