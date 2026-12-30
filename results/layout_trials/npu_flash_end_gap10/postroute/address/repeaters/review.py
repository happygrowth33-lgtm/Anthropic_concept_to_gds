"""Verify a data-buffer trial from its DEF, Verilog, SPEF and timed endpoints.

The two local DRC boxes do not replace a full-chip design rule or power check.
"""
import gzip, hashlib, json, re, shutil, sys, zipfile
from pathlib import Path
from collections import Counter
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import measure
from parasitics import read_spef
from trunk.landings import decode
from trunk.pad_review import base

db=root/'measured/west'
parent=root/'measured/trunk'

def layout(path,plan,new,baseline=29227):
    placements={}
    terminals={}
    routes={}
    power={'VDD':set(),'VSS':set()}
    signal=hashlib.sha256()
    other=hashlib.sha256()
    names={r['name' if new else 'old'] for r in plan}
    nets={r['net'] for r in plan}
    if new:nets.update(r['new'] for r in plan)
    with path.open('rb') as f:
        for line in f:
            other.update(line)
            if line.startswith(b'COMPONENTS '):
                assert int(line.split()[1])==358662
                break
        n=0
        for line in f:
            if line.startswith(b'END COMPONENTS'):break
            if line.startswith(b'    - '):
                n+=1
                name=line.split(None,2)[1].decode()
                if name in names:
                    assert name not in placements
                    x,y,ori=line.decode().split(' + PLACED ( ')[1].replace(')','').split()[:3]
                    placements[name]=(line.split()[2].decode(),int(x),int(y),ori)
                    continue
            other.update(line)
        assert placements.keys()==names and n==358662
        for line in f:
            if line.startswith(b'NETS '):
                total=int(line.split()[1])
                break
            other.update(line)
        net=None
        count=0
        for line in f:
            if line.startswith(b'END NETS'):break
            if line.startswith(b'    - '):
                count+=1
                net=line.split(None,2)[1].decode()
                if net in nets:
                    assert net not in routes and b'+ USE SIGNAL' in line
                    terms=re.findall(r'\( (\S+) (\S+) \)',line.decode().replace('\\',''))
                    assert len(terms)==2
                    terminals[net]={a+'/'+b for a,b in terms}
                    routes[net]=[]
                    continue
            if net in power:
                for name in re.findall(r'\( (\S+) '+net+r' \)',line.decode()):
                    assert name not in power[net]
                    power[net].add(name)
            elif net in nets:
                part=decode(line)
                if part:routes[net].append(part)
            else:signal.update(line)
        assert total==count==baseline+2+(len(plan) if new else 0) and set(routes)==nets
        for line in f:other.update(line)
    return placements,terminals,routes,power,signal.hexdigest(),other.hexdigest()

def logic(p):
    cells=re.findall(r'^ (\S+) (\S+) +\((.*?)\);',(p/'6_final.v').read_text(),re.M|re.S)
    groups={n.lstrip('\\'):(kind,pins) for kind,n,pins in cells}
    assert len(groups)==len(cells)
    return groups

def m4_wires(w):
    """Rebuild both via stacks independently of the DEF encoder."""
    x=w['x']
    y=str(w['track'])
    h=str(w['m4'])
    cut=w['cut']
    expected=[]
    length=0
    vertical=0
    ends=[]
    assert cut[2]==cut[5]==h and int(h)%48==12 and int(y)-w['y'] in (45,81,117,153,189,225)
    for from_right,pin,stack in [(True,x+1161,w['before']),(False,x+27,w['after'])]:
        tip=int(stack[0][1 if from_right else 4])
        assert tip%36==9 and 18<=abs(tip-pin)<=144
        ends.append(tip)
        length+=abs(tip-pin)
        vertical+=abs(int(h)-int(y))
        a,b=(str(tip),cut[4]) if from_right else (cut[1],str(tip))
        assert int(a)<int(b)
        expected.extend([('M1',str(pin),y,'via','VIA12'),
            ('M2',str(min(tip,pin)),y,'wire',str(max(tip,pin)),y,'',''),
            ('M2',str(tip),y,'via','VIA23'),
            ('M3',str(tip),str(min(int(y),int(h))),'wire',str(tip),str(max(int(y),int(h))),'',''),
            ('M3',str(tip),h,'via','VIA34'),('M4',a,h,'wire',b,h,'','')])
    assert ends[0]>ends[1]
    return Counter(expected),length,vertical,ends[0]-ends[1]

