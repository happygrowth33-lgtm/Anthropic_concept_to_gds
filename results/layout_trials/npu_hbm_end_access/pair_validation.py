"""Audit the final two-bank trial using the project rules, original tests and measured views.

Run in the repository with the routing run, finishing directory, model directory,
original read-tested run and CSV export directory as arguments. Completed evidence
is retained separately from the original route milestone.
"""
from collections import Counter
from pathlib import Path
from hashlib import file_digest
import csv, gzip, io, json, math, re, sys
from xml.etree import ElementTree as ET

here=Path(__file__).resolve().parent
repo=here.parents[2]
sys.path.insert(0,str(repo/'flow'))
import judge
from drop_rails import combine
from east_detail import atomic
from detail_readback import check,sha

result=here/'measured/pair/validation'
detail=result.parent/'detail'
block='npu_hbm_end'
rel=Path('results/asap7')/block/'base'
corners=['TT','FF','SS']

def get(f):
    return json.loads(f.read_text())

def keep(name,data):
    atomic(result/name,(json.dumps(data,indent=2,ensure_ascii=False)+'\n').encode())

def preserve(p,as_name=None):
    atomic(result/(as_name or p.name),p.read_bytes())

def compressed(p,name):
    atomic(result/name,gzip.compress(p.read_bytes(),mtime=0))

def table(path,labels,rows):
    stream=io.StringIO()
    w=csv.writer(stream,lineterminator='\n')
    w.writerow(labels)
    w.writerows(rows)
    atomic(path,stream.getvalue().encode('utf-8-sig'))

def check_design(pair,parent):
    sources=get(pair/'sources.json')
    assert len(sources)==5
    for key,h in sources.items():
        assert h==sha(repo/key)==sha(pair/'src'/key)
    hashes={}
    for name in ['1_1_yosys_canonicalize.rtlil','1_2_yosys.v','1_2_yosys.sdc','1_synth.odb','1_synth.sdc']:
        h=sha(pair/rel/name)
        assert h==get(pair/'shared.json')[str(rel/name)]==sha(parent/rel/name)
        hashes[name]=h
    read_file=parent.with_name(parent.name+'.read')/'read.json'
    original=get(read_file)
    assert original['read'][parent.name]==hashes['1_1_yosys_canonicalize.rtlil'][:12]
    assert original['equal'] is True and original['returncode']==0 and original['passed']==original['tests']==1
    assert not original['failed'] and not original['differences'] and not original['random']['differences']
    count=original['clocks']+original['random']['clocks']
    assert count==2945216 and original['bits_seen_at_0_and_1_with_random']==3630 and original['bits']==3632
    preserve(read_file,'source_read.json')
    return dict(origin=parent.name,rtl_sha256=sources,shared_synthesis=hashes,read_sha256=sha(read_file),
                directed_clocks=original['clocks'],random_clocks=original['random']['clocks'],
                bits_seen=original['bits_seen_at_0_and_1_with_random'],bits=original['bits'],electrical_model='abstract SRAM')

def check_drc(d,out):
    t=d/'verified'
    for p in ['drc.ok','connect.ok','pins.inputs','pins.ok','drawn.ok','geometry.ok','gap.ok']:
        check(t/p)
    rules=get(t/'drc.json')
    assert rules['top']==block and rules['windows']==16 and rules['rules_checked']==266
    assert not any(q['beyond_30_um'] for q in rules['latchup'].values())
    actual=Counter()
    with gzip.open(t/'drc.lyrdb.gz','rb') as f:
        for _,element in ET.iterparse(f,events=('end',)):
            if element.tag!='item':continue
            assert element.findtext('cell')==block
            key=element.findtext('category').strip("'")
            actual[element.findtext('comment'),key]+=1
            element.clear()
    counts={key:sum(v.values()) for key,v in rules['origin'].items()}
    expected={(origin,code):num for origin,m in rules['origin'].items() for code,num in m.items()}
    assert actual==expected
    assert sum(counts.values())==rules['violations']==19210
    assert counts['wires']==rules['wires']==10572 and counts['cells']==8638 and not counts.get('power')
    nonexempt=set(rules['origin']['wires'])-judge.ROUTER
    assert not nonexempt
    assert 'finished 0 peak' in (t/'drc.log').read_text()
    assert get(t/'connect.json')['clean'] and (t/'connect.json').read_bytes()==(detail/'connect.json').read_bytes()
    for name in ['drc.json','drc.lyrdb.gz','drc.log']:preserve(t/name)
    table(out/'NPU-HBM-rules-KO.csv',['구분','규칙','표식 수','프로젝트 처리'],
          [['배선' if kind=='wires' else '표준 셀',rule,value,'기존 간격 예외' if kind=='wires' else '표준 셀 내부']
           for (kind,rule),value in sorted(actual.items())])
    return dict(rules=rules['rules_checked'],windows=rules['windows'],wire_markers=counts['wires'],power_markers=counts.get('power',0),
                library_markers=counts['cells'],outside_existing_wire_exceptions=sum(rules['origin']['wires'][q] for q in nonexempt),
                recorded=rules['violations'],gds_sha256=get(detail/'final_route.json')['digest']['6_final.gds'],
                markers_sha256=sha(t/'drc.lyrdb.gz'))

