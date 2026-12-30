"""Compare routed signal nets, logical instances, output pins and local checks on the data-path trial."""
from pathlib import Path
import sys,hashlib,gzip,re,json,shutil
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import measure
dest=root/'measured/trunk'
def audit(old,new,out):
    for t in [old,new]:measure.verify(t/'route.ok')
    for t in [old,new]:measure.verify(t/'inputs')
    def getbase(t):
        return Path((t/'stage').read_text().strip())/'results/asap7/npu_flash_end/base'
    base=getbase(new)
    ref=getbase(old)
    def logic(p):
        cells=re.findall(r'^ (\S+) (\S+) +\((.*?)\);',(p/'6_final.v').read_text(),re.M|re.S)
        groups={name:(kind,pins) for kind,name,pins in cells}
        assert len(groups)==len(cells)==15070
        return groups
    a,b=logic(ref),logic(base)
    inv={l.split()[0] for l in (dest/'drive_plan.txt').read_text().splitlines()}
    hold={l.split()[0] for l in (dest/'hold_screen.txt').read_text().splitlines()}
    assert len(inv)==66 and len(hold)==9 and len(inv|hold)==75
    assert a.keys()==b.keys() and all(a[k][1]==b[k][1] for k in b)
    assert {k for k in a if a[k][0]!=b[k][0]}==inv|hold
    for group,prior,tried in [(inv,'INVx1','INVx2'),(hold,'BUFx2','HB2xp67')]:
        assert all(a[k][0]==prior+'_ASAP7_75t_R' and b[k][0]==tried+'_ASAP7_75t_R' for k in group)
    def routes(p):
        h=hashlib.sha256()
        count=0
        rails={"VDD":[],"VSS":[]}
        net=None
        total=0
        with (p/'6_final.def').open('rb') as f:
            for line in f:
                if line.startswith(b'NETS '):
                    total=int(line.split()[1])
                    break
            for line in f:
                if line.startswith(b'END NETS'):break
                if line.startswith(b'    - '):
                    net=line.split()[1].decode()
                    count+=1
                if net in rails:rails[net].append(line)
                else:h.update(line)
        assert count==total and count>29000
        pairs={}
        for k,v in rails.items():
            text=b''.join(v).decode()
            assert ('+ USE POWER' if k=='VDD' else '+ USE GROUND') in text
            items=re.findall(r'\( (\S+) '+k+r' \)',text)
            assert len(set(items))==len(items) and 'PIN' in items
            pairs[k]=set(items)
        return (count-2,h.hexdigest()),pairs
    r,prior=routes(ref)
    v,after=routes(base)
    for tag in prior:
        assert prior[tag]<after[tag] and after[tag]-prior[tag]=={'drive_fill_'+str(i) for i in range(1,132)}
    assert r[0]==29227
    print('PARENT_DEF',r,v)
    assert r==v
    log=(new/'drive.log').read_bytes()
    assert b'DRIVE_PLACED 358662' in log and b'DRIVE_ROUTED' in log and b'finished 0 peak' in log and b'[ERROR' not in log
    assert log.count(b'RESIZED ')==66 and log.count(b'RETURN_DELAY ')==9
    (dest/'drive.log.gz').write_bytes(gzip.compress(log,mtime=0))
    doc=dict(approved=False,exported_gds=False,physical=True,components=358662,logic_instances=len(b),signal_pin_changes=0,driver_changes=len(inv),hold_changes=len(hold),supply_connections_added_per_rail=131,def_signal_nets=r[0],signal_net_section_sha256=r[1],
             scope='Local sizing and delay trial. Power and decoupling must be rechecked. Separate from the exported GDS.',corners={},digests={f.name:measure.sha(f) for f in base.glob('6_final.*') if f.suffix in ('.def','.odb','.sdc','.v')})
    if (new/'check.ok').is_file():
        measure.verify(new/'check.ok')
        l=(new/'drive_check.log').read_text()
        checks={}
        for tag,x0,y0,x1,y1,n in re.findall(r'^LOCAL_CHECK (\w+) (\d+) (\d+) (\d+) (\d+) bytes=(\d+)$',l,re.M):
            p=base/(tag+'.drc')
            assert p.stat().st_size==int(n)
            checks[tag]=dict(box=list(map(int,[x0,y0,x1,y1])),bytes=int(n))
            if int(n):shutil.copyfile(p,dest/('drive_'+p.name))
        assert len(checks)==4 and 'DRIVE_CHECKED' in l and 'finished 0 peak' in l
        doc['regions']=checks
        (dest/'drive_check.log.gz').write_bytes(gzip.compress(l.encode(),mtime=0))
        print('CHECK',len(checks),sum(c['bytes'] for c in checks.values()))
    if (new/'extract.ok').is_file():
        measure.verify(new/'extract.ok')
        log=(new/'drive_extract.log').read_bytes()
        assert b'Extract 29227 nets' in log and b'DRIVE_EXTRACTED' in log and b'finished 0 peak' in log
        (dest/'drive_extract.log.gz').write_bytes(gzip.compress(log,mtime=0))
        doc['digests']['6_final.spef']=measure.sha(base/'6_final.spef')
        doc['extracted_nets']=29227
        lines=[]
        for c in ('TT','FF','SS'):
            if not (new/f'sta/{c}.ok').is_file():continue
            report=measure.parent(new/'sta',c)
            l=(new/f'sta/{c}.log').read_text()
            assert 'TRUNK_TIMING '+c in l
            assert (new/f'sta/{c}.inputs').read_text().splitlines()[:5]==(old/f'sta/{c}.inputs').read_text().splitlines()[:5]
            report['metrics']=measure.stats(l,'npu_flash_end',c)
            s=report['metrics']
            if c=='FF':
                hold=json.loads((dest/'hold_trial.json').read_text())
                candidates=hold['corners'][c]
                assert report['min']['all_negative']==candidates['after']==78
                assert report['hold_ps']==candidates['hold_ps']==-23.2
                trial=gzip.decompress((dest/'hold_FF.log.gz').read_bytes()).decode()
                def hold_points(log):
                    return {(a,b):float(v) for v,a,b in re.findall(r'^NEG min ([-0-9.]+) (\S+) (\S+)$',log,re.M)}
                r1,r2=hold_points(trial),hold_points(l)
                assert len(r1)==len(r2)==78 and r1.keys()==r2.keys()
                report['max_abs_diff_vs_screen_ps']=max(abs(r1[p]-r2[p]) for p in r1)
            if c=='TT':
                def slew(text):
                    return {p:float(v) for p,v in re.findall(r'^OVER slew (\S+)\s+[\d.]+\s+([\d.]+)',text,re.M)}
                measure.verify(old/'sta/TT.ok')
                original=slew((old/'sta/TT.log').read_text())
                updated=slew(l)
                assert len(original)==171 and len(updated)==s['slew_violations']==112
                removed=set(original)-set(updated)
                added=set(updated)-set(original)
                assert removed=={i+'/Y' for i in inv}
                assert len(added)==7 and added<={i+'/A' for i in inv}
                report['slew_delta']={'original':len(original),'current':len(updated),'removed_y':len(removed),'new_inputs':sorted(added)}
                rows=[]
                for p in sorted(set(original)|set(updated)):
                    status='해소' if p in removed else '신규' if p in added else '계속 위반'
                    rows.append([p,320,status,original.get(p,''),updated.get(p,'')])
                measure.writecsv(out/'NPU-valid-slew-comparison-KO.csv',['핀','기준 (ps)','변경 후 상태','이전 위반 전이 시간 (ps)','인버터 교체 후 위반 전이 시간 (ps)'],rows)
            doc['corners'][c]=report
            (dest/f'drive_{c}.log.gz').write_bytes(gzip.compress(l.encode(),mtime=0))
            lines.append([c,report['setup_ps'],report['hold_ps'],report['max']['all_negative'],report['min']['all_negative'],int(s['slew_violations']),int(s['cap_violations']),s['setup_in_ps'],s['setup_out_ps']])
            print('DRIVE_TIMING',lines[-1])
        if lines:measure.writecsv(out/'NPU-valid-drive-KO.csv',['코너','내부 셋업 (ps)','내부 홀드 (ps)','내부 셋업 위반 단자','내부 홀드 위반 단자','전이 위반','부하 위반','입력 셋업 (ps)','출력 셋업 (ps)'],lines)
    if (new/'rules/TT.ok').is_file():
        for ext in ['inputs','ok']:measure.verify(new/('rules/TT.'+ext))
        rule=(new/'rules/TT.log').read_text()
        assert 'COMMON_TT_DONE TT' in rule
        s=measure.stats(rule,'npu_flash_end','TT')
        assert s['slew_violations']==doc['corners']['TT']['metrics']['slew_violations']
        doc['common_tt_pin_setup_ps']=s['setup_pins_rule_ps']
        (dest/'drive_rules.log.gz').write_bytes(gzip.compress(rule.encode(),mtime=0))
    (dest/'drive_summary.json').write_text(json.dumps(doc,indent=2)+'\n')
if __name__=='__main__':audit(*map(Path,sys.argv[1:]))
