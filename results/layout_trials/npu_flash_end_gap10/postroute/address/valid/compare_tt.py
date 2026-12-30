"""Check the write-valid extension against the address-only lane in the same parent at TT."""
import re,gzip,shutil,sys,json
from pathlib import Path
here=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(here))
import measure,compare
from parasitics import read_spef

def compare_views(case,out):
    q=case/'spaced'
    v=case/'valid'
    dest=here/'measured'
    evidence=dest/'valid'
    evidence.mkdir(exist_ok=True)
    first=json.loads((dest/'summary.json').read_text())
    for folder in [q,v]:
        for flag in ['route.ok','inputs.sha','rcx.ok','TT.ok','TT.inputs','parent/TT.ok','parent/TT.inputs','merge.ok','check/valid.ok','check/inputs.sha']:
            measure.verify(folder/flag)
    def base(d):return Path((d/'stage').read_text().strip())/'results/asap7/npu_rd_lane/base'
    checks={k:json.loads((v/'check'/(k+'.json')).read_text()) for k in ['connect','sides']}
    assert checks['connect']['clean'] and checks['sides']['wrong']==0
    assert checks['connect']['nets']==36275 and checks['connect']['pins']==385219 and checks['sides']['pins']==1509
    assert checks['connect']['macros']==first['checks']['connect']['macros']
    assert 'Extract 36135 nets' in (v/'rcx.log').read_text()
    for e in ('v','sdc'):assert measure.sha(base(q)/f'6_final.{e}')==measure.sha(base(v)/f'6_final.{e}')
    wanted={'net18656','net21481'}
    views=[compare.load(base(d)/'6_final.def',wanted) for d in (q,v)]
    assert views[0][1]==views[1][1] and views[0][0]!=views[1][0]
    assert views[0][0]==first['digests']['6_final.def']
    rc=[read_spef(base(d)/'6_final.spef',wanted,'npu_rd_lane') for d in (q,v)]
    rows=[]
    for net in sorted(wanted):
        assert rc[0][net]['driver']==rc[1][net]['driver']
        assert rc[0][net]['loads']==rc[1][net]['loads'] and len(rc[0][net]['loads'])==1
        for i,t in enumerate(['주소선만 수정','주소선과 wr_v_o 수정']):
            m=compare.stats(views[i][2][net])
            r=rc[i][net]
            rows.append([net,t,r['driver'],list(r['loads'])[0],m['nm']/1000,m['via'],r['wire_fF'],r['resistors']])
    log=(v/'TT.log').read_text()
    assert 'VALID_MODEL_DONE TT' in log
    stats=measure.slim(measure.stats(log,'npu_rd_lane','TT'))
    parent=measure.parent(v/'parent','TT')
    prev=first['corners']['TT']['parent_trial']
    assert prev==measure.parent(q/'parent','TT')
    dep=lambda folder:(folder/'parent/TT.inputs').read_text().splitlines()
    assert dep(q)[1:]==dep(v)[1:] and dep(q)[0]!=dep(v)[0]
    assert dep(v)[0].split()[0]==measure.sha(v/'views/npu_rd_lane_TT.lib')
    def pin_lines(folder):
        return {(direction,mode,start,end):float(value) for direction,mode,value,start,end in re.findall(
            r'^PAIR (\w+) (\w+) ([-0-9.]+) (\S+) (\S+)$',(folder/'parent/TT.log').read_text(),re.M)}
    before,after=pin_lines(q),pin_lines(v)
    assert len(before)==len(after)==6064 and before.keys()==after.keys()
    entries=[]
    for k in sorted(before):
        if k[0]!='outbound' or k[1]!='max' or k[2].split('/')[-1] not in {'wr_v_o','wr_o[128]'}:continue
        entries.append(dict(start=k[2],end=k[3],old_ps=before[k],new_ps=after[k],change_ps=round(after[k]-before[k],5)))
    assert len(entries)==8
    for e in entries:print(e['start'],e['old_ps'],e['new_ps'],e['change_ps'])
    for name,f in [('lane_TT',v/'TT.log'),('parent_TT',v/'parent/TT.log')]:
        (evidence/(name+'.log.gz')).write_bytes(gzip.compress(f.read_bytes(),mtime=0))
    for f in [v/'paths.tsv',v/'route.log',v/'rcx.log',v/'merge-trial.log',v/'check.json',v/'check/connect.json',v/'check/sides.json']:
        shutil.copyfile(f,evidence/f.name)
    doc=dict(approved=False,corner='TT',scope='Two further nets on the address variant. TT only, unchanged parent clock cells and extracted parent RC. Child physical checks incomplete.',
             checks=checks,child=stats,parent=parent,interface=entries,signals=rows,unrelated_def_sha256=views[0][1],
             digests={p.name:measure.sha(p) for p in [base(v)/f'6_final.{e}' for e in ('v','sdc','odb','def','spef','gds')]+[v/'views/npu_rd_lane_TT.lib']})
    measure.verify(v/'stream.ok')
    doc['digests']['npu_rd_lane-address-valid-trial.gds.gz']=measure.sha(out/'npu_rd_lane-address-valid-trial.gds.gz')
    screen=v/'clock/balanced'
    if (screen/'TT.ok').is_file():
        reference=q/'clock/balanced'
        assert (screen/'plan.txt').read_bytes()==(reference/'plan.txt').read_bytes()
        assert len((screen/'plan.txt').read_text().splitlines())==19
        text=(screen/'TT.log').read_text()
        assert 'CLOCK_EVALUATED' in text and 'SAME_BOUNDING_BOXES 19' in text
        assert re.findall(r'^TRIAL_MASTER (.+)$',text,re.M)==re.findall(r'^TRIAL_MASTER (.+)$',(reference/'TT.log').read_text(),re.M)
        assert (screen/'TT.inputs').read_text().splitlines()[:6]==dep(v)
        info=measure.parent(screen,'TT')
        doc['screen']=info
        (evidence/'screen_TT.log.gz').write_bytes(gzip.compress((screen/'TT.log').read_bytes(),mtime=0))
        print('SCREEN_19',info['setup_ps'],info['hold_ps'],info['max']['all_negative'],info['min']['all_negative'])
    (dest/'valid.json').write_text(json.dumps(doc,indent=2)+'\n')
    measure.writecsv(out/'NPU-valid-trial-KO.csv',['TT, 기존 상위 클록','송신 단자','수신 단자','주소선 수정 셋업 (ps)','주소선·wr_v_o 수정 셋업 (ps)','변화 (ps)'],[['1 GHz',*e.values()] for e in entries])
    print('LEAF',stats,'PARENT',parent['setup_ps'],parent['hold_ps'],parent['max']['all_negative'],parent['min']['all_negative'])
    print(rows)
if __name__=='__main__':compare_views(*map(Path,sys.argv[1:]))
