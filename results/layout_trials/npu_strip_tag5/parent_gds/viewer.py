"""Offline clock cross-probe from the two DEF fixtures and their actual LEF geometry."""
from pathlib import Path
import json
import sys
from inputs import nets,lef,sha
from shapes import masters,wire
from report import read


def model(root,tech,measurement):
    record=read(root/'build/inputs.json')
    trial=read(root/'build/npu_strip_parent.json')
    assert sha(tech)==trial['tech_sha256'] and measurement['def_sha256']==trial['def_sha256']
    vias=masters(root/'build/npu_strip.def',tech)
    chips=[]
    pins=[[],[]]
    for name,kind,x,y,ori in trial['placement']:
        w,h=record['interfaces'][kind]['size_nm']
        chips.append([name,kind,x,y,w,h])
        if kind not in ['mac_tile_fp4_core','npu_spine']:continue
        ref=root/'refs'/(kind+'.lef')
        assert sha(ref)==record['interfaces'][kind]['selected']
        for p,_,_,l,(a,b,c,d) in lef(ref):
            if kind=='npu_spine' and p in record['changed']:i=record['changed'].index(p)
            elif kind=='mac_tile_fp4_core' and p=='clk':i=int(name[5])
            else:continue
            assert l=='M4'
            if ori=='FS':b,d=h-d,h-b
            pins[i].append(['PIN',a+x,b+y,c+x,d+y])
    layers=[]
    for fixture,version in [('rawclk','original'),('fixclk','corrected')]:
        f=root/(fixture+'/clocks.def')
        assert sha(f)==record[version+'_clock_sha256']
        trace=[]
        for i,(label,body) in enumerate(sorted(nets(f))):
            assert label==record['changed'][i] and len(pins[i])==2
            items=list(pins[i])
            for layer,rect in wire(body):
                if layer in vias:
                    x,y=rect
                    for l,(a,b,c,d) in vias[layer]:
                        items.append([l,a+x,b+y,c+x,d+y])
                else:items.append([layer,*rect])
            a,b,c,d=next(v[1:] for v in items if v[0]=='M6' and v[3]-v[1]>1000)
            assert c-a==244128+160 and d-b==160
            trace.append(dict(name=label,y=(d+b)//2,boxes=items))
        layers.append(trace)
    return dict(chips=chips,layers=layers,summary=measurement)


if __name__=='__main__':
    root,tech,report,output=map(Path,sys.argv[1:])
    raw=json.dumps(model(root,tech,read(report)),ensure_ascii=False,separators=(',',':'))
    assert '<' not in raw
    page=Path(__file__).with_name('viewer.html').read_text().replace('/*TRIAL*/',raw)
    output.write_text(page)
    print('CLOCK_VIEW',output.stat().st_size,sha(output))
