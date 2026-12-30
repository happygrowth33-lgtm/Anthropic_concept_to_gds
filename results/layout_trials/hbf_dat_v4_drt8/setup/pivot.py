"""Shift only horizontal M6 segments and their paired V6 contacts. Keep M7 track assignments."""
from pathlib import Path
import sys

def choose(src,obstacles,out):
    rows=[list(map(int,line.split())) for line in src.read_text().splitlines()]
    points=[]
    for j in range(0,len(rows),2):
        k,x,y=rows[j]
        if k==6 and y in (109072,206864,215184):
            lo,hi=sorted((x,rows[j+1][1]))
            assert rows[j-1]==[7,x,y] and rows[j+2]==[7,rows[j+1][1],y]
            prev,post=sorted((rows[j-2][2],rows[j+3][2]))
            points.append((lo,hi,y,j,prev,post))
    assert len(points)==3
    records=[[] for p in points]
    for row in obstacles.open():
        name,k,x,y,u,v,t,w=row.split()
        if name=='net30864' or k not in ('5','6','7') or (k=='5' and t!='VIA56'):continue
        x,y,u,v=map(int,(x,y,u,v))
        for r,(lo,hi,c,*_) in zip(records,points):
            if x<=hi+380 and u>=lo-380 and y<c+7300 and v>c-7300:
                r.append((k,x,y,u,v,t))
    chosen=[]
    for (lo,hi,c,j,prev,post),obs in zip(points,records):
        def clear(yn):
            if yn<=prev+500 or yn>=post-500:return False
            for k,x,y,u,v,t in obs:
                # M6 tracks and cut centers within one end enclosure.
                if k in ('5','6'):
                    r=232 if t=='PWR' else 80
                    if y-r<yn<v+r and x-r<hi and u+r>lo:
                        if y==yn or t=='PWR' or not (x<lo-100 and u>hi+100) and (abs(x-lo)<=72 or abs(x-hi)<=72 or abs(u-lo)<=72 or abs(u-hi)<=72):
                            return False
                        if t not in ('-', 'PWR') and y==yn:return False
                # M7 overlap along extensions and nearby V6 / M7 line ends.
                if k=='7' or t=='VIA67':
                    for xx in (lo,hi):
                        if x<=xx<=u and y<max(c,yn)+96 and v>min(c,yn)-96:
                            if y-96<yn<v+96 or (yn<c and y<=c-96 and v>=yn) or (yn>c and y>=c+96 and v<=yn):
                                return False
                        if x-80<xx<u+80 and min(abs(yn-y),abs(yn-v))<88:return False
            return True
        valid=[y for d in range(64,6900,64) for y in [c+d,c-d] if clear(y)]
        print('TRACK',c,len(valid),valid[:6],flush=True)
        chosen.append(valid)
    if not all(chosen):return
    for (lo,hi,c,j,*_),valid in zip(points,chosen):
        yn=valid[0]
        for i in range(j-1,j+3):
            assert rows[i][2]==c
            rows[i][2]=yn
    out.write_text(''.join(' '.join(map(str,line))+'\n' for line in rows))

if __name__=='__main__':
    choose(*map(Path,sys.argv[1:]))
