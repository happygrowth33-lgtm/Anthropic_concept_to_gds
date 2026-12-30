"""Extract a signal, supply and RAM obstacle snapshot around the two SRAM banks."""
import json, sys, re
from pathlib import Path
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from change import LINE
from verify import sha

pg=re.compile(r'\s*(?:NEW|\+ ROUTED) M(\d+) (\d+) \+ SHAPE (\S+) \( (\d+) (\d+) \) (?:\( (\d+) (\d+) \)|(\S+))')


def inventory(src, receipts, geom, dest):
    assert sha(src)==json.loads(receipts.read_text())['trial_def']
    groups=Counter()
    def output(name,layer,x,y,u,v,tag,width):
        if max(x,u)<89500 or min(x,u)>120500 or max(y,v)<86500 or min(y,v)>282500:
            return
        groups[tag]+=1
        print(name,layer,min(x,u),min(y,v),max(x,u),max(y,v),tag,width,file=o)
    with src.open() as f,dest.open('x') as o:
        for cell in json.loads(geom.read_text())['ram_boxes']:
            for k in range(2,5):
                output('macro',k,*cell['rect_nm'],'OBS',120)
        for line in f:
            if line.startswith('SPECIALNETS '):break
        for line in f:
            if line.startswith('END SPECIALNETS'):break
            if 'NEW M' not in line and '+ ROUTED M' not in line:continue
            m=pg.match(line)
            assert m,line[:134]
            k,w,shape,x,y,u,v,via=m.groups()
            k,w,x,y=map(int,(k,w,x,y))
            if k>7: continue
            if via:
                if k>=5:
                    # These arrays lie inside the stripes, with enclosure included below.
                    continue
                for l in [k,k+1]:
                    if l>1: output('pdn',l,x,y,x,y,'PDNV',48)
            elif k>1:
                output('pdn',k,x,y,int(u),int(v),'PWR',w)
        for line in f:
            if line.startswith('NETS '):break
        for line in f:
            if line.startswith('END NETS'):break
            if line.startswith('    - '):
                n=line.split()[1].replace('\\','')
            elif 'NEW M' in line or '+ ROUTED M' in line:
                hit=LINE.fullmatch(line.replace(' TAPER ', ' ', 1))
                assert hit,line[:96]
                layer,x,y,t,a,b,e,via,*patch=hit.groups()
                l=int(layer[1])
                x,y=int(x),int(y)
                if via:
                    output(n,l,x,y,x,y,via,0)
                elif a:
                    u=x if a=='*' else int(a)
                    v=y if b=='*' else int(b)
                    output(n,l,x,y,u,v,'-',0)
                else:
                    i,j,p,q=map(int,patch)
                    output(n,l,x+i,y+j,x+p,y+q,'RECT',0)
    assert all(groups[key] for key in ('VIA12','VIA67','PDNV','PWR','OBS','RECT','-'))
    print('OBSTACLES',groups,sha(dest))


if __name__=='__main__':
    inventory(*map(Path,sys.argv[1:]))
