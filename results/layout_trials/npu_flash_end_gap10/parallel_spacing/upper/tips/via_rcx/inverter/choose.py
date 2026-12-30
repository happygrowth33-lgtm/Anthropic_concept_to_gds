"""Select slow output inverters with an unused 54 nm site on their right."""
import csv,hashlib,json,re,sys
from collections import Counter
from pathlib import Path

if not __debug__:raise RuntimeError('Assertions are required')
suffix='_ASAP7_75t_R'
gate='INVx1'+suffix
strong='INVx2'+suffix
short='FILLERxp5'+suffix
long='FILLER'+suffix


def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def check_library(lef):
    raw=lef.read_text()
    parts={}
    widths={gate:162,strong:216,long:108,short:54}
    for cell,w in widths.items():
        body=raw.split('MACRO '+cell+'\n')[1].split('END '+cell+'\n')[0]
        assert 'ORIGIN 0 0 ;' in body and 'SYMMETRY X Y ;' in body
        assert 'SIZE %.3f BY 0.27 ;'%(w/1000) in body
        ports=dict(re.findall(r'^  PIN (\w+)\n(.*?)^  END \1$',body,re.M|re.S))
        assert set(ports)==({'VDD','VSS','A','Y'} if cell in (gate,strong) else {'VDD','VSS'})
        for port,yy in [('VDD',(0.261,0.279)),('VSS',(-0.009,0.009))]:
            assert re.findall('RECT (.+?) ;',ports[port])==['0 %.3f %.3f %.3f'%(yy[0],w/1000,yy[1])]
            assert 'LAYER M1' in ports[port]
        parts[cell]=ports
    for p in ('A','Y'):
        assert parts[gate][p]==parts[strong][p] and 'USE SIGNAL' in parts[gate][p]
    return widths


def components(src):
    with src.open() as f:
        for line in f:
            if line.startswith('COMPONENTS '):
                expected=int(line.split()[1])
                break
        n=0
        for line in f:
            if line=='END COMPONENTS\n':break
            row=line.split()
            assert row[0]=='-' and row[-1]==';'
            i=row.index('(')
            n+=1
            yield row[1],row[2],int(row[i+1]),int(row[i+2]),row[i+4]
        assert n==expected


def choose(lef,base,folder):
    assert digest(base)=='38df63683198b413116a9999fdd17f07ea33a2e1dd7a6f394dd79ad51c45525f'
    width=check_library(lef)
    sel={d['driver'].split('/')[0]:d for d in csv.DictReader((folder/'slew.csv').open())
         if d['group']=='l_d_output' and d['cell']=='INVx1'}
    assert len(sel)==827
    points={}
    for name,c,x,y,o in components(base):
        if name not in sel:continue
        assert c==gate and (x+162,y) not in points
        points[x+162,y]=(name,c,x,y,o)
    assert len(points)==len(sel)
    candidates={}
    reasons=Counter()
    for other,c,right,y,o in components(base):
        if (right,y) not in points:continue
        cell=points.pop((right,y))
        name,typ,x,_,orient=cell
        if c not in (short,long):
            reasons['decap' if c.startswith('DECAP') else 'nonspacer']+=1
            continue
        if o!=orient or o not in ('N','FS'):
            reasons['orientation']+=1
            continue
        assert other.startswith('FILLER_') and x%54==0 and y%270==0
        remain=([other,short,right+54,y,o] if c==long else None)
        assert x+width[strong]==right+54
        assert width[typ]+width[c]==width[strong]+(width[short] if remain else 0)
        candidates[name]=dict(old=cell,new=[name,strong,x,y,o],spacer=[other,c,right,y,o],
                              remain=remain,net=sel[name]['net'],ss_ps=float(sel[name]['slew_ps']),
                              cap_fF=float(sel[name]['cap_fF']))
        reasons['replace_long' if remain else 'use_short']+=1
    reasons['no_neighbor']=len(points)
    assert sum(reasons.values())==len(sel)
    assert len({d['spacer'][0] for d in candidates.values()})==len(candidates)
    doc=dict(parent_def=digest(base),lef=digest(lef),reasons=reasons,sites=candidates)
    (folder/'plan.json').write_text(json.dumps(doc,indent=1)+'\n')
    print('SITES',len(candidates),reasons,'max',max(d['ss_ps'] for d in candidates.values()))


if __name__=='__main__':
    choose(*map(Path,sys.argv[1:]))
