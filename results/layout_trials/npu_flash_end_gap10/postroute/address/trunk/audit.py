"""Check actual netlist changes, local geometry, SPEF connectivity and parent timing."""
import gzip, json, re, sys, shutil, hashlib
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import measure
from parasitics import read_spef
from clock.sites import cells

db=root/'measured'
dest=db/'trunk'
def main(trial,lane,ref,lib,out):
    dest.mkdir(exist_ok=True)
    board=Path((trial/'stage').read_text().strip())/'results/asap7/npu_flash_end/base'
    for flag in ('inputs','route.ok','check.ok'):measure.verify(trial/flag)
    measure.verify(lane/'clock/capture/TT.inputs')
    measure.verify(lane/'clock/capture/TT.ok')
    plan=(lane/'clock/capture/plan.txt').read_text()
    planned={a:(b,c) for a,b,c,x,y in map(str.split,plan.splitlines())}
    assert len(planned)==31
    (dest/'capture.txt').write_text(plan)
    assert measure.sha(ref)==json.loads((db/'clock/pair_nets.json').read_text())['digests']['6_final.v']
    def modules(p):
        triples=re.findall(r'^ (\S+) (\S+) +\((.*?)\);',p.read_text(),re.M|re.S)
        data={n:(m,body) for m,n,body in triples}
        assert len(data)==len(triples)
        return data
    old=modules(ref)
    new=modules(board/'6_final.v')
    assert len(old)==15068 and len(new)==15070
    assert old.keys()<=new.keys() and set(new)-set(old)=={'cp_b7_drive','cp_b7_delay'}
    assert {n for n in old if old[n]!=new[n]}==set(planned)|{'cp_b7'}
    assert {n for n in old if old[n][1]!=new[n][1]}=={'cp_b7'}
    assert all((old[n][0],new[n][0])==masters for n,masters in planned.items())
    def signals(instances,key):
        return dict(re.findall(r'\.(\w+)\((\w+)\)',instances[key][1]))
    assert signals(old,'cp_b7')==dict(A='cp_b6_n',Y='cp_b7_n')
    chain=['cp_b7','cp_b7_delay','cp_b7_drive']
    wires=['cp_b6_n','cp_b7_local_0','cp_b7_local_1','cp_b7_n']
    for n,a,b in zip(chain,wires,wires[1:]):
        assert signals(new,n)==dict(A=a,Y=b)
    proof=json.loads((db/'clock/branches.json').read_text())
    assert measure.sha(lib)==proof['lef_sha256']
    masters=cells(lib)
    placements={}
    ext={}
    net=None
    with (board/'6_final.def').open() as stream:
        for line in stream:
            if line.startswith('COMPONENTS '):
                assert int(line.split()[1])==358597
            if line.startswith('    - '):
                name=line.split()[1]
                if name in chain:
                    cell,x,y,o=re.search(r'- \S+ (\S+) \+ PLACED \( (\d+) (\d+) \) (\w+) ;',line).groups()
                    assert (cell,int(y),o)==(new[name][0],1192050,'N')
                    placements[name]=int(x)
                net=name if name in wires else None
                if net:ext[net]=[]
            if net:ext[net].append(line)
    assert len(ext)==4
    (dest/'local.def.txt').write_text(''.join(''.join(ext[k]) for k in wires))
    boundary=2592
    ports={}
    for n in chain:
        cell=new[n][0]
        width,height,pins=masters[cell]
        assert placements[n]==boundary and height==270
        ports[n]={}
        for pin,net in signals(new,n).items():
            coords=[(int(x),int(y)) for x,y in re.findall(r'\( (\d+) (\d+) \) VIA12', ''.join(ext[net]))]
            hits=[[x,y] for x,y in coords if any(a<=x-boundary<=c and b<=y-1192050<=d for a,b,c,d in pins[pin])]
            assert len(hits)==1,(n,pin,hits)
            ports[n][pin]=hits[0]
        boundary+=width
    assert boundary==4212 and ports[chain[0]]['A']==[2637,1192095] and ports[chain[-1]]['Y']==[4185,1192275]
    for i,n in enumerate(wires[1:-1]):
        x1,y=ports[chain[i]]['Y']
        x2,y2=ports[chain[i+1]]['A']
        assert y==y2 and x2-x1==54
        assert f'M2 ( {x1} {y} ) ( {x2} * )' in ''.join(ext[n])
    for stage in ('route','check'):
        log=(trial/f'{stage}.log').read_bytes()
        assert b'finished 0 peak' in log and b'[ERROR' not in log
        (dest/f'{stage}.log.gz').write_bytes(gzip.compress(log,mtime=0))
    assert 'TRUNK_PLACED 358597' in (trial/'route.log').read_text()
    reports=[]
    for r,x,y,a,b,size in re.findall(r'^LOCAL_CHECK (\w+) (\d+) (\d+) (\d+) (\d+) bytes=(\d+)$',(trial/'check.log').read_text(),re.M):
        report=board/(r+'.drc')
        assert int(size)==report.stat().st_size
        if int(size):shutil.copyfile(report,dest/report.name)
        reports.append(dict(name=r,box_nm=list(map(int,(x,y,a,b))),bytes=int(size)))
    assert {k['name'] for k in reports}=={'trunk','returns','csr'} and len(reports)==3
    result=dict(approved=False,scope='New internal clock wires and re-extracted parent when available. Local DRT boxes only. GDS geometry is checked separately. No LVS, full-chip DRC or formal equivalence.',
                components=358597,netlist_instances=len(new),clock_replacements=len(planned),via_centres_nm=ports,
                outside_slot_netlist_pin_changes=0,regions=reports,corners={},
                digests={p.name:measure.sha(p) for p in board.glob('6_final.*') if p.suffix in ('.def','.odb','.v','.sdc')})
    print('TRUNK',len(new),'logic and macro instances',len(reports),'boxes',sum(r['bytes'] for r in reports),'DRC bytes')
    if (trial/'extract.ok').exists():
        measure.verify(trial/'extract.ok')
        log=(trial/'extract.log').read_bytes()
        assert b'Extract 29227 nets' in log and b'TRUNK_EXTRACTED' in log and b'finished 0 peak' in log
        (dest/'extract.log.gz').write_bytes(gzip.compress(log,mtime=0))
        result['digests']['6_final.spef']=measure.sha(board/'6_final.spef')
        rc=read_spef(board/'6_final.spef',set(wires),'npu_flash_end')
        loads=[{'cp_b7/A','cp_t_link/A'},{'cp_b7_delay/A'},{'cp_b7_drive/A'},{'cp_t_adapter/A','cp_t_csr/A'}]
        result['nets']={}
        for net,driver,expected in zip(wires,['cp_b6']+chain,loads):
            r=rc[net]
            assert r['driver']==driver+'/Y' and r['loads']==expected
            result['nets'][net]=dict(driver=r['driver'],loads=sorted(expected),wire_fF=r['wire_fF'],resistors=r['resistors'])
            print(net,r['wire_fF'],r['resistors'])
        columns=[]
        for c in ('TT','FF','SS'):
            if not (trial/f'sta/{c}.ok').exists():continue
            data=measure.parent(trial/'sta',c)
            log=(trial/f'sta/{c}.log').read_bytes()
            assert ('TRUNK_TIMING '+c).encode() in log
            assert (trial/f'sta/{c}.inputs').read_text().splitlines()[:5]==(lane/f'parent/{c}.inputs').read_text().splitlines()[:5]
            data['metrics']=measure.stats(log.decode(),'npu_flash_end',c)
            data['worst']={}
            for mode in ('max','min'):
                pts=[(float(v),s,e) for v,s,e in re.findall(rf'^NEG {mode} ([-0-9.]+) (\S+) (\S+)$',log.decode(),re.M)]
                data['worst'][mode]=min(pts,default=None)
            (dest/f'{c}.log.gz').write_bytes(gzip.compress(log,mtime=0))
            result['corners'][c]=data
            values=[c,data['setup_ps'],data['hold_ps'],data['max']['all_negative'],data['min']['all_negative']]
            print('MEASURED',*values,data['worst'])
            columns.append([*values,*[data['metrics'][k] for k in ['setup_in_ps','hold_in_ps','setup_out_ps','hold_out_ps','slew_violations','cap_violations','clock_slew_at_macros_ps']]])
        if columns:measure.writecsv(out/'NPU-valid-trunk-KO.csv',['코너','상위 내부 셋업 (ps)','상위 내부 홀드 (ps)','내부 셋업 위반 단자','내부 홀드 위반 단자','입력 셋업 (ps)','입력 홀드 (ps)','출력 셋업 (ps)','출력 홀드 (ps)','전이 위반','부하 위반','매크로 최대 클록 전이 시간 (ps)'],columns)
    if (trial/'stream.ok').exists():
        for record in ('stream.inputs','gds.ok','stream.ok','archive.ok'):
            measure.verify(trial/record)
        stream=json.loads((trial/'geometry.json').read_text())
        assert stream['top']=='npu_flash_end' and stream['def_components']==stream['gds_instances']==result['components']
        assert stream['gds_via_references']==558362 and stream['maximum_origin_difference_um']==0
        assert stream['component_counts_by_master']['npu_rd_lane']==4
        assert 'No orphan cells' in (trial/'gds.log').read_text()
        for name in ('gds','geometry'):
            body=(trial/(name+'.log')).read_bytes()
            assert b'finished 0 peak' in body
            (dest/(name+'.log.gz')).write_bytes(gzip.compress(body,mtime=0))
        result['digests']['6_final.gds']=measure.sha(board/'6_final.gds')
        for record in ('stream.ok','archive.ok'):
            digest,filename=(trial/record).read_text().splitlines()[0].split('  ')
            result['digests'][Path(filename).name]=digest
        shutil.copyfile(trial/'geometry.json',dest/'stream.json')
        print('STREAM',stream['gds_instances'],stream['gds_via_references'])
    (dest/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
