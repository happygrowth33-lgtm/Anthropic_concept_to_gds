"""Audit the 13 cell substitutions, two M7 delay insertions and re-extracted layout.

The fixed-route screen and the routed measurement are recorded separately.
Run from the repo root with current, parent, plan, evidence and report directories.
"""
import gzip,hashlib,json,re,shutil,sys
from pathlib import Path
from collections import Counter
from review import measure,base,logic
from trunk.landings import decode

def spef(q,nets):
    names={k.replace('.',r'\.'):k for k in nets}
    rc=measure.read_spef(q/'6_final.spef',set(names),'npu_flash_end')
    return {names[k]:v for k,v in rc.items()}

def layout(folder,targets,changes,count,nets):
    # Byte-compare the rest of the layout independently of the edit Tcl.
    wildcards=set()
    parts={'fixed':hashlib.sha256(),'signals':hashlib.sha256()}
    routes={};seen=set();power={'VDD':set(),'VSS':set()}
    with (folder/'6_final.def').open('rb') as f:
        for line in f:
            if line.startswith(b'COMPONENTS '):
                assert int(line.split()[1])==count
                break
            parts['fixed'].update(line)
        found=0
        for line in f:
            if line.startswith(b'END COMPONENTS'):break
            if line.startswith(b'    - '):
                found+=1
                k=line.split(None,2)[1].decode()
                if k in changes:
                    assert k not in seen
                    seen.add(k)
                    x,y,o=line.decode().split(' + PLACED ( ')[1].replace(')','').split()[:3]
                    assert changes[k]==(line.split()[2].decode(),int(x),int(y),o),k
                    continue
            parts['fixed'].update(line)
        assert found==count and seen==changes.keys()
        for line in f:
            if line.startswith(b'NETS '):
                assert int(line.split()[1])==nets
                break
            for supply in power:
                if f'( * {supply} )'.encode() in line:wildcards.add(supply)
            parts['fixed'].update(line)
        assert wildcards==power.keys()
        name=None;found=0
        for line in f:
            if line.startswith(b'END NETS'):break
            if line.startswith(b'    - '):
                name=line.split(None,2)[1].decode()
                found+=1
                if name in targets:
                    assert name not in routes and b'+ USE SIGNAL' in line
                    pins={a+'/'+b for a,b in re.findall(r'\( (\S+) (\S+) \)',line.decode().replace('\\',''))}
                    assert pins==targets[name][0],(name,pins,targets[name][0])
                    routes[name]=[]
                    continue
            if name in power:
                power[name].update(re.findall(r'\( (\S+) '+name+r' \)',line.decode()))
            elif name in targets:
                item=decode(line)
                if item:routes[name].append(item)
            else:parts['signals'].update(line)
        assert found==nets and routes.keys()==targets.keys()
        for line in f:parts['fixed'].update(line)
    for name,w in routes.items():
        assert Counter(w)==Counter(map(tuple,targets[name][1])),name
    return {k:v.hexdigest() for k,v in parts.items()},power

def read(path):return json.loads(path.read_text())

def keep(t,stem,dest):
    body=(t/(stem+'.log')).read_bytes()
    assert b'finished 0 peak' in body and b'[ERROR' not in body
    (dest/(stem.replace('/','_')+'.log.gz')).write_bytes(gzip.compress(body,mtime=0))
    return body.decode()