def check_proof(d,k):
    p=d/'prove'
    for ext in ['ok','inputs']:check(p/(k+'.'+ext))
    q=get(p/(k+'.json'))
    assert q['equal'] is True and not q['difference'] and not q['decided_by'].startswith('alumacc')
    assert len(q['faults'])>=2 and any(f['found'] for f in q['faults'])
    assert all(f['found'] or f['neutral'] for f in q['faults'])
    assert 'finished 0 peak' in (p/(k+'.log')).read_text()
    preserve(p/(k+'.json'))
    compressed(p/(k+'.log'),k+'.log.gz')
    return dict(functions=q['compared_functions'],detected=sum(f['found'] for f in q['faults']),injected=len(q['faults']),
                neutral=sum(f['neutral'] for f in q['faults']),equal=True,method=q['decided_by'])

def check_ir(d,out):
    p=d/'power'
    for file in ['combined.ok','in.sha','VDD.ok','VSS.ok']:check(p/file)
    drop=get(p/'drop.json')
    rails=['VDD','VSS']
    assert drop==combine(*(get(p/('drop_'+r+'.json')) for r in rails))
    assert drop['clock_ps']==1000 and drop['corner']=='TT 0.70 V' and not drop['macros_without_power']
    assert drop['power_mw']>0 and drop['top_metal']=='M7' and drop['straps_above_every_tracks']==54
    devices={r[1]:r[2] for r in (line.split() for line in gzip.open(detail/'final_grid.tsv.gz','rt')) if r[0]=='SRAM'}
    assert len(devices)==24
    rows={}
    points={}
    for r in rails:
        file=p/('drop_'+r+'.csv')
        points[r]={}
        with file.open() as f:
            for name,pin,layer,x,y,voltage in list(csv.reader(f))[1:]:
                assert pin==r
                delta=abs(float(voltage)-(0.7 if pin=='VDD' else 0))*1000
                assert math.isfinite(delta)
                if name in devices:
                    assert name not in points[r]
                    points[r][name]=[layer,float(x),float(y),round(delta,3)]
        assert set(points[r])==devices.keys()
        for master,mv in drop[r]['worst_at_macros_mv'].items():
            assert abs(max(points[r][n][3] for n in devices if devices[n]==master)-mv)<=.006
        assert 'finished 0 peak' in (p/(r+'.log')).read_text()
        compressed(p/(r+'.log'),r+'.log.gz')
        compressed(file,file.name+'.gz')
        preserve(p/('drop_'+r+'.json'))
        rows[r]=drop[r]['worst_mv']
    preserve(p/'drop.json')
    total=round(sum(rows.values()),2)
    table(out/'NPU-HBM-supply-KO.csv',['SRAM 인스턴스','모델','VDD 강하 (mV)','VSS 상승 (mV)','해당 SRAM 합계 (mV)'],
          [[name,devices[name],points['VDD'][name][3],points['VSS'][name][3],round(sum(points[k][name][3] for k in rails),3)] for name in sorted(devices)])
    return dict(corner=drop['corner'],power_mw=drop['power_mw'],worst_mv=rows,combined_mv=total,budget_mv=judge.DROP,
                margin_mv=round(judge.DROP-total,2),macros=len(devices),per_rail=points)

def run(pair,d,release,parent,out):
    result.mkdir(parents=True,exist_ok=True)
    record=dict(design=check_design(pair,parent),drc=check_drc(d,out),formal={})
    for k in ['lec','rtl']:
        if (d/'prove'/(k+'.ok')).is_file():record['formal'][k]=check_proof(d,k)
    if (d/'power/combined.ok').is_file():record['ir']=check_ir(d,out)
    keep('verification.json',record)
    print('DIRECTION_TESTED',record['design']['directed_clocks'],record['design']['random_clocks'])
    print('DRC',record['drc']['recorded'],record['drc']['outside_existing_wire_exceptions'])
    print('PROOFS',[(k,v['functions'],v['detected']) for k,v in record['formal'].items()])
    if 'ir' in record:print('RAIL_DROP',record['ir']['worst_mv'],record['ir']['combined_mv'],record['ir']['margin_mv'])
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