def physical(old,new,plan,layer='M2'):
    assert layer in {'M2','M4'}
    baseline=29227 if layer=='M2' else 29300
    added2=added3=removed4=0
    a,l,b,r,sig,same=layout(old/'6_final.def',plan,False,baseline)
    c,m,d,t,sig1,same1=layout(new/'6_final.def',plan,True,baseline)
    assert (sig,same)==(sig1,same1),(sig,sig1,same,same1)
    for rail in r:
        assert 'PIN' in r[rail] and t[rail]-r[rail]==c.keys() and not r[rail]-t[rail]
    prev=logic(old)
    now=logic(new)
    assert len(prev)==15070+baseline-29227 and now.keys()==prev.keys()|c.keys()
    for w in plan:
        x,y,ori=w['x'],w['y'],w['orient']
        buf,net,out=w['name'],w['net'],w['new']
        assert a[w['old']]==('DECAPx10_ASAP7_75t_R',x,y,ori)
        assert c[buf]==('BUFx16f_ASAP7_75t_R',x,y,{'FS':'S','N':'FN'}[ori])
        assert l[net]=={w['start'],w['end']}
        assert m[net]=={w['start'],buf+'/A'} and m[out]=={buf+'/Y',w['end']}
        assert Counter(d[net])==Counter(map(tuple,w['before']))
        assert Counter(d[out])==Counter(map(tuple,w['after']))
        cut=tuple(w['cut'])
        assert b[net].count(cut)==1 and cut[0]==layer
        keep=Counter(b[net])-Counter([cut])
        after=Counter(d[net]+d[out])
        extra=after-keep
        assert keep<=after
        if layer=='M4':
            expected,l2,l3,l4=m4_wires(w)
            assert extra==expected and extra.total()==12
            added2+=l2
            added3+=l3
            removed4+=l4
        else:
            assert keep<=after and extra.total()==4
            ytrack=str(w['track'])
            assert extra==Counter([('M1',str(a),ytrack,'via','VIA12') for a in (x+27,x+1161)]+
              [('M2',left,ytrack,'wire',right,ytrack,'','') for left,right in [(cut[1],str(x+27)),(str(x+1161),cut[4])]])
            assert cut[2]==cut[5]==ytrack and int(cut[1])<x+27<x+1161<int(cut[4])
        inst,pin=w['end'].rsplit('/',1)
        kind,body=prev[inst]
        oldpin=f'.{pin}({net})'
        assert body.count(oldpin)==1,(inst,pin)
        prev[inst]=(kind,body.replace(oldpin,f'.{pin}({out})'))
        prev[buf]=('BUFx16f_ASAP7_75t_R',f'.A({net}),\n    .Y({out})')
    assert prev==now,[k for k in now if prev[k]!=now[k]][:4]
    report=dict(unmodified_nets=baseline-len(plan),unchanged_signals_sha256=sig,unchanged_geometry_sha256=same,
                components=358662,logic_instances=len(now),added_vias=len(plan)*2,
                power_connections_verified=2*len(plan))
    if layer=='M2':report['m2_removed_nm']=len(plan)*1134
    else:report.update(m2_added_nm=added2,m3_added_nm=added3,m4_removed_nm=removed4,added_vias=6*len(plan))
    return report

def capacitance(before,after,plan):
    keys={v['net'] for v in plan}
    old=read_spef(before/'6_final.spef',keys,'npu_flash_end')
    new=read_spef(after/'6_final.spef',keys|{v['new'] for v in plan},'npu_flash_end')
    records=[]
    for w in plan:
        a,b,c=old[w['net']],new[w['net']],new[w['new']]
        assert a['driver']==b['driver']==w['start'] and a['loads']==c['loads']=={w['end']}
        assert b['loads']=={w['name']+'/A'} and c['driver']==w['name']+'/Y'
        records.append(dict(net=w['net'],added_net=w['new'],buffer=w['name'],load=w['end'],
                            original_fF=a['wire_fF'],source_fF=b['wire_fF'],new_fF=c['wire_fF']))
    return records

def fails(text):
    return {pin:float(slack) for pin,slack in re.findall(r'^OVER slew (\S+)\s+[\d.]+\s+[\d.]+\s+([-\d.]+)',text,re.M)}

