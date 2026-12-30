"""Cross-check the strip proofs, OpenRCX fixtures and completed DRC core records."""
import csv
import gzip
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path
from inputs import sha


def read(p):
    return json.loads(p.read_bytes())


def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def spef(path,corrected):
    text=path.read_text()
    assert '*C_UNIT 1 PF\n' in text and '*R_UNIT 1 OHM\n' in text
    header,*nets=text.split('*D_NET ')
    names=dict(row.replace('\\','').split() for row in header.split('*NAME_MAP')[1].strip().splitlines())
    results={}
    for net in nets:
        first,rest=net.split('\n*CONN\n')
        key,cap=first.split()
        label=names[key]
        i=int(label[5])
        assert f'ck_t[{i}]'==label and i in (0,1)
        def pin(p):
            k,port=p.split(':')
            return names[k]+':'+port
        conns,rest=rest.split('*CAP\n')
        terms={pin(line.split()[1]):line.split()[2] for line in conns.splitlines()}
        source='u_spine:'+label
        target=f'tile[{i}].u_mac:clk'
        assert terms==({source:'O',target:'I'} if corrected else {source:'O'})
        caps,res=rest.split('*RES\n')
        assert abs(sum(float(x.split()[-1]) for x in caps.splitlines())-float(cap))<1e-7
        edges=defaultdict(dict)
        for line in res.split('*END')[0].splitlines():
            _,a,b,r=line.split()
            edges[pin(a)][pin(b)]=edges[pin(b)][pin(a)]=float(r)
        visited={source:0}
        stack=[source]
        while stack:
            k=stack.pop()
            for peer,r in edges[k].items():
                if peer not in visited:
                    visited[peer]=visited[k]+r
                    stack.append(peer)
        assert len(edges)==4 and (target in visited)==corrected and len(visited)==(4 if corrected else 2)
        if corrected:
            assert len(edges[source])==len(edges[target])==1 and sum(map(len,edges.values()))==6
        results[label]=dict(source=source,sink=target,connected=corrected,vertices=len(edges),
                            reachable=len(visited),sink_in_spef=target in terms,
                            series_ohm=round(visited[target],5) if corrected else None,
                            wire_ff=round(float(cap)*1000,6) if corrected else None)
    assert len(results)==2
    return dict(sha256=sha(path),nets=results)