def audit(t,old,plan_dir,dest):
    for f in [t/'inputs',t/'route.ok',old/'route.ok',old/'check.ok',old/'extract.ok']:measure.verify(f)
    src,dst=base(old),base(t)
    plan=read(plan_dir/'plan.json');pairs=plan['plan']
    assert len(pairs)==plan['selected']==2
    assert plan['def_sha256']==measure.sha(src/'6_final.def')
    assert plan['odb_sha256']==measure.sha(src/'6_final.odb')
    assert measure.sha(src/'6_final.sdc')==measure.sha(dst/'6_final.sdc')
    before={};after={};previous={};current={};additions={};resized={}
    delay='HB4xp67_ASAP7_75t_R';cap='DECAPx1_ASAP7_75t_R'
    norm=lambda txt:re.sub(r'\s+','',txt.replace('\\',''))
    for p in pairs:
        net,k=p['net'],p['name']
        x,y,ori=p['x'],p['y'],p['orient']
        previous[p['filler']]=('DECAPx10_ASAP7_75t_R',x,y,ori)
        for label,master,off in [('l',cap,0),('a',delay,216),('b',delay,594),('r',cap,972)]:
            current[k+label]=(master,x+off,y,ori)
        before[net]=({p['launch'],p['load']},p['original'])
        after[net]=({p['launch'],k+'a/A'},p['source'])
        after[k+'_middle']=({k+'a/Y',k+'b/A'},p['middle'])
        after[k+'_sink']=({k+'b/Y',p['load']},p['sink'])
        additions[k+'a']=(delay,norm('.A('+net+'),.Y('+k+'_middle)'))
        additions[k+'b']=(delay,'.A('+k+'_middle),.Y('+k+'_sink)')
    edits=read(plan_dir/'edited.json')
    keyed={r['name']:r for r in edits}
    assert len(keyed)==len(edits)==8
    original=spef(src,{r['net'] for r in edits})
    rows=(plan_dir/'edit.txt').read_text().splitlines()
    for row in rows:
        k,orig,new,x,y,o,pin,cuts,index=row.split()
        x=int(x);y=int(y)
        assert k not in resized
        resized[k]=(orig,new)
        previous[k]=(orig,x,y,o)
        current[k]=(new,x,y,o)
        if orig.startswith('INVx3_'):
            current['FILLER_'+index]=('FILLER_ASAP7_75t_R',x+162,y,o)
        if pin=='none':
            assert k not in keyed and int(cuts)==0
            continue
        r=keyed[k];net=r['net']
        assert r['pin']==pin and r['old']-r['new']==(108 if orig.startswith('INVx3_') else 18)
        terms={original[net]['driver']}|original[net]['loads']
        assert k+'/'+pin in terms and sum(w[3:5]==['via','VIA12'] for w in r['after'])==int(cuts)
        for name,coord in [('before','old'),('after','new')]:
            assert r[name].count(['M1',str(r[coord]),str(r['y']),'via','VIA12'])==1
        before[net]=(terms,r['before'])
        after[net]=(terms,r['after'])
    assert Counter(resized.values())==Counter({
        ('INVx1_ASAP7_75t_R','INVxp33_ASAP7_75t_R'):8,
        ('INVx3_ASAP7_75t_R','INVx1_ASAP7_75t_R'):3,
        (delay,'BUFx4_ASAP7_75t_R'):2})
    assert len(previous)==15 and len(current)==24 and len(before)==10 and len(after)==14
    unchanged,power=layout(src,before,previous,358788,29425)
    again,supply=layout(dst,after,current,358797,29429)
    assert unchanged==again,(unchanged,again)
    for k in power:
        # Ordinary signals use SPECIALNETS wildcard rails. Compare the
        # explicit power attachments added by this and previous ECOs.
        assert {'rdelay_014b','rdelay_031b'}<=power[k]
        assert supply[k]==(power[k]-(previous.keys()-current.keys()))|(current.keys()-previous.keys())
    a,b=logic(src),logic(dst)
    assert len(a)==15266 and len(b)==15270 and b.keys()-a.keys()==additions.keys()
    for inst,(kind,pins) in additions.items():assert (b[inst][0],norm(b[inst][1]))==(kind,pins),inst
    changed={k for k,v in a.items() if b[k]!=v}
    assert changed==set(resized)|{'u_rd.lane[3].u_lane','hold3027'},changed
    for inst,(orig,new) in resized.items():
        assert a[inst][0]==orig and b[inst]==(new,a[inst][1]),inst
    for p in pairs:
        inst=p['load'].rsplit('/',1)[0]
        assert a[inst][0]==b[inst][0]
        name=p['name']+'_sink'
        restored,nmatch=re.subn(r'(?<=[(,{])'+re.escape(name)+r'(?=[),}])',lambda _:norm(p['net']),norm(b[inst][1]))
        assert nmatch==1 and restored==norm(a[inst][1]),inst
    dest.mkdir(parents=True,exist_ok=True)
    for file in ['edit.txt','edited.json','plan.json','wires.tsv','sites.txt']:
        shutil.copyfile(plan_dir/file,dest/file)
    log=keep(t,'insert_returns',dest)
    assert log.count('CHAIN_ROUTE ')==2 and 'CHAIN_PLACED 358797 2' in log and 'CHAIN_ROUTED 2' in log
    print('CONTROL_LAYOUT',len(a),len(b),unchanged,flush=True)
    info=dict(parent_def=plan['def_sha256'],accepted=False,gds=False,chains=2,changes=len(resized),logic=len(b),components=358797,
              edits=8,unchanged_signals=29413,unchanged_sha256=unchanged,terminal_sets_checked=len(after),regions={},
              extracted_nets=None,corners={},digests={f.name:measure.sha(f) for f in [dst/('6_final.'+e) for e in ['v','odb','def','sdc']]})
    return info,after

def negative(text,mode='min'):
    return {e:float(w) for w,e in re.findall(r'^NEG '+mode+r' ([-.\d]+) \S+ (\S+)$',text,re.M)}

def record(t,old,stem,c,dest):
    result=measure.parent(t/stem,c)
    txt=keep(t,stem+'/'+c,dest)
    assert (t/f'{stem}/{c}.inputs').read_text().splitlines()[:5]==(old/f'sta/{c}.inputs').read_text().splitlines()[:5]
    m=measure.stats(txt,'npu_flash_end',c)
    before=(old/f'sta/{c}.log').read_text()
    values=negative(txt)
    assert len(values)==result['min']['all_negative']
    result['removed']=sorted(negative(before).keys()-values.keys())
    result['added']=sorted(values.keys()-negative(before).keys())
    result.update(metrics=m,negative_hold_ps=values,log_sha256=measure.sha(t/f'{stem}/{c}.log'))
    print('CONTROL_STA',stem,c,result['setup_ps'],result['hold_ps'],len(values),m['slew_violations'],flush=True)
    return result

