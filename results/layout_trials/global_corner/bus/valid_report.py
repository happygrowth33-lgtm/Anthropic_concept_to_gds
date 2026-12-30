"""Per-corner path audit of all four write-enable trees on the edge A copy."""
import csv,json,re,sys
from pathlib import Path
from collections import Counter
from inputs import sha,require
from collect import export

def read_tree(bus):
    v=bus/'valid'
    require(v/'tree.ok')
    assert sha(v/'hold.tsv')==sha(v/'trim.tsv')
    with (v/'hold.tsv').open() as f:
        tree=list(csv.DictReader(f,delimiter='\t'))
    result=[]
    for lane in range(4):
        group=[r for r in tree if int(r['lane'])==lane]
        nets={r['net']:r for r in group}
        kind=Counter(r['kind'] for r in group)
        assert kind['memory']==4 and kind['logic']==5
        assert all(int(nets[k]['loads'])==n for k,n in Counter(r['net'] for r in group).items())
        assert {r['sink'].replace('\\','') for r in group if r['kind']=='memory'}=={f'lane[{lane}].u_f.m.col[{j}].u_ram' for j in range(4)}
        result.append(dict(lane=lane,nets=len(nets),buffers=kind['buffer'],branches=sum(int(r['loads'])>1 for r in nets.values()),
            max_buffer_depth=max(int(r['depth']) for r in group),guide_nm=sum(int(r['length_nm']) for r in nets.values()),
            memory_loads=kind['memory'],logic_loads=kind['logic']))
    assert sum(r['buffers'] for r in result)==84
    return result

def paths(bus,c,case='valid'):
    sta=bus/case/'sta'
    require(sta/(c+'.ok'))
    meta=sta/(c+'.json')
    info=json.loads(meta.read_text())['inputs']
    base=json.loads((bus/'hold/sta'/(c+'.json')).read_text())['inputs']
    assert info.pop('check.tcl')==sha(sta/'check.tcl')
    base.pop('check.tcl')
    assert info.pop('guided_odb')==sha(bus/('hold' if case=='valid' else case)/'short.odb')
    base.pop('guided_odb')
    assert info==base
    text=(sta/(c+'.log')).read_text()
    assert 'GRT_VALIDATED npu_edge_a '+c+' '+sha(meta) in text and 'finished 0 peak' in text and '[ERROR' not in text
    result={}
    for mode,value,lane,pin in re.findall(r'^ENABLE_PATH (max|min) ([-\d.]+) f_v\[(\d)\] (\S+)$',text,re.M):
        assert pin.startswith(f'lane[{lane}].')
        sel=result.setdefault((int(lane),pin),{})
        assert mode not in sel
        sel[mode]=float(value)
    assert len(result)==68 and all(len(v)==2 for v in result.values())
    for i in range(4):
        for mode in ('max','min'):assert f'ENABLE_COUNT f_v[{i}] {mode} 17 4' in text
        assert sum(l==i and p.endswith('u_ram/we') for l,p in result)==4
    return result

def report(bus,out):
    folder=Path(__file__).resolve().parent/'measured/valid'
    tree=read_tree(bus)
    records=[]
    values=[['코너','입력','목적지','종류','자체 셋업 (280 ps)','공통 셋업 (200 ps)','홀드 (ps)','공통 셋업 위반','홀드 위반']]
    for c in ['TT','FF','SS']:
        table=paths(bus,c)
        for fp in [c+'.log',c+'.json','check.tcl']:
            export(bus/'valid/sta'/fp,folder/(fp+('.gz' if fp.endswith('log') else '')))
        for i in range(4):
            rows=[(p,v) for (l,p),v in table.items() if l==i]
            assert len(rows)==17
            pin,worst=min(rows,key=lambda x:x[1]['max'])
            low,hold=min(rows,key=lambda x:x[1]['min'])
            result=dict(corner=c,lane=i,worst_setup=pin,setup_ps=worst['max'],common_ps=round(worst['max']+80,5),
                        min_hold=low,hold_ps=hold['min'],common_fail=sum(r['max']<-80 for p,r in rows))
            records.append(result)
            for p,r in sorted(rows,key=lambda x:x[1]['max']):
                values.append([c,f'f_v[{i}]',p,'SRAM 쓰기' if p.endswith('u_ram/we') else 'FIFO 제어',
                               r['max'],round(r['max']+80,5),r['min'],int(r['max']<-80),int(r['min']<0)])
        measured=json.loads((folder.parent/'timing.json').read_text())
        w=next(r['block']['common_setup_ps'] for r in measured['checks'] if r['corner']==c and r['variant']=='hold')
        worst=min((r for r in records if r['corner']==c),key=lambda r:r['common_ps'])
        assert abs(worst['common_ps']-w)<.002
        print(c,worst['lane'],worst['common_ps'],worst['worst_setup'],flush=True)
    assert len(values)==205
    f=out/'NPU-edge-A-valid-KO.csv'
    with f.open('w',encoding='utf-8-sig',newline='') as stream:csv.writer(stream,lineterminator='\n').writerows(values)
    export(f,folder/f.name)
    (folder/'summary.json').write_text(json.dumps(dict(tree=tree,checks=records),indent=2)+'\n')
if __name__=='__main__':report(*map(Path,sys.argv[1:]))
