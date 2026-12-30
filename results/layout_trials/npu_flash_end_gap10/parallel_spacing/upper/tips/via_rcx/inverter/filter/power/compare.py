"""Compare DRC rows including rule, class, window and exact DBU coordinates.
Usage: python3 compare.py DATA_DIRECTORY NEW_DIRECTORY
DATA_DIRECTORY holds before.json, after.json, markers.csv and original-drc.json.
"""
from pathlib import Path
from collections import Counter
import csv,json,sys,hashlib
if not __debug__:raise RuntimeError('Run with Python checks enabled')
def get(path):
    return json.loads(path.read_text())
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def key(r):
    return Counter((r['parent'],w,t,*box) for t,w,box,_ in r['markers'])
def totals(rows):
    return dict(sorted(Counter(w for (_,w,*_) in rows.elements()).items()))
def rules(rows,origin):
    return dict(sorted(Counter(t for (_,w,t,*_) in rows.elements() if w==origin).items()))
def main(data,out):
    a,b,orig=[get(data/name) for name in ('before.json','after.json','original-drc.json')]
    assert orig['windows']==990 and orig['origin']['power']=={'V5.M5.EN.1':101,'M8.S.8':16}
    assert orig['inside']['ucie_adapter_wrap']==dict(placed=1,layout=a['adapter_id'])
    for k in ('adapter_box','adapter_id','rules','dbu_nm','halo_nm'):assert a[k]==b[k]
    assert a['adapter_box']==[433728,5031936,2175552,5377536]
    assert a['dbu_nm']==.25 and a['halo_nm']==2000 and len(set(a['rules']))==len(a['rules'])==265
    assert a['tag']=='before' and b['tag']=='after' and a['gds_sha256']!=b['gds_sha256']
    with (data/'markers.csv').open() as f:
        prev=Counter((int(r['index']),'power',r['rule'],*[int(r[k]) for k in ('x0','y0','x1','y1')]) for r in csv.DictReader(f))
    assert prev.total()==117
    for doc in [a,b]:
        assert doc['crop'] and not any(doc[k] for k in ['approved','global_drc','latchup'])
        assert len(doc['rows'])==16
    before,after=Counter(),Counter()
    delta=[0]*9
    rows=[]
    for i,(s,t) in enumerate(zip(a['rows'],b['rows'],strict=True),3):
        assert s['parent']==t['parent']==i+969
        assert s['core_dbu']==t['core_dbu']==[649728*4*i//22,5370000,649728*4*(i+1)//22,5386177]
        assert len(s['metal_area_dbu2'])==len(t['metal_area_dbu2'])==9
        for j in range(9):delta[j]+=t['metal_area_dbu2'][j]-s['metal_area_dbu2'][j]
        u,v=key(s),key(t)
        before.update(u);after.update(v)
        rows.append([s['parent'],s['core_dbu'][0]/4,s['core_dbu'][2]/4,*[totals(x).get(y,0) for y in ('power','wires','cells') for x in (u,v)],(u-v).total(),(v-u).total()])
    assert Counter({k:n for k,n in before.items() if k[1]=='power'})==prev
    print('Before',totals(before),'after',totals(after),'added',totals(after-before),'removed',totals(before-after))
    print('Power after',rules(after,'power'),'metal area delta in DBU²',delta)
    print('Changes',[(k[:3],n) for k,n in list((after-before).items())[:6]])
    assert delta==[0,0,0,0,101*24*12*16,0,83*288*572*16,-443088*74*16,0]
    assert before-after==prev and not after-before and before.total()-after.total()==117
    d=dict(scope='north rail including the upper edge of ucie_adapter_wrap',windows=16,halo_nm=2000,
           rules=265,adapter_id=a['adapter_id'],adapter_box_dbu=a['adapter_box'],dbu_nm=.25,
           before=totals(before),after={w:totals(after).get(w,0) for w in sorted(totals(before))},
           removed=rules(before-after,'power'),added=(after-before).total(),matches_original=prev.total(),
           power_gaps_on_M8=1,power_marker_count_on_M8=16,
           area_change_nm2={f'M{i+1}':v//16 for i,v in enumerate(delta)},
           crop_sha256={doc['tag']:doc['gds_sha256'] for doc in (a,b)},
           evidence_sha256={k:sha(data/k) for k in ('before.json','after.json','markers.csv','original-drc.json')},
           rail_width_nm=[480,406],spacing_nm=[366,1012],top_clearance_nm=16,
           ideal_rail_sheet_ratio=480/406,global_drc=False,latchup=False,
           full_connectivity=False,sta=False,ir_drop=False,approved=False)
    out.mkdir()
    with (out/'windows.csv').open('x',newline='') as f:
        w=csv.writer(f)
        w.writerow('parent,x0_nm,x1_nm,power_before,power_after,wires_before,wires_after,cells_before,cells_after,removed,added'.split(','))
        w.writerows(rows)
    (out/'summary.json').write_text(json.dumps(d,indent=1)+'\n')
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
