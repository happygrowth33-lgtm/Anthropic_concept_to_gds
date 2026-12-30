"""Compare direct point-to-point wire length lower bounds for the HBF strip."""
from collections import defaultdict
import csv
import json
import fnmatch
from pathlib import Path
from argparse import ArgumentParser
from check_child import abstract, nm


def rows(file):
    with file.open() as inp:
        return list(csv.DictReader(inp,delimiter='\t'))


def audit(job, runs, floorplan, db, early, out):
    children=json.loads(job.read_text())['kv']['MACROS'].split()
    before={Path(x).name.split('_asap7_')[0]:runs/x for x in children}
    placements=[line.split() for line in floorplan.read_text().splitlines() if line.startswith('*')]
    instances=rows(db/'blocks.tsv')
    blocks={}
    assert len(placements)==len(instances)==len(before)==9
    plan={}
    physical={}
    die={'width':643680,'height':2488320}
    for inst in instances:
        name=inst['master']
        match=[p for p in placements if fnmatch.fnmatchcase(inst['inst'],p[0])]
        assert len(match)==1 and match[0][-1]=='R0'
        x,y=map(nm,match[0][1:3])
        w,h=int(inst['w']),int(inst['h'])
        if inst['status']!='NONE':
            assert inst['orient']=='R0' and (x,y)==(int(inst['x']),int(inst['y'])),inst
        assert x>=540 and y>=540 and x+w<=die['width']-540 and y+h<=die['height']-540
        for other in blocks.values():
            xx,yy,ww,hh=[other[k] for k in ('x','y','width','height')]
            assert x>=xx+ww or y>=yy+hh or x+w<=xx or y+h<=yy
        blocks[name]=dict(inst=inst['inst'],x=x,y=y,width=w,height=h,status=inst['status'])
        sub=Path('results/asap7')/name/'base'/(name+'.lef')
        dims,original=abstract(before[name]/sub)
        revised=original
        if name in ('hbf_rd_core','hbf_dat'):
            dims_new,revised=abstract(early/name/sub)
            assert dims_new==dims and original.keys()==revised.keys()
        assert dims==[w,h]
        for directory,target in [(original,plan),(revised,physical)]:
            for pin,(direction,geometries) in directory.items():
                if pin in ('VSS','VDD'):continue
                assert len(geometries)==1,(name,pin)
                layer,x0,y0,x1,y1=geometries[0]
                assert (x0+x1)%2==0 and (y0+y1)%2==0
                target[name,pin]=(x+(x0+x1)//2,y+(y0+y1)//2,layer,direction)
    ends=rows(db/'ports.tsv')
    nets=defaultdict(list)
    for row in ends:
        endpoint=(row['master'],row['pin'])
        assert row['direction']==physical[endpoint][3],endpoint
        if row['ports']=='0' and row['terminals']=='2':
            nets[row['net']].append(endpoint)
    pairs={n:pins for n,pins in nets.items() if len(pins)==2 and pins[0][0]!=pins[1][0]}
    results=defaultdict(list)
    out.mkdir(exist_ok=True,parents=True)
    with (out/'pairs.csv').open('w',newline='') as fp:
        table=csv.writer(fp)
        table.writerow(['net','first','first_pin','second','second_pin','original_nm','updated_nm','difference_nm','x1_nm','y1_nm','x2_nm','y2_nm','same_track'])
        for n,ab in sorted(pairs.items()):
            a,b=sorted(ab)
            values=[]
            for ports in (plan,physical):
                x,y,la,ad=ports[a]
                u,v,lb,bd=ports[b]
                assert {ad,bd}=={'INPUT','OUTPUT'},(n,a,b)
                straight=la==lb and ((la in ('M4','M6','M8') and y==v) or (la in ('M5','M7','M9') and x==u))
                values.append((abs(x-u)+abs(y-v),straight))
            (old,old_line),(new,new_line)=values
            results[a[0],b[0]].append((n,old,new,old_line,new_line))
            table.writerow([n,*a,*b,old,new,new-old,x,y,u,v,int(new_line)])
    def stats(data):
        return dict(nets=len(data),prior_hpwl_nm=sum(d[1] for d in data),current_hpwl_nm=sum(d[2] for d in data),
                    shorter=sum(d[1]>d[2] for d in data),longer=sum(d[1]<d[2] for d in data),
                    prior_same_track=sum(d[3] for d in data),current_same_track=sum(d[4] for d in data),
                    longest_nm=max(d[2] for d in data))
    overview=dict(source=job.stem,units='nm',scope='Pin center Manhattan lower bounds for direct two-terminal inter-macro nets. Excludes power, top ports, logic and multi-drop connections. No routability or timing inference.',
                  die=die,blocks=blocks,connected_macro_terminals=len(ends),total=stats([v for vs in results.values() for v in vs]),
                  groups={' '.join(k):stats(v) for k,v in sorted(results.items())})
    (out/'channel.json').write_text(json.dumps(overview,indent=2)+'\n')
    print('direct nets',overview['total'])
    print('read-data',overview['groups']['hbf_dat hbf_rd_core'])


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    for option in ('job','runs','floorplan','db','early','out'):parser.add_argument(option,type=Path)
    audit(**vars(parser.parse_args()))
