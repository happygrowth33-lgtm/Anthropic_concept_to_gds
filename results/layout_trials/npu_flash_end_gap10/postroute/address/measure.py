"""Verify a two-net ECO, the recharacterized child and its interfaces in the unchanged routed parent."""
import csv,gzip,sys,re,json,hashlib,shutil,math
from pathlib import Path
here=Path(__file__).resolve().parent
post=here.parent
sys.path[:0]=[str(post),str(here),str(post.parents[1]/'weight_stage_ctl_repair')]
import window,compare
from parasitics import read_spef
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def verify(index):
    for row in index.read_text().splitlines():
        key,name=row.split('  ',1)
        assert sha(Path(name))==key,name
def stats(text,what,corner):
    assert '[ERROR' not in text and 'finished 0 peak' in text
    return {k:float(v) for k,v in re.findall(rf'^SIGNOFF asap7 {what} {corner} (\S+) ([-0-9.]+)$',text,re.M)}
def loaded(text):
    times={}
    for load,mode,pin,fragment in re.findall(r'^TARGET ([\d.]+) (\w+) (\S+)\n(.*?)(?=^TARGET|^LANE_PROBE_DONE)',text,re.M|re.S):
        assert pin=='u_wr.d_o[128]$_DFFE_PP_/QN'
        out=float(re.search(r'([\d.]+) [v^] wr_o\[128\] \(out\)',fragment)[1])
        start=float(re.search(r'([\d.]+) [v^] u_wr.d_o\[128\]\$_DFFE_PP_/QN ',fragment)[1])
        steps={}
        for cell in ['wire18466','pb_253']:
            steps[cell]=float(re.search(rf'([\d.]+) +[\d.]+ [v^] {cell}/Y ',fragment)[1])
        times[load+'_'+mode]=dict(result_ps=out,launch_ps=start,stages=steps)
    assert len(times)==6
    return times
def writecsv(p,header,rows):
    with p.open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)
def slim(record):
    return {k:record[k] for k in ('setup_reg_ps','hold_reg_wns_ps','setup_pins_rule_ps','slew_violations','cap_violations','fanout_violations','clock_slew_at_macros_ps')}
def parent(folder,corner):
    verify(folder/(corner+'.ok'))
    verify(folder/(corner+'.inputs'))
    data=window.analyze(folder,corner,reference=None)
    log=(folder/(corner+'.log')).read_text()
    s=stats(log,'npu_flash_end',corner)
    assert s['check_ps']==1000
    data['setup_ps']=s['setup_reg_ps']
    data['hold_ps']=s['hold_reg_wns_ps']
    for tag,n in (('outbound',808),('inbound',2224)):
        points=[]
        for mode in ('max','min'):
            pts=re.findall(rf'^PAIR {tag} {mode} ([-0-9.]+) (\S+) (\S+)$',log,re.M)
            assert len(pts)==n
            assert min(float(v) for v,a,b in pts)>=s['setup_reg_ps' if mode=='max' else 'hold_reg_wns_ps']-.051
            points.append({(src,dst) for v,src,dst in pts})
        assert points[0]==points[1]
    return data
