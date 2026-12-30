"""Screen equal-footprint clock changes, rejecting any inversion with an intermediate tap."""
from pathlib import Path
import gzip, hashlib, json, re, sys
from collections import defaultdict
import plan

evidence=Path(__file__).resolve().parents[1]/'measured/clock'
suffix='_ASAP7_75t_R'
def library(lef, libs):
    shapes={}
    for name,body in re.findall(r'^MACRO ((?:HB4xp67|INVx(?:p33|p67|1|5|6)|BUFx4f?)_ASAP7_75t_R)\s*(.*?)^END \1\b',lef.read_text(), re.M|re.S):
        w,h=re.search(r'SIZE ([\d.]+) BY ([\d.]+)',body).groups()
        pins={p:[tuple(round(float(k)*1000) for k in rect) for rect in re.findall(r'RECT ([\d.-]+) ([\d.-]+) ([\d.-]+) ([\d.-]+) ;',text)]
              for p,text in re.findall(r'^  PIN (A|Y|VDD|VSS)\n(.*?)^  END \1',body,re.M|re.S)}
        assert all(pins.get(k) for k in ['A','Y','VDD','VSS'])
        shapes[name]=(round(float(w)*1000),round(float(h)*1000),pins)
    funcs={}
    assert len(libs)==3 and {s.name.split('RVT_')[1][:2] for s in libs}=={'TT','FF','SS'}
    for lib in libs:
        text=gzip.decompress(lib.read_bytes()).decode()
        for name in shapes:
            cell=text.split(f'  cell ({name}) {{',1)[1].split('\n  cell (',1)[0]
            fn,=re.findall(r'^\s+function\s*:\s*"(!?A)"',cell,re.M)
            assert funcs.setdefault(name,fn)==fn
    return shapes,funcs

def read(stream,wanted):
    digest=hashlib.sha256()
    loc={}
    vias=defaultdict(list)
    wiring=defaultdict(dict)
    nets=defaultdict(list)
    mode=net=None
    keep=False
    prefixes=tuple('    - '+name+' ' for name in wanted)
    for raw in stream:
        digest.update(raw)
        line=raw.decode()
        if line.startswith('COMPONENTS '):mode='place'
        if line.startswith('NETS '):mode='route'
        if line.startswith(('END COMPONENTS','END NETS')):mode=None
        if mode=='place' and ('cp_d_' in line and line.startswith(prefixes)):
            name,cell=line.split()[1:3]
            x,y,o=re.search(r'\+ PLACED \( (\d+) (\d+) \) (N|FS) ;',line).groups()
            loc[name]=(cell,int(x),int(y),o)
        if mode!='route':continue
        if line.startswith('    - '):
            net=line.split()[1]
            keep='cp_d_' in line or 'cp_t_' in line or 'extra_clk_' in line
        if keep:
            for inst,term in re.findall(r'\( (\S+) ([A-Za-z_]\w*) \)',line):
                nets[net].append([inst,term])
                if inst in wanted:
                    assert term in ['A','Y'] and term not in wiring[inst]
                    wiring[inst][term]=net
            if ' VIA12' in line:
                vias[net].append(tuple(map(int,re.search(r'\( (\d+) (\d+) \) VIA12',line).groups())))
    assert set(loc)==set(wiring)==wanted
    return digest.hexdigest(),loc,wiring,nets,vias

def make(lef,libs,stream,out):
    known=json.loads((evidence/'landing.json').read_text())
    assert hashlib.sha256(lef.read_bytes()).hexdigest()==known['lef_sha256']
    shapes,funcs=library(lef,libs)
    base={f'cp_d_{key}_{n}':'BUFx4' for key,indices in plan.balanced.items() for n in indices}
    add={'cp_d_lane1_68':'BUFx4','cp_d_csr_24':'INVxp33','cp_d_csr_26':'INVxp33'}
    chains={'lane2':[159,147,148,149],'lane3':[153,154,155,130]}
    chains={k:[f'cp_d_{k}_{i}' for i in seq] for k,seq in chains.items()}
    for seq in chains.values():
        for n in seq:add[n]='INVx5' if n.endswith('_130') else 'INVx6'
    choices={**base,**add}
    digest,loc,wiring,nets,vias=read(stream,set(choices))
    assert digest==known['def_sha256']
    proof=[]
    inverted=set()
    for name,short in choices.items():
        old,x,y,orient=loc[name]
        new=short+suffix
        original=shapes[old]
        proposed=shapes[new]
        assert original[:2]==proposed[:2] and original[1]==270
        assert all(original[2][k]==proposed[2][k] for k in ['VDD','VSS'])
        if funcs[old]!=funcs[new]:inverted.add(name)
        pins={}
        for p in ('A','Y'):
            net=wiring[name][p]
            def fits(shape,pt):
                i,j=pt
                return any(a<=i<=c and b<=j<=d for a,b,c,d in shape[2][p])
            local=[(a-x,b-y if orient=='N' else 270-b+y) for a,b in vias[net]]
            access=[pt for pt in local if fits(original,pt)]
            assert access,(name,p,net,local)
            hits=all(fits(proposed,pt) for pt in access)
            pins[p]=dict(net=net,access_nm=access,centre_hit=hits)
        ok=all(pin['centre_hit'] for pin in pins.values())
        proof.append(dict(name=name,old=old,new=new,x=x,y=y,orient=orient,pins=pins,
                          function_before=funcs[old],function_after=funcs[new],centre_hit=ok))
        if not ok:print('VIA_MISMATCH',name,pins)
    assert inverted=={name for seq in chains.values() for name in seq}
    middle={}
    for branch,seq in chains.items():
        assert len(seq)%2==0
        for a,b in zip(seq,seq[1:]):
            n=wiring[a]['Y']
            assert n==wiring[b]['A'] and sorted(nets[n])==sorted([[a,'Y'],[b,'A']]),nets[n]
            middle[n]=nets[n]
    doc=dict(def_sha256=digest, lef_sha256=known['lef_sha256'],
             liberty_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in libs},
             changes=proof, chains=chains, intermediate_nets=middle,
             scope='Static parity and single-load test for two chains. This does not prove timing, pin enclosure or layout equivalence.')
    out.write_text(json.dumps(doc,indent=2)+'\n')
    print('CANDIDATES',len(proof),'CENTRES',sum(p['centre_hit'] for p in proof),'INVERTING',len(inverted),'UNTAPPED',len(middle))
if __name__=='__main__':
    make(Path(sys.argv[1]),list(map(Path,sys.argv[3:])),sys.stdin.buffer,Path(sys.argv[2]))
