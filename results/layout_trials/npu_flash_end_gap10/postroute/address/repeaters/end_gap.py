"""Select local output tracks from two measured M2 end-of-line conflicts."""
import sys,json,re
from pathlib import Path
import review
from clock.sites import cells

def prepare(t,folder,lef,dest):
    for proof in ('route','check','register','inverter'):review.measure.verify(t/(proof+'.ok'))
    design=review.base(t)
    data=json.loads((folder/'plan.json').read_text())
    assert review.measure.sha(lef)==data['lef_sha256']
    width,height,pins=cells(lef)['BUFx16f_ASAP7_75t_R']
    assert (width,height)==(1188,270)
    plan=[]
    for group,n,peer,x,y,sy,ty,via,size in [
        ('inverter','upper_015','_00926_',337770,35370,35415,35487,337869,11),
        ('register','upper_004','net1370',466074,58050,58203,58239,466137,15)]:
        net=n+'_n'
        marks=(design/(group+'.drc')).read_text().split('violation type: ')[1:]
        assert len(marks)==3
        assert all(p.startswith('Lef58EolKeepOut\n') and set(re.findall('net:(\\S+)',p))=={peer,net}
                   and p.strip().endswith('on Layer M2') for p in marks)
        w,=[r for r in data['plan'] if r['new']==net]
        assert (w['name'],w['orient'],w['x'],w['y'],w['track'])==(n,'N',x,y,sy)
        # MY orientation puts the Y pin 27 nm from the west edge.
        assert any(a<=1161-9 and b<=ty-y-11 and c>=1161+9 and d>=ty-y+11 for a,b,c,d in pins['Y'])
        before=w['after']
        after=[[str(ty) if k==str(sy) else k for k in row] for row in before]
        assert len(before)==size and sum(a!=b for a,b in zip(before,after))==4
        assert after[-4:]==[
            ['M3',str(via),str(min(ty,w['m4'])),'wire',str(via),str(max(ty,w['m4'])),'',''],
            ['M2',str(via),str(ty),'via','VIA23'],
            ['M2',str(x+27),str(ty),'wire',str(via),str(ty),'',''],
            ['M1',str(x+27),str(ty),'via','VIA12']]
        plan.append(dict(group=group,pin=n+'/Y',end=w['end'],net=net,source_y_nm=sy,trial_y_nm=ty,
                         before=before,after=after,prior_markers=len(marks)))
    info=dict(parent_def_sha256=review.measure.sha(design/'6_final.def'),plan=plan)
    dest.mkdir(exist_ok=True)
    content={'plan.json':json.dumps(info,indent=2)+'\n','wires.tsv':''.join(
        '\t'.join([w['net'],*r])+'\n' for w in plan for r in w['after']),'sites.txt':(folder/'sites.txt').read_text()}
    for name,text in content.items():
        if (dest/name).is_file():assert (dest/name).read_text()==text
        else:(dest/name).write_text(text)
    for p in plan:print('EOL_PLAN',p['net'],p['prior_markers'],p['trial_y_nm']-p['source_y_nm'])
if __name__=='__main__':prepare(*map(Path,sys.argv[1:]))
