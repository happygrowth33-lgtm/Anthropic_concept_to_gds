"""Run the unchanged project DRC window engine on 3 bands of a full tile.

The bands include the entire 1.728 µm channel plus two micrometres on
either side. Each engine window has its own additional two-micron halo.
No latch-up calculation or extrapolation to other areas is performed.
"""
from collections import Counter,defaultdict
from pathlib import Path
import sys,json,time
import drc_asap7 as drc

def check(gds,report):
    start=time.time()
    drc.start(str(gds))
    extent=drc.mdrc.extent()
    assert drc.mdrc.E.gds_top().decode()=='attn_tile'
    assert drc.DBU==0.00025
    assert set(drc.OURS)=={'attn_turn','attn_head','attn_spine','attn_trunk'}
    xs=[extent[0]+(extent[2]-extent[0])*i//63 for i in range(63)]+[extent[2]+1]
    found=defaultdict(Counter)
    markers=Counter()
    total=0
    names=set()
    windows=0
    parts=[]
    examples=defaultdict(list)
    for y in [70848,627264,1183680]:
        band=defaultdict(Counter)
        for left,right in zip(xs,xs[1:]):
            core=(left,4*(y-2000),right,4*(y+1728+2000))
            items,tags,area,_=drc.window(core)
            names.update(tags)
            windows+=1
            for key,origin,box,loc in items:
                found[origin][key]+=1
                band[origin][key]+=1
                markers[key]+=1
                total+=1
                if len(examples[origin,key])<3:examples[origin,key].append(loc)
        parts.append(dict(gap_bottom_nm=y,origin=band))
        print('CHECKED',y,'windows',windows,'markers',total,'wires',dict(found.get('wires',{})),flush=True)
    stats=dict(scope='Three 5.728 um horizontal bands centered on the inter-macro gaps, full-width. Latch-up excluded.',
               top='attn_tile',windows=windows,rules_reported=len(names),markers=total,
               counts=markers,origin=found,bands=parts,
               examples={o+' '+k:v for (o,k),v in examples.items()},
               seconds=round(time.time()-start))
    report.write_text(json.dumps(stats,indent=2)+'\n')
    print('BAND_TOTALS',dict(found.get('wires',{})),dict(found.get('power',{})),flush=True)

if __name__=='__main__':
    check(Path(sys.argv[1]),Path(sys.argv[2]))
