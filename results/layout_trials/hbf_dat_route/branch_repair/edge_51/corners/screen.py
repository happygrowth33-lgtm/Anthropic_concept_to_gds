"""Audit the two-guide trial, including the archived 93-buffer SRAM checks."""
from pathlib import Path
import csv,json,re,sys
src=Path(__file__).resolve().parent
sys.path.insert(0,str(src.parents[1]))
from compare_bus import timing,parse_bus,CORNERS
if not __debug__:raise ValueError('Assertions required')
def load(p):return json.loads(p.read_text())
def sep(text,c):
    rows={}
    for tag,n in [('BUS',88),('ENABLE',9)]:
        assert tag+'_COMPLETE '+c in text
        for mode in ['max','min']:
            assert f'{tag}_COUNT {c} {mode} {n}' in text
            points={}
            for s in text.splitlines():
                if not s.startswith(f'{tag}_PATH {c} {mode} '):continue
                _,_,_,v,a,b=s.split()
                assert b not in points and (tag=='BUS' or a=='u_wr.dr_re$_DFF_PN0_/QN')
                points[b]=(float(v),a)
            assert len(points)==n
            rows[tag,mode]=points
    return rows
def walk(folder,c,mode,digest,base,old):
    info=load(folder/(c+'.json'))
    data=(folder/'probe.log').read_text()
    assert info['inputs'].pop('guided_odb')==digest
    assert info['inputs'].pop('check.tcl')==timing.sha(folder/'check.tcl')
    assert info==base and data.count('CROSS_INPUT_OK '+c+' '+mode)==1
    assert data.count('CROSS_COMPLETE '+c)==1
    assert data.count('GRT_VALIDATED hbf_dat '+c+' '+timing.sha(folder/(c+'.json')))==1
    assert not re.search(r'^\[ERROR|stopping only this trial|EST-0026',data,re.M)
    assert 'finished 0 peak MiB' in data and 'GRT_ESTIMATE asap7 hbf_dat '+c+' check_ps 1000' in data
    assert (folder/'check.tcl').read_text().endswith((src/'paths.tcl').read_text())
    data=re.sub(r'^monitor \(MiB\) \d+ \d+ t \d+\n','',data,flags=re.M)
    tns,wns=map(float,re.search(r'^GRT_RULE\ntns max ([-\d.]+)\nworst slack max ([-\d.]+)',data,re.M).groups())
    assert tns==old['common_setup_tns'] and wns==old['common_setup_ps'],(c,tns,wns)
    for k in ['tree_min_ps','tree_max_ps']:
        assert float(re.search(r'^GRT_ESTIMATE asap7 hbf_dat '+c+' '+k+r' ([-\d.]+)',data,re.M)[1])==old[k]
    wires={}
    for net in ['net20906','net23877']:
        for sense in ['max','min']:
            rows=[s.split() for s in data.splitlines() if s.startswith(f'CROSS_PATH {c} {net} {sense} ')]
            assert len(rows)==1 and f'CROSS_COUNT {c} {net} {sense} 1' in data
            _,_,_,_,v,a,b=rows[0]
            wires[net,sense]=dict(ps=float(v),src=a,dst=b)
        assert wires[net,'max']['dst']==wires[net,'min']['dst']
    return wires
def audit(ref,work,c,paired):
    r=ref/'check'/c
    w=work/('cross-'+c)
    model=load(ref/'resources.json')
    route=load(src.parent/'measured/checked.json')
    other={**model,'trial_odb_sha256':route['trial_odb_sha256']}
    a,x,m,z,v=timing.read(c,r,True,model)
    b,y,n,q,s=timing.read(c,w,True,other)
    assert a.pop('check.tcl')!=b.pop('check.tcl') and a==b
    hist=load(r/'result.json')
    assert hist['modified']==x and hist['trial_sha256']==v
    assert (w/'check.tcl').read_bytes()==(r/'check.tcl').read_bytes()+b'\n'+(src/'paths.tcl').read_bytes()
    assert z==q and not any('EST-0026' in ln for ln in q)
    text=(r/'probe.log').read_text()
    prior=parse_bus(text,c)
    address=sep(text,c)
    for sense in ['max','min']:assert prior[sense]==address['BUS',sense]
    trial=sep((w/'probe.log').read_text(),c)
    assert trial.keys()==address.keys()
    report=dict(reference=x,trial=y,reference_log=v,trial_log=s,endpoints={},changes={})
    for key,group in trial.items():
        assert group.keys()==address[key].keys()
        for pin,(_,start) in group.items():assert address[key][pin][1]==start
        worst=min(a[0] for a in group.values())
        tag=('address' if key[0]=='BUS' else 'enable')+'_'+('setup' if key[1]=='max' else 'hold')
        report['endpoints'][tag]=dict(worst=worst,failed=sum(a[0]<0 for a in group.values()),covered=len(group),
            changed=sum(address[key][pin]!=row for pin,row in group.items()))
    original=load(r/(c+'.json'))
    assert original['inputs'].pop('guided_odb')==model['trial_odb_sha256']
    assert original['inputs'].pop('check.tcl')==timing.sha(r/'check.tcl')
    cross=walk(w,c,'cross',other['trial_odb_sha256'],original,y)
    print(c,'metrics changed',[k for k in x if x[k]!=y[k]],'endpoint checks changed',sum(row['changed'] for row in report['endpoints'].values()),'slew',len(n),'setup',y['common_setup_ps'],'hold',y['hold_ps'])
    if paired:
        olddir=work/('reference-'+c)
        prev=walk(olddir,c,'reference',model['trial_odb_sha256'],original,x)
        report['reference_path_log']=timing.sha(olddir/'probe.log')
        for key,val in cross.items():
            assert prev[key]['dst']==val['dst']
            diff=round(val['ps']-prev[key]['ps'],6)
            report['changes'][' '.join(key)]=dict(before=prev[key],after=val,delta_ps=diff)
            print(c,*key,prev[key]['ps'],val['ps'],diff)
    return report
def run(ref,work,out):
    data={c:audit(ref,work,c,True) for c in CORNERS}
    out.mkdir(exist_ok=True)
    obj=dict(block='hbf_dat',check_ps=1000,scope='global-route estimate',accepted=False,corners=data)
    (out/'screen.json').write_text(json.dumps(obj,indent=2)+'\n')
    with (out/'paths.csv').open('w',newline='',encoding='utf-8-sig') as stream:
        w=csv.writer(stream,lineterminator='\n')
        w.writerow(['코너','배선','검사','93개 버퍼 수정안 여유(ps)','추가 우회 후 여유(ps)','변화(ps)','기존 시작점','수정 후 시작점','끝점'])
        for co,d in data.items():
            for pair,r in d['changes'].items():
                net,mode=pair.split()
                w.writerow([co,net,'셋업' if mode=='max' else '홀드',r['before']['ps'],r['after']['ps'],r['delta_ps'],r['before']['src'],r['after']['src'],r['after']['dst']])
if __name__=='__main__':
    ref,work=map(Path,sys.argv[1:3])
    if len(sys.argv)>3:
        for co in sys.argv[3:]:audit(ref,work,co,(work/('reference-'+co)/'ok.sha').is_file())
    else:run(ref,work,src/'measured')