def capture(case,src,out):
    q=case/'spaced';ck=q/'check'
    base=Path((q/'stage').read_text().strip())/'results/asap7/npu_rd_lane/base'
    before=src/'results/asap7/npu_rd_lane/base'
    for flag in [case/'geometry/original.sha',q/'route.ok',q/'merge.ok',q/'inputs.sha',q/'rcx.ok',q/'stream.ok',ck/'valid.ok',ck/'inputs.sha',case/'control.ok',case/'control.sha']:
        verify(flag)
    assert sha(before/'6_final.v')==sha(base/'6_final.v')
    assert sha(before/'6_final.sdc')==sha(base/'6_final.sdc')
    assert 'EXTRACTED' in (q/'rcx.log').read_text()
    assert re.search(r'Extract 36135 nets\b',(q/'rcx.log').read_text())
    control=json.loads((case/'control.json').read_text())
    assert control['original']==sha(before/'6_final.gds') and control['other_bytes_identical']
    qcheck=json.loads((q/'check.json').read_text())
    assert qcheck['trial_def']==sha(base/'6_final.def') and qcheck['source_def']==sha(before/'6_final.def')
    wanted=set(qcheck['signals'])
    assert wanted=={'net18464','net25178'}
    rc=[read_spef(f/'6_final.spef',wanted,'npu_rd_lane') for f in (before,base)]
    for k in wanted:
        assert rc[0][k]['driver']==rc[1][k]['driver'] and rc[0][k]['loads']==rc[1][k]['loads']
        assert len(rc[0][k]['loads'])==1
        for record in rc:record[k]['loads']=list(record[k]['loads'])
        for i,label in enumerate(('original','trial')):qcheck['signals'][k][label].update(rc[i][k])
    check={label:json.loads((ck/(label+'.json')).read_text()) for label in ('connect','sides')}
    assert check['connect']['clean'] and check['connect']['nets']==36275 and check['sides']['wrong']==0
    addr=loaded((q/'TT.log').read_text())
    ref=json.loads((post/'lane_probe.json').read_text())
    assert addr['20.7_max']['launch_ps']==ref['launch_QN_ps']
    assert addr['20.7_max']['result_ps']<ref['load_sweep_ps']['20.7_max']
    corners={}
    prior=json.loads((post/'window.json').read_text())['corners']
    prev={a['corner']:a['metrics'] for a in json.loads((post/'summary.json').read_text())['corners']}
    cdir=here/'measured';cdir.mkdir(exist_ok=True)
    for c in ('TT','FF','SS'):
        verify(q/(c+'.inputs'));verify(q/(c+'.ok'))
        old=slim(stats((src/f'signoff_{c}.txt').read_text(),'npu_rd_lane',c))
        new=slim(stats((q/(c+'.log')).read_text(),'npu_rd_lane',c))
        group=parent(q/'parent',c)
        assert group['return_data_bits']==2048
        before_groups=prior[c]
        before_groups.update(setup_ps=prev[c]['setup_reg_ps'],hold_ps=prev[c]['hold_reg_wns_ps'])
        assert sha(q/f'views/npu_rd_lane_{c}.lib')!=sha(src/f'views/npu_rd_lane_{c}.lib')
        for i,row in enumerate((q/'parent'/(c+'.inputs')).read_text().splitlines()[:3]):
            digest,path=row.split('  ',1)
            assert digest==sha(Path(path))
            if i==0:assert digest==sha(q/f'views/npu_rd_lane_{c}.lib')
            else:assert digest in (post/'summary.json').read_text()
        corners[c]=dict(child_original=old,child_trial=new,parent_original=before_groups,parent_trial=group)
        print(c,new['setup_reg_ps'],new['hold_reg_wns_ps'],group['setup_ps'],group['hold_ps'],group['max']['all_negative'],group['min']['all_negative'],[e['overlap'] for e in group['lanes']])
        for source,name in [(q/f'{c}.log','lane'),(q/'parent'/f'{c}.log','parent')]:
            (cdir/f'{name}_{c}.log.gz').write_bytes(gzip.compress(source.read_bytes(),mtime=0))
    if (ck/'drc.ok').exists():
        verify(ck/'drc.ok')
        check['drc']=json.loads((ck/'drc.json').read_text())
    report=dict(scope='Two read-lane nets. Parent uses the original extracted RC with a new timing model for all four lanes. No parent route changes.',approved=False,
        baseline=ref['load_sweep_ps'],measurements=addr,geometry=qcheck,control=control,checks=check,corners=corners,
        digests={p.name:sha(p) for p in [base/f'6_final.{e}' for e in ('v','odb','sdc','def','gds','spef')]+[out/'npu_rd_lane-address-trial.gds.gz']+list((q/'views').glob('*.lib'))})
    report['gds_caveat']='Four ram2p_4096x128 abstract SRAM instances. The model omits SRAM internals.'
    (cdir/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    for f in [q/'paths.tsv',q/'rcx.log',q/'route.log',q/'merge-trial.log',q/'merge-control.log',ck/'sides.json',ck/'connect.json',case/'control.json']:
        shutil.copyfile(f,cdir/f.name)
    (cdir/'SHA256SUMS').write_text(''.join(f'{v}  {k}\n' for k,v in sorted(report['digests'].items())))
    s=[]
    for c,val in corners.items():
        for mode,title in [('original','기존 R2'),('trial','주소 배선 수정')]:
            child=val['child_'+mode];p=val['parent_'+mode]
            s.append([c,title,child['setup_reg_ps'],child['hold_reg_wns_ps'],child['setup_pins_rule_ps'],int(child['slew_violations']),p['setup_ps'],p['hold_ps'],p['max']['all_negative'],p['min']['all_negative'],sum(v['overlap'] for v in p['lanes'])])
    writecsv(out/'NPU-address-timing-KO.csv',['코너','배선','레인 내부 셋업 (ps)','레인 내부 홀드 (ps)','레인 공통 핀 셋업 (ps)','레인 전이 위반 수','상위 내부 셋업 (ps)','상위 내부 홀드 (ps)','상위 내부 셋업 위반 단자 수','상위 내부 홀드 위반 단자 수','양방향 클록 조정 범위가 있는 레인 수'],s)
    wr=[]
    for c,val in corners.items():
        for mode,title in [('original','기존 R2'),('trial','주소 배선 수정')]:
            for lane in val['parent_'+mode]['lanes']:
                wr.append([c,title,lane['lane'],*[lane['bounds'][k]['slack_ps'] for k in ['out_setup','in_setup','out_hold','in_hold']],lane['lower_ps'],lane['upper_ps'],lane['best_ideal_slack_ps'],'있음' if lane['overlap'] else '없음',lane['bounds']['out_setup']['start']])
    writecsv(out/'NPU-address-lanes-KO.csv',['코너','배선','레인 번호','송신 셋업 (ps)','수신 셋업 (ps)','송신 홀드 (ps)','수신 홀드 (ps)','상대 클록 조정 하한 (ps)','조정 상한 (ps)','이상적 최선의 최소 여유 (ps)','조정 가능 범위','최악 송신 신호'],wr)
    r=[]
    for k in sorted(wanted):
        for mode,title in [('original','기존 R2'),('trial','주소 배선 수정')]:
            info=qcheck['signals'][k][mode]
            r.append([k,title,info['driver'],info['loads'][0],info['nm']/1000,info['via'],info['wire_fF'],info['resistors']])
    writecsv(out/'NPU-address-RC-KO.csv',['신호망','배선','시작','도착','배선 길이 (µm)','비아','배선 용량 (fF)','저항 구간 수'],r)
    print('PHYSICAL',r)
if __name__=='__main__':capture(*map(Path,sys.argv[1:]))
