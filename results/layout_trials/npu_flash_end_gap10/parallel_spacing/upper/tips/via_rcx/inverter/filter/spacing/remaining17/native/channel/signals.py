"""Check exact name, metal layer and rectangle of every R3 signal terminal in the routed GDS."""
from collections import Counter
from pathlib import Path
import hashlib,json,sys
import klayout.db as db
from stream import lef_ports
if not __debug__:raise RuntimeError('Checks required')
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def main(gds,lef,out):
    source=sha(gds);view=sha(lef)
    assert source=='70824626ff2c6a11a7608be704c136989af72d133a0559310fec29f3dfec2bc4'
    assert view=='e996beabde1b7ca4765d98109d3ee05f39560269ee12f900008f300851c1f4d3'
    pins={(n,tuple(4*x for x in b)):name for name,n,b in lef_ports(lef) if n!=8}
    assert len(pins)==len(set(pins.values()))==6593
    layers=sorted({i for i,_ in pins})
    ly=db.Layout();lm=db.LayerMap()
    for j,n in enumerate(layers):lm.map(db.LayerInfo(n*10,0),j)
    o=db.LoadLayoutOptions();o.set_layer_map(lm,False);ly.read(str(gds),o)
    t=ly.top_cell()
    assert t.name=='npu_flash_end' and ly.dbu==0.00025
    confirmed=set();wrong=[];rows=Counter()
    for n in layers:
        for s in t.shapes(ly.layer(n*10,0)).each():
            b=s.bbox();k=(n,(b.left,b.bottom,b.right,b.top))
            if k not in pins:continue
            assert s.area()==b.area()
            if s.property(1)!=pins[k]:wrong.append([k,s.property(1),pins[k]])
            else:confirmed.add(k);rows[f'M{n}']+=1
    missing=pins.keys()-confirmed
    print('SIGNAL MATCH',len(confirmed),rows,'unmatched',len(missing),[(k,pins[k]) for k in sorted(missing)[:3]],'different',len(wrong),wrong[:3],flush=True)
    assert not missing and not wrong
    doc=dict(gds_sha256=source,lef_sha256=view,verified_signals=len(confirmed),
             by_metal=Counter('M'+str(k[0]) for k in confirmed),different_names=len(wrong),
             missing=len(missing),scope='Exact named top-cell metal rectangles, not a merged DRC')
    (out/'signals.json').write_text(json.dumps(doc,indent=1)+'\n')
if __name__=='__main__':main(*map(Path,sys.argv[1:4]))
