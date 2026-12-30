"""Trace fast-corner return paths through actual buffers, and cross-check their SPEF nets."""
from pathlib import Path
import sys,json,re
from collections import Counter
here=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(here))
import measure
from parasitics import read_spef
from clock.sites import cells
dest=here/'measured/trunk'
def trace(folder,lib,output):
    board=Path((folder/'stage').read_text().strip())/'results/asap7/npu_flash_end/base'
    assert measure.sha(lib)==json.loads((here/'measured/clock/landing.json').read_text())['lef_sha256']
    for f in ('route.ok','extract.ok','sta/TT.ok','sta/FF.ok','sta/SS.ok'):
        measure.verify(folder/f)
    def report(c):return (folder/f'sta/{c}.log').read_text()
    def values(c,mode):
        pts=re.findall(rf'^PAIR inbound {mode} ([-0-9.]+) (\S+) (\S+)$',report(c),re.M)
        assert len(pts)==2224
        return {(s,e):float(v) for v,s,e in pts}
    ttu,tth,ff,ssu,ssh=[values(c,m) for c,m in [('TT','max'),('TT','min'),('FF','min'),('SS','max'),('SS','min')]]
    assert ttu.keys()==tth.keys()==ff.keys()==ssu.keys()==ssh.keys()
    fails={(a,b):float(t) for t,a,b in re.findall(r'^NEG min ([-0-9.]+) (\S+) (\S+)$',report('FF'),re.M)}
    targets={k:v for k,v in ff.items() if v<0}
    assert len(targets)==75 and len(fails)==86 and all(fails[k]==v for k,v in targets.items())
    starts={a for a,b in targets}
    endpoints={b for a,b in targets}
    mapping={}
    by_name={}
    drivers={}
    locations={}
    rawpins={}
    routes={}
    mode=None
    with (board/'6_final.def').open() as stream:
        for line in stream:
            if line.startswith('COMPONENTS '):mode='place'
            if line.startswith('NETS '):mode='route'
            if line.startswith(('END COMPONENTS','END NETS')):mode=None
            if mode=='place' and line.startswith('    - ') and 'BUFx' in line:
                name,master=line.split()[1:3]
                m=re.search(r'\+ PLACED \( (\d+) (\d+) \) (N|FS) ;',line)
                if m:locations[name]=(master,int(m[1]),int(m[2]),m[3])
            if mode!='route' or not line.startswith('    - '):continue
            net=line.split()[1]
            pairs=re.findall(r'\( (\S+) (\S+) \)',line.replace('\\',''))
            pins=[inst+'/'+p for inst,p in pairs]
            if len(pins)==2:
                for i,pin in enumerate(pins):
                    if pin in starts or pin.rsplit('/',1)[0] in locations and pin.endswith('/Y'):
                        assert pin not in mapping
                        mapping[pin]=(net,pins[1-i])
    for src,end in targets:
        herepin=src
        buffers=[]
        nets=[]
        while True:
            key,pin=mapping[herepin]
            assert key not in by_name
            by_name[key]=(herepin,pin)
            nets.append(key)
            if pin==end:break
            cell,port=pin.rsplit('/',1)
            assert port=='A' and cell in locations and cell not in buffers
            buffers.append(cell)
            herepin=cell+'/Y'
        routes[src,end]=(buffers,nets)
    rc=read_spef(board/'6_final.spef',set(by_name),'npu_flash_end')
    for k,(src,end) in by_name.items():
        assert rc[k]['driver']==src and rc[k]['loads']=={end},(k,src,end,rc[k]['driver'],rc[k]['loads'])
    vias={k:[] for k in by_name}
    with (board/'6_final.def').open() as f:
        key=None
        for line in f:
            if line.startswith('    - '):
                key=line.split()[1]
            if key in vias and ' VIA12' in line:
                vias[key].append(tuple(map(int,re.search(r'\( (\d+) (\d+) \) VIA12',line).groups())))
    choices=cells(lib)
    cand=[]
    eligible={}
    def access(inst,nets):
        old,x,y,ori=locations[inst]
        alt='HB2xp67_ASAP7_75t_R'
        assert choices[old][:2]==choices[alt][:2] and choices[old][2]['VDD']==choices[alt][2]['VDD'] and choices[old][2]['VSS']==choices[alt][2]['VSS']
        hit=True
        points={}
        for pin,net in zip(('A','Y'),nets):
            def ok(master,u,v):return any(a<=u<=c and b<=v<=d for a,b,c,d in choices[master][2][pin])
            local=[(a-x,b-y if ori=='N' else 270-(b-y)) for a,b in vias[net]]
            points[pin]=[p for p in local if ok(old,*p)]
            assert points[pin],(inst,pin,local)
            hit=hit and all(ok(alt,*p) for p in points[pin])
        eligible[inst]=dict(old=old,alternative=alt,position_nm=[x,y],orientation=ori,current_via_centres_nm=points,via_centres_retained=hit)
        if hit:cand.append(f'{inst} {old} {alt} {x} {y}')
        return hit
    entries=[]
    allrows=[]
    for (a,b),v in sorted(targets.items(),key=lambda k:k[1]):
        buffers,nets=routes[a,b]
        typ=[locations[n][0].split('_')[0] for n in buffers]
        signal=[n for i,n in enumerate(buffers) if typ[i]=='BUFx2' and access(n,nets[i:i+2])]
        lane=int(re.search(r'lane\[(\d+)\]',b)[1])
        caps=[rc[k]['wire_fF'] for k in nets]
        entries.append(dict(start=a,end=b,lane=lane,wire_fF=caps,nets=nets,buffers=buffers,masters=typ,screenable=signal,
                            ff_hold_ps=v,tt_setup_ps=ttu[a,b],tt_hold_ps=tth[a,b],ss_setup_ps=ssu[a,b],ss_hold_ps=ssh[a,b]))
        allrows.append([lane,a,b,v,ttu[a,b],tth[a,b],ssu[a,b],ssh[a,b],len(buffers),' / '.join(typ),' / '.join(buffers),' / '.join(signal),round(sum(caps),5)])
    stats=dict(total=len(fails),inbound=len(entries),lanes=Counter(k['lane'] for k in entries),direct=sum(not k['buffers'] for k in entries),
               screened_paths=sum(bool(k['screenable']) for k in entries),min_tt_setup_ps=min(r['tt_setup_ps'] for r in entries),
               min_ss_setup_ps=min(r['ss_setup_ps'] for r in entries),nets=len(rc))
    doc=dict(scope='Same return endpoints on all three corners. Pin accessibility is only a screen. No modification or estimated benefit applied.',stats=stats,
             sites=eligible,paths=entries,other_ff=[dict(start=a,end=b,ff_hold_ps=v) for (a,b),v in fails.items() if (a,b) not in targets])
    (dest/'ff_returns.json').write_text(json.dumps(doc,indent=2)+'\n')
    (dest/'hold_candidates.txt').write_text(''.join(k+'\n' for k in sorted(cand)))
    measure.writecsv(output/'NPU-flash-FF-returns-KO.csv',['레인','송신','수신','FF 홀드 (ps)','TT 셋업 (ps)','TT 홀드 (ps)','SS 셋업 (ps)','SS 홀드 (ps)','버퍼 수','셀 종류','버퍼 이름','HB2로 교체 시 비아 중심 유지 후보','배선 용량 합계 (fF)'],allrows)
    print('FF',stats,'eligible',len(cand),'of',len(eligible))
if __name__=='__main__':trace(*map(Path,sys.argv[1:]))
