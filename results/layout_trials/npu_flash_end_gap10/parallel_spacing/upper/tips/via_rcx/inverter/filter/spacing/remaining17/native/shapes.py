"""Translate only this checked, rectilinear VDD DEF to OpenDB arguments, in insertion order."""
from pathlib import Path
import re,sys,json
from collections import Counter
from grid import sha
def convert(file,dest):
    pattern=re.compile(r'^\s*(?:NEW|\+ ROUTED) (M\d) (\d+) \+ SHAPE (\w+) \( (\d+) (\d+) \) (?:(\w+)|\( (\d+) (\d+) \))(?: ;)?$')
    ops=[];k=Counter()
    with file.open() as src:
        for row in src:
            if ' SHAPE ' not in row:continue
            layer,width,style,x,y,via,x1,y1=pattern.fullmatch(row.rstrip()).groups()
            x,y,w=map(int,(x,y,width))
            assert style in {'DRCFILL','FOLLOWPIN','STRIPE'}
            if via:
                assert w==0
                args=['via',layer,style,x,y,via];k['via']+=1
            else:
                xx,yy=int(x1),int(y1)
                assert w>0 and not w%2 and ((x==xx)^(y==yy)) and x<=xx and y<=yy
                dx,dy=(w//2,0) if x==xx else (0,w//2)
                args=['metal',layer,style,x-dx,y-dy,xx+dx,yy+dy];k['metal']+=1
            ops.append(' '.join(map(str,args))+'\n')
    assert len(ops)==223050 and sum(k.values())==223050
    with dest.open('w') as f:f.writelines(reversed(ops))
    print('VDD insertions',k,sha(dest))
if __name__=='__main__':convert(*map(Path,sys.argv[1:]))
