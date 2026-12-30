"""Check physical strip pins, spine output assignment names, and both clock paths."""
from collections import Counter
import json
from pathlib import Path
import klayout.db as db
import sys
from inputs import sha,lef,dimensions
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from interface import pins,bbox
if not __debug__:raise RuntimeError('checks required')
def run(gds,src,ref,d):
    meta=json.loads(src.with_name('pins.json').read_text())
    doc=json.loads(gds.with_name('proof.json').read_text())
    assert meta['strip']==doc['source'] and sha(gds)==doc['sha256'] and sha(src)==meta['probes']
    assert sha(ref)=='280d7ba7abefd6b4e162583d9520f8a4c37a73daf5eb78ddedce2a94f173b52a'
    assert dimensions(ref)==(5184,6594864)
    v=ref.with_suffix('.v')
    assert sha(v)=='acef279a052ac087bafb66eeb8c1125d35a405e15469906e2da175b9992712a7'
    mapping={}
    for line in v.read_text().splitlines():
        if line.strip().startswith('assign '):
            _,p,eq,w=line.strip().rstrip(';').split()
            assert p not in mapping and eq=='='
            mapping[p]=w
    assert set(mapping)=={f'grp[{i}]' for i in range(16)}
    shapes=Counter((mapping.get(name,name),int(layer[1])*10,tuple(k*4 for k in b))
                   for name,_,_,layer,b in lef(ref))
    assert len(shapes)==len(set(k[0] for k in shapes))==shapes.total()==48
    layout=db.Layout();layout.read(str(gds))
    top=layout.top_cell()
    assert layout.dbu==.00025 and top.name==doc['top']
    assert layout.cell('npu_spine_pins') is None and layout.cell('npu_hbm_end_pins') is None
    sp,=[i for i in top.each_inst() if i.cell.name=='npu_spine']
    assert sp.property(1)=='u_spine' and sp.trans==db.Trans()
    assert bbox(sp.bbox())==(0,0,5184*4,6594864*4)
    assert Counter(pins(layout,sp.cell,251))==shapes
    direct=Counter()
    for layer in (40,50,60,70):
        for s in sp.cell.shapes(layout.layer(layer,0)).each():
            k=(s.property(1),layer,bbox(s.bbox()))
            if k in shapes and (s.is_box() or (s.is_path() and s.path.num_points()==2 and s.path.polygon().is_box())):
                direct[k]+=1
    assert not shapes-direct,shapes-direct
    lookup=Counter()
    with src.open() as f:
        for line in f:
            name,pin,layer,x,y=line.strip().split('\t')
            if name=='u_spine':lookup[mapping.get(pin,pin),int(layer),int(x),int(y)]+=1
    assert lookup==Counter((name,l,(a+c)//2,(b+e)//2) for name,l,(a,b,c,e) in shapes)
    assert 'ck_t[0]' in {k[0] for k in shapes} and 'ck_t[1]' in {k[0] for k in shapes}
    meta.update(strip=doc['sha256'],prior_strip=meta['strip'],spine_lef=sha(ref),spine_assigns=mapping,
                spine_metal=48,spine_signals=46,spine_supply=2)
    (d/'pins.json').write_text(json.dumps(meta,indent=2)+'\n')
    print('SPINE_TERMINALS_MATCH',shapes.total(),flush=True)
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
