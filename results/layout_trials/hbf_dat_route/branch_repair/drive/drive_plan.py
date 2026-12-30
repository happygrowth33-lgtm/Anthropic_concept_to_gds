"""Grow only into vacant sites when every touched pin overlaps its original guide."""
from collections import defaultdict
from pathlib import Path
import re
import sys
import json
from slots import space


def library(path):
    models={}
    def nm(a):return round(float(a)*1000)
    for m in re.finditer(r'^MACRO ((?:BUF|OR[45])x\w+)_ASAP7_75t_R\n(.+?)^END \1_ASAP7_75t_R$',path.read_text(),re.M|re.S):
        key,text=m.groups()
        width=nm(re.search(r'SIZE ([.\d]+) BY 0.27 ;',text)[1])
        ports={}
        for p in re.finditer(r'^  PIN (\w+)\n(.*?)^  END \1$',text,re.M|re.S):
            name,info=p.groups()
            if 'USE SIGNAL' not in info:continue
            assert 'LAYER M1' in info and 'LAYER M2' not in info
            rects=[tuple(map(nm,s.split())) for s in re.findall(r'RECT (.*?) ;',info)]
            assert rects and min(map(len,rects))==max(map(len,rects))==4
            ports[name]=rects
        models[key]=(width,ports)
    return models


def boxes(geom,model,left,pin):
    w,ports=model
    rot=geom['orient']
    assert rot in ('R0','MX','MY','R180')
    for x,y,u,v in ports[pin]:
        if rot in ('MY','R180'):x,u=w-u,w-x
        if rot in ('MX','R180'):y,v=270-v,270-y
        yield x+left,y+geom['y'],u+left,v+geom['y']


def overlap(rect,access):
    x,y,u,v=rect
    a,b,c,d=access
    return min(min(u,c)-max(x,a),min(d,v)-max(y,b))


def compatible(s,model,left,taps):
    if set(s['pins'])!=set(model[1]):return False
    for p,(key,x,y,n) in s['pins'].items():
        def dist(r):
            a,b,c,d=r
            return max(a-x,x-c,b-y,y-d,0)
        matches=sorted((dist(r),r) for r in taps[key])
        if not matches or matches[0][0]>80 or (len(matches)>1 and matches[1][0]==matches[0][0]):return False
        if max(overlap(r,matches[0][1]) for r in boxes(s,model,left,p))<16:return False
    return True


def options(s):
    k=s['kind']
    if k in ('OR4x1','OR5x1'):return [k[:-1]+'2']
    if k=='BUFx6f':return []
    if s['length']<11500 and s['loads']<7:return []
    if k=='BUFx2':
        return (['BUFx6f','BUFx5'] if s['length']>=35000 else [])+['BUFx4','BUFx3']
    if k=='BUFx3':
        return (['BUFx8','BUFx6f'] if s['loads']>=20 else ['BUFx6f'])+['BUFx5','BUFx4']
    raise ValueError(k)


def plan(loc,lef):
    slots,taps=space(loc)
    lib=library(lef)
    edits=[]
    occupied=[]
    for name,s in sorted(slots.items(),key=lambda t:(t[0] not in ['place24999','place24998'],-t[1]['length'])):
        before=s['kind']
        x,y,x2=s['x'],s['y'],s['x2']
        assert x2-x==lib[before][0]
        for after in options(s):
            width=lib[after][0]
            extra=(width-(x2-x))//54
            assert extra>=1 and width-(x2-x)==54*extra
            offsets=[i for i in range(extra+1) if i<=s['left'] and extra-i<=s['right']]
            for i in sorted(offsets,key=lambda t:abs(2*t-extra)):
                left=x-i*54
                if any(b==y and a<left+width and left<c for a,b,c in occupied):continue
                if not compatible(s,lib[before],x,taps):continue
                if not compatible(s,lib[after],left,taps):continue
                edits.append([name,before,after,x,y,left,width,s['orient'],s['length'],s['loads']])
                occupied.append((left,y,left+width))
                break
            else:continue
            break
    assert edits
    (loc/'changes.tsv').write_text(''.join('\t'.join(map(str,row))+'\n' for row in edits))
    print('DRIVE_CANDIDATES',len(edits))
    for e in edits:print(e[0],e[1],e[2],e[5]-e[3],e[8],e[9])


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    plan(*map(Path,sys.argv[1:]))