def grid(end):
    n=round(end/30000)
    return [end*4*i//n for i in range(n)]+[end*4+1]


def audit(root,name,out):
    check=root/'check'
    p=check/name
    report=read(p.with_suffix('.json'))
    rec=read(p/'audit.json')
    h=sha(p/'inputs.json')
    setup=read(p/'inputs.json')
    assert setup['macros']=='' and setup['db_window']==30 and setup['halo']==2
    assert rec['report']==sha(p.with_suffix('.json')) and rec['database']==sha(p.with_suffix('.lyrdb.gz'))
    assert report['rules_checked']==266 and report['windows']==rec['windows']
    assert report['violations']==rec['markers']==report['upper_metals_only']==0
    assert not report['inside']
    x=grid(649728)
    y=grid(6596160 if name=='parent' else 7945392)
    jobs=[(a,b,c,d) for b,d in zip(y,y[1:]) for a,c in zip(x,x[1:])]
    assert len(jobs)==len(list(p.glob('*.gz')))-1==report['windows']
    with gzip.open(out/(name+'_windows.csv.gz'),'wt',newline='') as f:
        w=csv.writer(f)
        w.writerow(['id','x0_dbu','y0_dbu','x1_exclusive_dbu','y1_exclusive_dbu','markers','result_sha256'])
        for i,job in enumerate(['latchup']+jobs):
            claim=read_core(p/f'{i:06d}.gz')
            raw=claim['result']
            assert claim['key']==digest([h,i,job]) and claim['sha']==digest(raw),i
            if not i:
                assert raw==[report['latchup'],0]
                continue
            assert len(raw[0])==raw[3]==0
            w.writerow([i,*job,len(raw[0]),claim['sha']])
    assert rec['gds_sha256']==setup['gds']
    return dict(windows=len(jobs),markers=0,rules=report['rules_checked'],sha256=rec['gds_sha256'],
                t_seconds=report['seconds'],windows_csv_sha256=sha(out/(name+'_windows.csv.gz')))


def read_core(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def compare_restart(root):
    check=root/'check'
    a,b=[read(check/f'{name}.json') for name in ('parent','replay')]
    meta=['seconds','processor_seconds','memory_mb']
    assert {k:v for k,v in a.items() if k not in meta}=={k:v for k,v in b.items() if k not in meta}
    assert all(read_core(check/'parent'/f'{i:06d}.gz')==read_core(check/'replay'/f'{i:06d}.gz')
               for i in (4838,4839,4840))
    assert gzip.decompress((check/'parent.lyrdb.gz').read_bytes())==gzip.decompress((check/'replay.lyrdb.gz').read_bytes())
    replay=read(check/'replay/audit.json')
    assert replay['boundary_confirmed'] and replay['cached_calls']==4839
    return dict(boundary=4838,recomputed_windows=[4838,4839,4840],same_markers=True,ignored_metadata=meta)


def main(root,out):
    check=root/'check'
    out.mkdir(exist_ok=True)
    before,after,combined=[read(check/(n+'_extracted.json')) for n in ('original','npu_strip_parent','combined')]
    assert before['opens']==before['isolated_islands']==2 and before['shorts']==0
    assert [c['components'] for c in before['clocks']]==[2,2]
    assert [c['components'] for c in after['clocks']]==[1,1]
    assert before['synthesized_sha256']==after['synthesized_sha256']==combined['strip_netlist']==sha(check/'synth.json')
    for state in after,combined:
        assert not any(state[k] for k in ['shorts','opens','isolated_islands','missing_metal'])
        assert not any(state['unsupported_cuts'])
    change=read(check/'changed.json')
    assert change['combined_supply_components']==after['supplies']=={'VDD':1,'VSS':1}
    assert change['upper_changes']==change['strip_copy_changes']==0
    source=read(root/'build/inputs.json')
    assert source['unaltered']==78986 and source['changed']==['ck_t[0]','ck_t[1]']
    assert source['after']==sha(root/'build/npu_strip.def')==sha(root/'full/npu_strip_tag5_trial.def')==sha(root/'reopened/npu_strip_tag5_trial.def')
    kl=read(check/'independent.json')
    assert source['after']==kl['def_sha256'] and all(v==0 for v in kl['metal_xor_dbu2'].values())
    deck={}
    for name,stream,result in [('parent','npu_strip_parent',after),('combined','npu_channel_with_strip',combined)]:
        deck[name]=audit(root,name,out)
        assert sha(root/f'build/{stream}.gds')==result['gds_sha256']==deck[name]['sha256']
        deck[name].update(nets=result['logical_nets'],opens=result['opens'],shorts=result['shorts'])
        print(name,deck[name],flush=True)
    assert kl['gds_sha256']==after['gds_sha256'] and combined['gds_sha256']==change['channel_sha256']
    info=dict(scope='Routing with terminal models. No leaf internals, full STA, IR or acceptance.',
              decks=deck,original_opens=before['opens'],unchanged=source['unaltered'],odb_sha256=sha(root/'full/tag5_wires.odb'),
              def_sha256=source['after'],replay=compare_restart(root),rc_scope='Two isolated clocks only, no neighbouring routes or pin loads.',
              original=spef(root/'rc-rawclk/routes.spef',False),repaired=spef(root/'rc-fixclk/routes.spef',True))
    (out/'summary.json').write_text(json.dumps(info,indent=2)+'\n')


if __name__=='__main__':
    assert __debug__
    main(*(Path(x) for x in sys.argv[1:]))