def screen(old,plan_dir,dest):
    dest.mkdir(parents=True,exist_ok=True)
    info=dict(physical=False,accepted=False,gds=False,parent_def=measure.sha(base(old)/'6_final.def'),swaps=13,corners={})
    cells=[row.split()[0] for row in (plan_dir/'edit.txt').read_text().splitlines()]
    assert len(cells)==len(set(cells))==13
    for c in ['FF','TT','SS']:
        txt=(old/f'control11/{c}.log').read_text()
        assert re.findall(r'^CONTROL_DELAY (\S+) ',txt,re.M)==cells
        info['corners'][c]=record(old,old,'control11',c,dest)
    assert set(info['corners']['FF']['negative_hold_ps'])=={p['end'] for p in read(plan_dir/'plan.json')['plan']}
    (dest/'screen.txt').write_text(''.join(' '.join(row.split()[:5])+'\n' for row in (plan_dir/'edit.txt').read_text().splitlines()))
    assert measure.sha(dest/'screen.txt') in (old/'control11/FF.inputs').read_text()
    (dest/'summary.json').write_text(json.dumps(info,indent=2)+'\n')
    return info

def check(t,old,plan_dir,dest,out):
    prior=screen(old,plan_dir,dest.parent/'control13')
    info,nets=audit(t,old,plan_dir,dest)
    assert prior['parent_def']==info['parent_def']
    dst=base(t)
    if (t/'check.ok').exists():
        for f in ['check.ok','window.inputs']:measure.verify(t/f)
        for region,expected in [('east',4),('read',3),('control',8)]:
            measure.verify(t/(region+'.ok'))
            raw=keep(t,region,dest)
            m=re.search(r'^HOLD_DRC '+region+r' (\d+ \d+ \d+ \d+) (\d+)$',raw,re.M)
            assert m and f'HOLD_BOX_DONE {region} 15' in raw
            assert re.search(r'^WINDOW_PHYSICAL '+region+r' \d+ \d+ \d+ '+str(expected)+r' 29429$',raw,re.M)
            markers=(dst/(region+'.drc')).read_bytes()
            assert len(markers)==int(m[2])==0
            info['regions'][region]=dict(box_nm=list(map(int,m[1].split())),markers=0,sites=expected)
        print('LOCAL_DRC',info['regions'],flush=True)
    if (t/'extract.ok').exists():
        measure.verify(t/'extract.ok')
        assert len(info['regions'])==3 and 'Extract 29427 nets' in keep(t,'extract',dest)
        info['digests']['6_final.spef']=measure.sha(dst/'6_final.spef')
        info['extracted_nets']=29427
        rc=spef(dst,nets)
        for key,(terms,_) in nets.items():
            assert rc[key]['loads']|{rc[key]['driver']}==terms
            rc[key]['loads']=sorted(rc[key]['loads'])
        info['parasitics']=rc
        print('CONTROL_RCX',info['extracted_nets'],len(rc),flush=True)
    rows=[]
    for c in ['FF','TT','SS']:
        if not (t/f'sta/{c}.ok').exists():continue
        assert info['extracted_nets']
        data=record(t,old,'sta',c,dest)
        info['corners'][c]=data
        metrics=data['metrics']
        rows.append([c,len(negative((old/f'sta/{c}.log').read_text())),prior['corners'][c]['min']['all_negative'],
                     data['min']['all_negative'],len(data['removed']),len(data['added']),data['hold_ps'],
                     data['setup_ps'],data['max']['all_negative'],int(metrics['slew_violations']),int(metrics['cap_violations'])])
    if (t/'rules/TT.ok').exists():
        for f in ['ok','inputs']:measure.verify(t/('rules/TT.'+f))
        rule=measure.stats(keep(t,'rules/TT',dest),'npu_flash_end','TT')
        assert all(rule[k]==info['corners']['TT']['metrics'][k] for k in ['setup_reg_ps','hold_reg_wns_ps','slew_violations','cap_violations'])
        info['common_tt_pin_setup_ps']=rule['setup_pins_rule_ps']
    if rows:
        measure.writecsv(out/'NPU-flash-control-KO.csv',
            ['코너','이전 홀드 위반','셀 13개 교체 추정치','재배선 후 홀드 위반','해소','신규','내부 홀드 (ps)','내부 셋업 (ps)','내부 셋업 위반','전이 위반','부하 위반'],rows)
    (dest/'summary.json').write_text(json.dumps(info,indent=2)+'\n')

if __name__=='__main__':check(*map(Path,sys.argv[1:]))
