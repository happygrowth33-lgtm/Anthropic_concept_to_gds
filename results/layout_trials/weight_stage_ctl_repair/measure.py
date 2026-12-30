"""Audit the 10-buffer ECO against the original extraction and routing reports."""
from pathlib import Path
import json,gzip,sys,hashlib,re,collections,csv,statistics
root=Path(__file__).resolve().parent
repo=root.parents[2]
sys.path.insert(0,str(repo/'flow'))
import judge,lay
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def timings(path):
    corner=path.stem.rsplit('_',1)[1]
    stats={};over={}
    for line in path.read_text().splitlines():
        z=line.split()
        if z[:4]==['SIGNOFF','asap7','weight_stage_ctl',corner] and len(z)==6:
            try:stats[z[4]]=float(z[5])
            except ValueError:continue
        if z[:2]==['OVER','slew']:
            over[z[2]]=float(z[4])
    assert len(over)==stats['slew_violations']
    return stats,over
def check(parent,log):
    w=parent/'results/asap7/weight_stage_ctl/base'
    ch=Path(str(parent)+'.check')
    jobs=json.loads((lay.JOBS/(parent.name+'.json')).read_text())
    text,passed,complete=judge.judge(jobs,json.loads((repo/'flow/plan/judged_notes.json').read_text()))
    doc=json.loads((ch/'drc.json').read_text())
    outside={k:n for k,n in doc['origin']['wires'].items() if k not in judge.ROUTER}
    assert outside=={'M4.S.1':2}
    edges=[]
    with gzip.open(ch/'drc.lyrdb.gz','rt') as f:
        for line in f:
            if "category>'M4.S.1'" in line:
                assert '<comment>wires' in line
                edges.append([round(float(x)*1000) for x in re.findall(r'[\d]+\.[\d]+',line.split('edge: ')[1])])
    assert len(edges)==2 and all(len(z)==4 and z[1]==z[3] for z in edges)
    gap=abs(edges[0][1]-edges[1][1])
    assert gap==6 and {edges[0][0],edges[0][2]}=={edges[1][0],edges[1][2]}
    rtl=json.loads((parent/'sources.json').read_text())
    assert len(rtl)==1 and all(sha(repo/file)==v for file,v in rtl.items())
    baseline=timings(parent/'signoff_TT.txt')
    driver={};pins={}
    for l in (root/'weight_stage_ctl.drivers').read_text().splitlines():
        f=l.split()
        if not f:continue
        if f[0]=='DRIVE':
            driver[f[1]]=dict(src=f[2],cell=f[3],n=int(f[7]))
        elif f[0]=='SINK':
            assert f[2] not in pins
            pins[f[2]]=dict(net=f[1],violated=int(f[3]),x=int(f[5]),y=int(f[6]))
    tt=baseline[1]
    assert {p for p,v in pins.items() if v['violated']}==set(tt)
    data=log.read_text()
    chosen=re.findall(r'^\s*\{(net\d+) (\S+) (\S+) (\d+) (\d+) (\d+) (\S+) \{([^}]+)\}\}',(root/'weight_plan.tcl').read_text(),re.M)
    actual={net:(master,int(n),int(x),int(y)) for net,master,n,x,y in re.findall(r'^SLEW ECO (\S+) (\S+) (\d+) loads at (\d+) (\d+)',data,re.M)}
    split=dict(re.findall(r'^SPLIT (\S+) -> (\S+)',data,re.M))
    assert len(driver)==len(chosen)==len(actual)==len(split)==10
    assert len(set(split.values()))==10 and 'ECO 10 cells, 21 nets to route' in data
    rows=[];seen=set()
    for net,src,kind,total,x,y,buf,sinks in chosen:
        assert driver[net]==dict(src=src,cell=kind,n=int(total))
        master,n,locx,locy=actual[net]
        to=sinks.split()
        assert len(to)==n and master==buf and all(pins[p]['net']==net and p not in seen for p in to)
        seen.update(to)
        bad=[p for p in to if p in tt]
        assert bad
        rows.append(dict(net=net,driver=src,source_master=kind,branch=split[net],total_loads=int(total),moved_loads=n,original_slew_count=len(bad),original_max_ps=max(tt[k] for k in bad),buffer=master,x_nm=locx,y_nm=locy))
    assert set(tt)<=seen and len(tt)==49
    rc={k:timings(parent/f'signoff_{k}.txt')[0] for k in ['TT','SS','FF']}
    power=json.loads((ch/'drop.json').read_text())
    result=dict(run=parent.name,judge_text=text,judge_success=passed,all_evidence=complete,rtl=rtl,original_rtlil_sha256=sha(w/'1_1_yosys_canonicalize.rtlil'),
     parent_slew=len(tt),parent_worst_slew_ps=max(tt.values()),parent_timing=rc,
     parent_drop_sum_mv=round(power['VDD']['worst_mv']+power['VSS']['worst_mv'],3),
     parent_drc_issues=outside,m4_gap_nm=gap,m4_edges_nm=edges,
     original_slew_pins_selected=len(tt),all_selected_loads=len(seen),additional_cells=len(rows),affected_signals=len(rows)*2+1,
     note='Original extracted evidence and actual ECO insertion log. Do not transfer baseline slack, slew or IR drop to the rerouted candidate.')
    with (root/'buffers.csv').open('w') as f:
        wri=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        wri.writeheader();wri.writerows(rows)
    (root/'original.json').write_text(json.dumps(result,indent=2)+'\n')
    print('ORIGINAL',len(tt),max(tt.values()),len(rows),len(seen),gap,flush=True);print(text[:310])
if __name__=='__main__':check(*map(Path,sys.argv[1:]))
