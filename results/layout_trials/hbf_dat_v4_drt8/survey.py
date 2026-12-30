"""Track-level obstacle inventory from the full DEF. Include explicit wire-end lengths."""
from pathlib import Path
import sys,re
r=re.compile(r'\s*(?:NEW|\+ ROUTED) M(\d+)\s+(?:TAPER\s+)?\( (\d+) (\d+)(?: (\d+))? \) (?:\( (\*|\d+) (\*|\d+)(?: (\d+))? \)|([a-zA-Z]\S+))')
def run(src,out):
    unknown=[];total=0
    with src.open() as f,out.open('x') as o:
        for line in f:
            if line.startswith('NETS '):break
        for line in f:
            if line.startswith('    - '):
                k=line.split()[1].replace('\\','')
                continue
            if line.startswith('END NETS'):break
            if 'NEW M' not in line and '+ ROUTED M' not in line:continue
            hit=r.match(line)
            if not hit:
                unknown.append(line);continue
            l,x,y,ex,u,v,ev,tag=hit.groups()
            x=int(x);y=int(y)
            a=x if u in (None,'*') else int(u)
            b=y if v in (None,'*') else int(v)
            if max(a,x)<105850 or min(a,x)>112550 or max(b,y)<162000 or min(b,y)>279500:continue
            print(k,l,min(x,a),min(y,b),max(x,a),max(y,b),tag or '-',ex or '-',file=o)
            total+=1
    print('SEGMENTS',total,len(unknown),unknown[:2],flush=True)
    assert total>35000 and not unknown
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
