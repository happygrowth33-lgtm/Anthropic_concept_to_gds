"""Specialize the project's route proposal engine for the two-SRAM channel."""
from pathlib import Path
import sys


def specialize(source,dest):
    t=source.read_text()
    assert 'x0=106030;x1=112350;' in t
    t=t.replace('if(argc!=11)return 9;', 'if(argc!=13)return 9;')
    t=t.replace('x0=106030;x1=112350;', '''x0=atoi(argv[11]);x1=atoi(argv[12]);
 if(x0<90000 || x1>120000 || x0>=x1 || min(start.y,end.y)-expand<87000 || max(start.y,end.y)+expand>282000)return 9;''')
    t=t.replace('if(n==net||v<lowerY-100||y>upperY+100)continue;', '''if(n==net||v<lowerY-400||y>upperY+400||u<x0-400||x>x1+400)continue;
   if(tag=="OBS"){block(l,x,y,u,v,120);continue;}
   if(tag=="PWR"||tag=="PDNV"){
     int wide=stoi(w)/2 + halfWidth[l]*3;
     if(l>=6)wide=max(232,wide);
     if(l==4)wide=max(72,wide);
     block(l,x,y,u,v,wide);continue;
   }''')
    i=t.index(' for(int m=2;m<=4;m++)block')
    j=t.index(' for(int m=2;m<=7;m++)for(auto',i)
    t=t[:i]+t[j:]
    # Hold the project track grids, gap requirements and edge checks fixed.
    # Prefer upper metal and fewer vias on long connections.
    t=t.replace('heap.emplace(cost+d+180+penalty,next,key,q.x,q.y);','''const int cost_per_nm[]={0,0,8,8,5,4,2,2};
     heap.emplace(cost+d*cost_per_nm[intervals[node].l]+1600+penalty,next,key,q.x,q.y);''')
    assert '106812' not in t
    dest.write_text(t)


if __name__=='__main__':
    specialize(*map(Path,sys.argv[1:]))
