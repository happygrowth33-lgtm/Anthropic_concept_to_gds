"""Build an offline Korean guide viewer from reopened trial records."""
from pathlib import Path
import sys,json
from balance import groups,table,PITCH,length,require,sha
def view(work,out):
    summary=json.loads((work/'review/summary.json').read_text())
    failed=json.loads((work/'rejected/summary.json').read_text())
    assert summary['hashes']['slew']==failed['hashes']['slew']
    assert summary['hashes']['upper']==sha(work/'upper/short.odb')
    a=groups(work/'slew/original.tsv');b=groups(work/'slew/reopened.tsv')
    b.update(groups(work/'upper/reopened.tsv'))
    clock=groups(work/'inventory/guides.tsv')['clknet_1_0_0_clk_regs']
    require(work/'drt/check.ok')
    assert a.keys()==b.keys() and len(a)==90
    meta={x['net']:x for x in json.loads((work/'slew/delta.json').read_text())['gains']}
    def render(group):
        points=[]
        for l,m,t,c,x,y,u,v in group:
            if l!=m:continue
            p=PITCH//2
            points.append([int(l[1]),(x+p)/1000,(y+p)/1000,(u-p)/1000,(v-p)/1000])
        return points
    signals=[dict(net=k,pre=render(a[k]),post=render(b[k]),before=length(a[k]),after=length(b[k]),pins=meta[k]['pins'])
             for k in sorted(a,key=lambda k:length(b[k])-length(a[k]))]
    ml={m:(int(w),int(h)) for m,w,h,macro in (r.split('\t') for r in (work/'inventory/masters.tsv').read_text().splitlines()) if macro=='1'}
    boxes=[]
    for r in (work/'upper/after-cells.tsv').read_text().splitlines():
        inst,m,o,x,y,pg=r.split('\t')
        if m in ml:boxes.append([int(x)/1000,int(y)/1000,*[v/1000 for v in ml[m]]])
    assert len(boxes)==31
    data=dict(signals=signals,boxes=boxes,clock=render(clock),measurements=summary['measurements']+
        [r for r in failed['measurements'] if r['variant']=='tree'],pins=summary['tt_violations']['upper'])
    html=Path(__file__).with_name('view.html').read_text()
    (out/'NPU-edge-A-closure-KO.html').write_text(html.replace('/*payload*/null',json.dumps(data,separators=(',',':')).replace('<',r'\u003c')))
    print('VIEW',len(signals),len(boxes),sum(r['before'] for r in signals),sum(r['after'] for r in signals))
if __name__=='__main__':view(*map(Path,sys.argv[1:]))
