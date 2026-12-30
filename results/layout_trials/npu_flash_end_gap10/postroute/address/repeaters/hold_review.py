"""Measure a non-exported delay substitution on the same 3,032 endpoints per corner."""
from pathlib import Path
import sys,re,json,gzip
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import measure
dest=root/'measured/hold_taps'

def review(t,out):
    work=t/'hold'
    notes=json.loads((dest/'plan.json').read_text())
    routed=json.loads((root/'measured/ports/summary.json').read_text())
    assert notes['def_sha256']==routed['digests']['6_final.def']
    paths={(d['start'],d['end']):d for d in notes['plan']}
    chosen={l.split()[0] for l in (dest/'sites.txt').read_text().splitlines()}
    assert len(paths)==len(chosen)==25 and chosen=={r['cell'] for r in paths.values()}
    doc=dict(approved=False,physical=False,extracted_after_change=False,scope='Timing-only substitutions on the 112-buffer trial SPEF',original_def=notes['def_sha256'],corners={},points=[])
    updates={}
    for c in ('FF','TT','SS'):
        if not (work/(c+'.ok')).exists():continue
        data=measure.parent(work,c)
        measure.verify(t/f'sta/{c}.ok')
        new=(work/(c+'.log')).read_text()
        old=(t/f'sta/{c}.log').read_text()
        assert measure.sha(t/f'sta/{c}.log')==routed['corners'][c]['log_sha256']
        assert 'HOLD_SCREEN '+c in new and 'finished 0 peak' in new
        assert chosen==set(re.findall(r'^RETURN_DELAY (\S+)',new,re.M))
        assert (work/(c+'.inputs')).read_text().splitlines()[:5]==(t/f'sta/{c}.inputs').read_text().splitlines()[:5]
        def negatives(log):
            return {(a,b):float(z) for z,a,b in re.findall(r'^NEG min ([-0-9.]+) (\S+) (\S+)$',log,re.M)}
        before=negatives(old)
        after=negatives(new)
        for mode in ('max','min'):
            def pairs(log):
                return {(a,b):float(z) for z,a,b in re.findall(rf'^PAIR (?:inbound|outbound) {mode} ([-0-9.]+) (\S+) (\S+)$',log,re.M)}
            oldp=pairs(old)
            newp=pairs(new)
            assert oldp.keys()==newp.keys() and len(newp)==3032
            moved={k for k in oldp if abs(oldp[k]-newp[k])>0.001}
            assert moved==paths.keys(),(len(moved),c,mode)
            updates[c,mode]=oldp,newp
        s=measure.stats(new,'npu_flash_end',c)
        assert len(after)==data['min']['all_negative']
        doc['corners'][c]=dict(before=len(before),after=len(after),repaired=len(before.keys()-after.keys()),new=len(after.keys()-before.keys()),
                setup_ps=data['setup_ps'],hold_ps=data['hold_ps'],setup_failures=data['max']['all_negative'],slew=s['slew_violations'],log_sha256=measure.sha(work/(c+'.log')))
        assert not after.keys()-before.keys()
        (dest/f'hold_{c}.log.gz').write_bytes(gzip.compress(new.encode(),mtime=0))
        print('RETURN',c,len(before),len(after),data['setup_ps'],data['hold_ps'])
    assert doc['corners']['FF']['repaired']==23
    rows=[]
    for k,v in paths.items():
        inst=v['cell']
        values={}
        for c in doc['corners']:
            values[c]={}
            for mode in ('min','max'):
                a,b=updates[c,mode]
                values[c][mode]=[a[k],b[k]]
            rows.append([inst,*k,c,*values[c]['min'],*values[c]['max']])
        doc['points'].append(dict(inst=inst,start=k[0],end=k[1],values=values))
    (dest/'hold_trial.json').write_text(json.dumps(doc,indent=2)+'\n')
    measure.writecsv(out/'NPU-flash-hold25-KO.csv',['지연 셀 후보','송신','수신','코너','기존 홀드 (ps)','시험 홀드 (ps)','기존 셋업 (ps)','시험 셋업 (ps)'],rows)
if __name__=='__main__':review(*map(Path,sys.argv[1:]))