def review(t,prior,folder,out):
    for item in ('inputs','route.ok'):measure.verify(t/item)
    old,new=base(prior),base(t)
    if not (old/'6_final.def').exists():
        # The delivery archive doubles as an independently verified baseline.
        measure.verify(prior/'archive.ok')
        old=zipfile.Path(out/'NPU-flash-M1-layout-trial.zip',at='layout/')
    doc=json.loads((folder/'plan.json').read_text())
    plan=doc['plan']
    n=len(plan)
    pre=json.loads((parent/'m1_summary.json').read_text())
    for kind in ['net','name','new','old','end']:assert len({row[kind] for row in plan})==n
    assert measure.sha(old/'6_final.def')==pre['digests']['6_final.def']==doc['parent_def_sha256']
    source=gzip.decompress((parent/'drive_TT.log.gz').read_bytes())
    assert hashlib.sha256(source).hexdigest()==doc['log_sha256']
    assert measure.sha(prior/'sta/TT.log')==pre['corners']['TT']['log_sha256']
    assert pre['corners']['TT']['all_prior_endpoint_slacks_equal']
    assert fails(source.decode())==fails((prior/'sta/TT.log').read_text())
    assert measure.sha(new/'6_final.sdc')==pre['digests']['6_final.sdc']
    report=physical(old,new,plan)
    report.update(approved=False,exported_gds=False,extracted_nets=None,swaps=n,targets=doc['counts'],
                  parent_def_sha256=doc['parent_def_sha256'],digests={},corners={},regions={},
                  scope='Trial only. Data buffers replace equal-sized decaps. Full DRC, power integrity, timing and formal approval remain open.')
    print('WEST_GEOMETRY',n,report['unmodified_nets'],report['m2_removed_nm'],flush=True)
    log=(t/'insert.log').read_text()
    assert f'WEST_ROUTED {n}\n' in log and f'WEST_PLACED 358662 {n}\n' in log
    assert 'finished 0 peak' in log and '[ERROR' not in log
    db.mkdir(exist_ok=True,parents=True)
    for f in ['plan.json','wires.tsv','sites.txt']:shutil.copyfile(folder/f,db/f)
    for ext in ('def','odb','sdc','v'):
        name='6_final.'+ext
        report['digests'][name]=measure.sha(new/name)
    def save(src,label):
        b=src.read_bytes()
        assert b'finished 0 peak' in b and b'[ERROR' not in b
        (db/(label+'.log.gz')).write_bytes(gzip.compress(b,mtime=0))
    save(t/'insert.log','insert')
    if (t/'check.ok').is_file():
        measure.verify(t/'check.ok')
        log=(t/'check.log').read_text()
        if (t/'window.inputs').exists():
            measure.verify(t/'window.inputs')
            if (t/'tight.inputs').is_file():
                measure.verify(t/'tight.inputs')
                assert (t/'tight.tcl').read_text()==(root/'repeaters/window.tcl').read_text().replace(
                    '430000 52000 503000 74000','442000 54800 483000 72200')
                shutil.copyfile(t/'tight.tcl',db/'register_window.tcl')
            record=re.findall(r'^WINDOW_PHYSICAL (\w+) (\d+) (\d+) (\d+) (\d+) (\d+)$',log,re.M)
            assert len(record)==2 and {v[0] for v in record}=={'register','inverter'}
            report['local_view']={}
            for title,halo,drop,keep,hits,nnet in record:
                assert int(halo)==10000 and int(drop)>0 and int(keep)>0 and int(nnet)==29302
                assert int(hits)=={'register':49,'inverter':24}[title]
                report['local_view'][title]=dict(halo_nm=int(halo),removed_passive=int(drop),
                    retained_passive=int(keep),targets=int(hits),nets=int(nnet))
        if (t/'split.inputs').exists():
            measure.verify(t/'split.inputs')
            assert log==''.join((t/(box+'.log')).read_text() for box in ('register','inverter'))
            for box in ('register','inverter'):
                measure.verify(t/(box+'.ok'))
                assert f'WEST_BOX_DONE {box} {n}\n' in log
            assert log.count('finished 0 peak')==2
        else:assert f'WEST_CHECK_DONE {n}\n' in log
        save(t/'check.log','check')
        for name,area,size in re.findall(r'^WEST_DRC (\w+) ([\d ]+) (\d+)$',log,re.M):
            f=new/(name+'.drc')
            assert f.stat().st_size==int(size)
            raw=f.read_bytes()
            assert not raw or b'violation type:' in raw
            report['regions'][name]=dict(box_nm=list(map(int,area.split())),bytes=len(raw),markers=raw.count(b'violation type:'))
            if raw:shutil.copyfile(f,db/f.name)
        assert set(report['regions'])=={'register','inverter'}
        print('WEST_LOCAL',report['regions'],flush=True)
    if (t/'extract.ok').is_file():
        measure.verify(t/'extract.ok')
        assert measure.sha(old/'6_final.spef')==pre['digests']['6_final.spef']
        save(t/'extract.log','extract')
        assert f'Extract {29227+n} nets' in (t/'extract.log').read_text()
        report['digests']['6_final.spef']=measure.sha(new/'6_final.spef')
        report['extracted_nets']=29227+n
        rc=capacitance(old,new,plan)
        report['parasitics']=rc
        print('WEST_CONNECTED',len(rc),report['extracted_nets'],flush=True)
    rows=[]
    for c in ['TT','FF','SS']:
        if not (t/f'sta/{c}.ok').exists():continue
        assert report['extracted_nets'] and c in pre['corners']
        data=measure.parent(t/'sta',c)
        assert (t/f'sta/{c}.inputs').read_text().splitlines()[:5]==(prior/f'sta/{c}.inputs').read_text().splitlines()[:5]
        log=(t/f'sta/{c}.log').read_text()
        assert f'TRUNK_TIMING {c}' in log
        save(t/f'sta/{c}.log',c)
        s=measure.stats(log,'npu_flash_end',c)
        data['metrics']=s
        before=fails((prior/f'sta/{c}.log').read_text())
        after=fails(log)
        assert len(before)==pre['corners'][c]['metrics']['slew_violations'] and len(after)==s['slew_violations']
        removed=before.keys()-after.keys()
        fresh=after.keys()-before.keys()
        focus={w['end'] for w in plan}
        data['slew_change']=dict(previous=len(before),current=len(after),cleared=len(removed),new=len(fresh),
                                 targeted_before=len(focus&before.keys()),targeted_cleared=len(focus&removed),
                                 fresh_buffers=len({w['name']+'/A' for w in plan}&fresh))
        data['worst_slew_slack_ps']=min(after.values(),default=0)
        report['corners'][c]=data
        if c=='TT':
            assert focus<=before.keys()
            sites=[]
            for w,r in zip(plan,rc):
                assert before[w['end']]==w['slack']
                sites.append([w['name'],w['net'],w['start'],w['end'],w['x']/1000,w['y']/1000,
                              r['original_fF'],r['source_fF'],r['new_fF'],before[w['end']],after.get(w['end'],'충족'),after.get(w['name']+'/A','충족')])
            measure.writecsv(out/'NPU-valid-west-sites-KO.csv',['버퍼','원래 신호','출발 핀','도착 핀','버퍼 X (µm)','버퍼 Y (µm)','이전 배선 (fF)','분할 후 입력 배선 (fF)','분할 후 출력 배선 (fF)','기존 도착 전이 여유 (ps)','변경 도착 전이 여유 (ps)','새 버퍼 입력 전이 여유 (ps)'],sites)
        rows.append([c,data['setup_ps'],data['hold_ps'],data['max']['all_negative'],data['min']['all_negative'],
                     len(before),len(removed),len(fresh),len(after),s['cap_violations'],s['setup_in_ps'],s['setup_out_ps']])
        print('WEST_STA',*rows[-1],data['slew_change'],flush=True)
    if rows:measure.writecsv(out/'NPU-valid-west-KO.csv',['코너','내부 셋업 (ps)','내부 홀드 (ps)','셋업 미달','홀드 미달','기존 전이 위반','해소','신규','남은 전이 위반','부하 위반','입력 셋업 (ps)','출력 셋업 (ps)'],rows)
    if (t/'rules/TT.ok').exists():
        for f in ['inputs','ok']:measure.verify(t/f'rules/TT.{f}')
        save(t/'rules/TT.log','rules')
        raw=(t/'rules/TT.log').read_text()
        assert 'COMMON_TT_DONE TT' in raw
        s=measure.stats(raw,'npu_flash_end','TT')
        for k in ['setup_reg_ps','hold_reg_wns_ps','slew_violations','cap_violations']:assert s[k]==report['corners']['TT']['metrics'][k]
        report['common_tt_pin_setup_ps']=s['setup_pins_rule_ps']
    (db/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
if __name__=='__main__':review(*map(Path,sys.argv[1:]))
