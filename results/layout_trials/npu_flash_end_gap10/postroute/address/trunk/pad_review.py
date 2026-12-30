"""Audit the delivered M1 DEF against its replayed layout, SPEF and actual STA."""
import gzip,hashlib,json,re,sys,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import measure
from parasitics import read_spef
db=root/'measured/trunk'
def compressed_hash(p):
    with subprocess.Popen(['zstd','-qdc',str(p)],stdout=subprocess.PIPE) as proc:
        result=hashlib.file_digest(proc.stdout,'sha256').hexdigest()
        assert proc.wait()==0
        return result
def base(t):return Path((t/'stage').read_text().strip())/'results/asap7/npu_flash_end/base'
def body_hash(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        hdr=[f.readline() for _ in range(3)]
        assert hdr[1]==b'*DESIGN "npu_flash_end"\n' and hdr[2].startswith(b'*DATE ')
        h.update(b''.join(hdr[:2]))
        while buf:=f.read(1<<20):h.update(buf)
    return h.hexdigest()
def review(t,prior,out):
    for f in ['inputs','route.ok','check.ok','extract.ok']:measure.verify(t/f)
    prev=json.loads((db/'drive_summary.json').read_text())
    pads=json.loads((db/'landings.json').read_text())
    loc=base(t)
    old=base(prior)
    digest={n:measure.sha(loc/n) for n in ('6_final.spef','6_final.sdc','6_final.def','6_final.v')}
    digest['6_final.odb']=compressed_hash(t/'6_final.odb.zst')
    assert digest['6_final.odb']==(t/'restored.ok').read_text().split()[0]
    for n in ['6_final.sdc','6_final.v']:assert digest[n]==prev['digests'][n]
    deliver='npu_flash_end-drive-M1-trial.def.gz'
    manifest=(db/'drive_def.sha256').read_text().splitlines()
    assert manifest[0].split()==[measure.sha(out/deliver),deliver]
    with gzip.open(out/deliver,'rb') as g:assert hashlib.file_digest(g,'sha256').hexdigest()==digest['6_final.def']==manifest[1].split()[0]
    assert pads['local_drc_bytes']==0 and set(pads['centres_nm'])=={'net3976','net3232'}
    assert measure.sha(old/'6_final.spef')==prev['digests']['6_final.spef']
    rc_digest=body_hash(loc/'6_final.spef')
    assert body_hash(old/'6_final.spef')==rc_digest
    rc=read_spef(loc/'6_final.spef',set(pads['centres_nm']),'npu_flash_end')
    for name,r in rc.items():
        assert r['driver']=='hold'+str(int(name[3:])+1)+'/Y' and len(r['loads'])==1
        r['loads']=sorted(r['loads'])
    log=(t/'extract.log').read_bytes()
    assert b'M1_EXTRACTION_COMPLETE' in log and b'Extract 29227 nets' in log and b'finished 0 peak' in log
    (db/'m1_extract.log.gz').write_bytes(gzip.compress(log,mtime=0))
    res=dict(approved=False,exported_gds=False,components=358662,extracted_nets=29227,digests=digest,
             scope='Post-M1 DEF. Local lane 2 check only. The clock-trial GDS predates the two data-path trials.',
             spef_excluding_date_sha256=rc_digest,identical_spef_except_date=True,patched_nets=rc,corners={})
    print('VERIFIED_M1',digest['6_final.def'][:12],rc_digest[:12],rc)
    rows=[]
    for c in ('TT','FF','SS'):
        if not (t/f'sta/{c}.ok').exists():continue
        report=measure.parent(t/'sta',c)
        raw=(t/f'sta/{c}.log').read_bytes()
        assert ('TRUNK_TIMING '+c).encode() in raw and b'finished 0 peak' in raw
        assert (t/f'sta/{c}.inputs').read_text().splitlines()[:5]==(prior/f'sta/{c}.inputs').read_text().splitlines()[:5]
        oldlog=gzip.decompress((db/f'drive_{c}.log.gz').read_bytes())
        assert hashlib.sha256(oldlog).hexdigest()==prev['corners'][c]['log_sha256']
        def allpairs(text):
            return sorted(l for l in text.splitlines() if l.startswith((b'PAIR ',b'NEG ',b'OVER slew ',b'OVER cap ')))
        assert allpairs(raw)==allpairs(oldlog)
        s=measure.stats(raw.decode(),'npu_flash_end',c)
        assert prev['corners'][c]['metrics']==s
        report['metrics']=s
        report['all_prior_endpoint_slacks_equal']=True
        res['corners'][c]=report
        (db/f'm1_{c}.log.gz').write_bytes(gzip.compress(raw,mtime=0))
        row=[c,report['setup_ps'],report['hold_ps'],report['max']['all_negative'],report['min']['all_negative'],int(s['slew_violations']),int(s['cap_violations']),s['setup_in_ps'],s['setup_out_ps'],s['clock_slew_at_macros_ps']]
        rows.append(row)
        print('POST_M1',*row)
    if (t/'rules/TT.ok').is_file():
        for suffix in ['inputs','ok']:measure.verify(t/f'rules/TT.{suffix}')
        r=(t/'rules/TT.log').read_bytes()
        assert b'COMMON_TT_DONE TT' in r
        s=measure.stats(r.decode(),'npu_flash_end','TT')
        for k in ['setup_reg_ps','hold_reg_wns_ps','slew_violations','cap_violations']:assert s[k]==res['corners']['TT']['metrics'][k]
        res['common_tt_pin_setup_ps']=s['setup_pins_rule_ps']
        assert res['common_tt_pin_setup_ps']==prev['common_tt_pin_setup_ps']
        (db/'m1_rules.log.gz').write_bytes(gzip.compress(r,mtime=0))
        print('M1_PINS',s['setup_pins_rule_ps'])
    (db/'m1_summary.json').write_text(json.dumps(res,indent=2)+'\n')
    if rows:measure.writecsv(out/'NPU-valid-M1-KO.csv',['코너','내부 셋업 (ps)','내부 홀드 (ps)','내부 셋업 미달','내부 홀드 미달','전이 위반','부하 위반','입력 셋업 (ps)','출력 셋업 (ps)','매크로 클록 최대 전이 (ps)'],rows)
if __name__=='__main__':review(*map(Path,sys.argv[1:]))
