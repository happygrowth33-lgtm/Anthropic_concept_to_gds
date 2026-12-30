"""Check fixed-parasitic clock screens and separate these from re-extracted lane measurements."""
import gzip,json,re,sys,shutil
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent))
import measure

def analyze(case,out):
    q=case/'spaced'
    evidence=here.parent/'measured'
    saved=evidence/'clock'
    saved.mkdir(exist_ok=True)
    measure.verify(case/'tree/plans.ok')
    shutil.copyfile(case/'tree/sites.json',saved/'sites.json')
    sites={s['name']:s for s in json.loads((saved/'sites.json').read_text())}
    original=json.loads((evidence/'summary.json').read_text())['corners']
    plans={}
    allrows=[]
    def append(title,n,c,s):
        allrows.append([c,title,n,s['setup_ps'],s['hold_ps'],s['max']['all_negative'],s['min']['all_negative'],
                        *[s['min']['by_interface'].get(k,0) for k in ('inbound','outbound','other')]])
    for c,r in original.items():
        append('기존 R2',0,c,r['parent_original'])
        append('주소 배선 수정',0,c,r['parent_trial'])
    for tag,n,corners in [('lanes',8,['TT']),('balanced',19,['TT','FF','SS'])]:
        src=q/'clock'/tag
        plan=(src/'plan.txt').read_text().splitlines()
        assert len(plan)==len({p.split()[0] for p in plan})==n
        expected=[]
        for row in plan:
            name,old,new,x,y=row.split()
            r=sites[name]
            assert r['screenable'] and [r['cell'],r['replacement'],r['x'],r['y']]==[old,new,int(x),int(y)]
            expected.append(' '.join([name,old,new,r['pins']['A']['net'],r['pins']['Y']['net']]))
        shutil.copyfile(src/'plan.txt',saved/(tag+'.txt'))
        plans[tag]=dict(count=n,corners={})
        for c in corners:
            s=measure.parent(src,c)
            assert s['return_data_bits']==2048
            log=(src/(c+'.log')).read_text()
            assert f'SAME_BOUNDING_BOXES {n}\n' in log and 'CLOCK_EVALUATED' in log
            assert re.findall('^TRIAL_MASTER (.+)$',log,re.M)==expected
            for i,line in enumerate((src/(c+'.inputs')).read_text().splitlines()[:3]):
                assert line==(q/'parent'/(c+'.inputs')).read_text().splitlines()[i]
            s['log_sha256']=measure.sha(src/(c+'.log'))
            (saved/f'{tag}_{c}.log.gz').write_bytes(gzip.compress(log.encode(),mtime=0))
            s['worst_negative']={}
            for mode in ['max','min']:
                pts=[(float(v),a,b) for v,a,b in re.findall(rf'^NEG {mode} ([-0-9.]+) (\S+) (\S+)$',log,re.M)]
                s['worst_negative'][mode]=min(pts,default=None)
            plans[tag]['corners'][c]=s
            append('주소 수정 + 레인 클록 가정' if tag=='lanes' else '주소 수정 + 레인·수신부 클록 가정',n,c,s)
            print(tag,c,s['setup_ps'],s['hold_ps'],s['max']['all_negative'],s['min']['all_negative'],s['min']['by_interface'])
    result=dict(approved=False,parent_route_changed=False,
                method='STA screening only. Reused parent SPEF. Equal cell bounds and unchanged logical nets. No new physical pin or layout checks for clock changes.',
                candidates=plans)
    (saved/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    if (evidence/'valid.json').is_file():
        v=json.loads((evidence/'valid.json').read_text())
        assert v['corner']=='TT' and not v['approved']
        append('주소선·wr_v_o 수정',0,'TT',v['parent'])
        if 'screen' in v:
            assert gzip.decompress((evidence/'valid/screen_TT.log.gz').read_bytes())==(case/'valid/clock/balanced/TT.log').read_bytes()
            append('주소선·wr_v_o 수정 + 레인·수신부 클록 가정',19,'TT',v['screen'])
    allrows.sort(key=lambda row:['TT','FF','SS'].index(row[0]))
    measure.writecsv(out/'NPU-address-clocks-KO.csv',['코너','상위 블록 조건 (클록 대체는 기존 배선 기생값을 쓴 가정)','클록 셀 교체 수','내부 셋업 (ps)','내부 홀드 (ps)','셋업 위반 단자 수','홀드 위반 단자 수','홀드 중 링크→레인','홀드 중 레인→링크','홀드 중 그 외'],allrows)
if __name__=='__main__':analyze(*map(Path,sys.argv[1:]))
