"""Independently compare return-path DEF records, netlist and available physical checks."""
from pathlib import Path
from collections import Counter
import gzip,hashlib,json,re,sys
from review import measure,base,root,logic
from trunk.landings import decode

def get(p):return json.loads(p.read_text())

def layout(folder,targets,placement,n):
    ignore=hashlib.sha256()
    sig=hashlib.sha256()
    routes={};terminals={};seen=set();power={'VDD':set(),'VSS':set()}
    with (folder/'6_final.def').open('rb') as f:
        for line in f:
            if line.startswith(b'COMPONENTS '):
                assert int(line.split()[1])==358662+3*n
                break
            ignore.update(line)
        count=0
        for line in f:
            if line.startswith(b'END COMPONENTS'):break
            if line.startswith(b'    - '):
                count+=1
                k=line.split(None,2)[1].decode()
                if k in placement:
                    assert k not in seen
                    seen.add(k)
                    x,y,o=line.decode().split(' + PLACED ( ')[1].replace(')','').split()[:3]
                    assert placement[k]==(line.split()[2].decode(),int(x),int(y),o),k
                    continue
            ignore.update(line)
        assert count==358662+3*n and seen==placement.keys()
        for line in f:
            if line.startswith(b'NETS '):
                assert int(line.split()[1])==29341+2*n
                break
            ignore.update(line)
        name=None;count=0
        for line in f:
            if line.startswith(b'END NETS'):break
            if line.startswith(b'    - '):
                name=line.split(None,2)[1].decode()
                count+=1
                if name in targets:
                    assert name not in routes and b'+ USE SIGNAL' in line
                    terminals[name]={a+'/'+b for a,b in re.findall(r'\( (\S+) (\S+) \)',line.decode().replace('\\',''))}
                    assert terminals[name]==targets[name][0],(name,terminals[name],targets[name][0])
                    routes[name]=[]
                    continue
            if name in power:
                power[name].update(re.findall(r'\( (\S+) '+name+r' \)',line.decode()))
            elif name in targets:
                item=decode(line)
                if item:routes[name].append(item)
            else:sig.update(line)
        assert count==29341+2*n and routes.keys()==targets.keys()
        for line in f:ignore.update(line)
    for name,w in routes.items():
        assert Counter(w)==Counter(map(tuple,targets[name][1])),name
    return sig.hexdigest(),ignore.hexdigest(),power

def check(t,old,plan_dir,dest,out):
    for path in [t/'inputs',t/'route.ok',old/'route.ok',old/'check.ok',old/'extract.ok']:measure.verify(path)
    src,dst=base(old),base(t)
    plan=get(plan_dir/'plan.json')
    pairs=plan['plan'];n=len(pairs)
    assert n==plan['selected'] and n>0
    assert plan['def_sha256']==measure.sha(src/'6_final.def')
    assert plan['odb_sha256']==measure.sha(src/'6_final.odb')
    assert measure.sha(src/'6_final.sdc')==measure.sha(dst/'6_final.sdc')
    orig={};new={};offsets={};oldslots={};additions={}
    delay='HB4xp67_ASAP7_75t_R';cap='DECAPx1_ASAP7_75t_R'
    norm=lambda txt:re.sub(r'\s+','',txt.replace('\\',''))
    for p in pairs:
        net,k=p['net'],p['name']
        x,y,ori=p['x'],p['y'],p['orient']
        oldslots[p['filler']]=('DECAPx10_ASAP7_75t_R',x,y,ori)
        for label,master,off in [('l',cap,0),('a',delay,216),('b',delay,594),('r',cap,972)]:
            offsets[k+label]=(master,x+off,y,ori)
        orig[net]=({p['launch'],p['load']},p['original'])
        new[net]=({p['launch'],k+'a/A'},p['source'])
        new[k+'_middle']=({k+'a/Y',k+'b/A'},p['middle'])
        new[k+'_sink']=({k+'b/Y',p['load']},p['sink'])
        additions[k+'a']=(delay,norm('.A('+net+'),.Y('+k+'_middle)'))
        additions[k+'b']=(delay,'.A('+k+'_middle),.Y('+k+'_sink)')
    assert len(orig)==len(oldslots)==n and len(new)==3*n and len(offsets)==4*n
    sig,remain,power=layout(src,orig,oldslots,0)
    sig2,remain2,supplies=layout(dst,new,offsets,n)
    assert (sig,remain)==(sig2,remain2)
    for k in ['VDD','VSS']:
        assert supplies[k]==(power[k]-oldslots.keys())|offsets.keys()
    a,b=logic(src),logic(dst)
    assert len(a)==15182 and len(b)==15182+2*n and b.keys()-a.keys()==additions.keys()
    for inst,(kind,pins) in additions.items():assert (b[inst][0],norm(b[inst][1]))==(kind,pins),inst
    changed={k for k,v in a.items() if b[k]!=v}
    assert changed=={'u_rd.lane[3].u_lane'},changed
    for inst in changed:
        oldkind,oldterms=a[inst];newkind,newterms=b[inst]
        assert oldkind==newkind
        pruned=norm(newterms)
        for p in pairs:
            # OpenROAD writes vector inputs as concatenations of scalar nets.
            name=p['name']+'_sink'
            pruned,nmatch=re.subn(r'(?<=[(,{])'+re.escape(name)+r'(?=[),}])',lambda _:norm(p['net']),pruned)
            assert nmatch==1,name
        assert norm(oldterms)==pruned
    dest.mkdir(parents=True,exist_ok=True)
    def keep(stem):
        body=(t/(stem+'.log')).read_bytes()
        assert b'finished 0 peak' in body and b'[ERROR' not in body
        (dest/(stem.replace('/','_')+'.log.gz')).write_bytes(gzip.compress(body,mtime=0))
        return body.decode()
    log=keep('insert_returns')
    assert log.count('CHAIN_ROUTE ')==n and f'CHAIN_PLACED {358662+3*n} {n}' in log and f'CHAIN_ROUTED {n}' in log
    info=dict(parent_def=plan['def_sha256'],accepted=False,gds=False,paths=n,buffers=2*n,logic=len(b),components=358662+3*n,
              old_decap10=n,new_decap1=2*n,other_signals=29339-n,unaffected_sha256=sig,unchanged_geometry_sha256=remain,
              terminal_sets_checked=3*n,local_markers=None,extracted_nets=None,corners={},
              digests={f.name:measure.sha(f) for f in [dst/('6_final.'+e) for e in ['v','odb','def','sdc']]})
    print('RETURN_NETS',n,len(b),sig[:12],remain[:12],flush=True)
    if (t/'check.ok').is_file():
        for f in ['east.ok','check.ok','window.inputs']:measure.verify(t/f)
        raw=keep('east')
        m=re.search(r'^HOLD_DRC east (\d+ \d+ \d+ \d+) (\d+)$',raw,re.M)
        scope=[int(x) for x in m[1].split()]
        x,y,u,v=scope
        assert f'HOLD_BOX_DONE east {n}' in raw
        assert all(x+500<=p['x']<u-1688 and y+500<=p['y']<v-770 for p in pairs)
        markers=(dst/'east.drc').read_bytes()
        count=markers.count(b'violation type:')
        assert len(markers)==int(m[2]) and (not markers or count)
        info.update(local_markers=count,region_nm=scope)
        (dest/'east.drc').write_bytes(markers)
        print('LOCAL_MARKERS',count,flush=True)
    if (t/'extract.ok').is_file():
        measure.verify(t/'extract.ok')
        count=29339+2*n
        assert info['local_markers']==0 and f'Extract {count} nets' in keep('extract')
        info['digests']['6_final.spef']=measure.sha(dst/'6_final.spef')
        info['extracted_nets']=count
        rc=measure.read_spef(dst/'6_final.spef',set(new),'npu_flash_end')
        for key,(terms,_) in new.items():
            assert rc[key]['loads']|{rc[key]['driver']}==terms
        print('RETURN_RCX',count,len(rc),flush=True)
    rows=[]
    for c in ['FF','TT','SS']:
        if not (t/f'sta/{c}.ok').is_file():continue
        assert info['extracted_nets']
        result=measure.parent(t/'sta',c)
        txt=keep('sta/'+c)
        assert (t/f'sta/{c}.inputs').read_text().splitlines()[:5]==(old/f'sta/{c}.inputs').read_text().splitlines()[:5]
        m=measure.stats(txt,'npu_flash_end',c)
        def negative(log):
            return {e:float(w) for w,e in re.findall(r'^NEG min ([-.\d]+) \S+ (\S+)$',log,re.M)}
        before,after=negative((old/f'sta/{c}.log').read_text()),negative(txt)
        assert result['min']['all_negative']==len(after)
        removed=sorted(before.keys()-after.keys());added=sorted(after.keys()-before.keys())
        result.update(metrics=m,removed=removed,added=added)
        info['corners'][c]=result
        rows.append([c,n,len(before),len(after),len(removed),len(added),result['hold_ps'],result['setup_ps'],result['max']['all_negative'],int(m['slew_violations']),int(m['cap_violations'])])
        print('RETURN_STA',*rows[-1],flush=True)
    if rows:measure.writecsv(out/('NPU-flash-return'+str(n)+'-KO.csv'),['코너','변경 경로','기존 홀드 위반','홀드 위반','해소','신규','내부 홀드 (ps)','내부 셋업 (ps)','셋업 위반','전이 위반','부하 위반'],rows)
    if (t/'rules/TT.ok').is_file():
        for s in ['ok','inputs']:measure.verify(t/('rules/TT.'+s))
        rule=measure.stats(keep('rules/TT'),'npu_flash_end','TT')
        assert all(rule[k]==info['corners']['TT']['metrics'][k] for k in ['setup_reg_ps','hold_reg_wns_ps','slew_violations','cap_violations'])
        info['common_tt_pin_setup_ps']=rule['setup_pins_rule_ps']
    (dest/'summary.json').write_text(json.dumps(info,indent=2)+'\n')
if __name__=='__main__':check(*map(Path,sys.argv[1:]))
