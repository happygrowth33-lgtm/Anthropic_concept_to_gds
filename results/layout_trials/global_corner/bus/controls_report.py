"""Compare all 68 write-enable endpoints and check that all 2,048 f_d paths are unchanged."""
import csv,json,sys
from pathlib import Path
from inputs import sha,timing,require,topology
from valid_report import paths
from enable_verify import validate
from collect import export

folder=Path(__file__).resolve().parent/'measured/controls'

def compare(bus,lib,out,corners):
    q=bus/'controls'
    proof=validate(bus,lib)
    assert proof==json.loads((q/'proof.json').read_text())
    p,_=topology(bus)
    stats=[]
    rows=[['코너','입력','목적지','종류','기준 자체 셋업 (ps)','변경 자체 셋업 (ps)','기준 공통 셋업 (ps)','변경 공통 셋업 (ps)','기준 홀드 (ps)','변경 홀드 (ps)']]
    for c in corners:
        base,r0,m0=timing(bus/'hold/sta',c,p)
        after,r1,m1=timing(q/'sta',c,p)
        assert all(after[i]==base[i] for i in base)
        for k in ('check.tcl','guided_odb'):
            assert m0.pop(k)!=m1.pop(k)
        assert m0==m1
        orig=paths(bus,c);rev=paths(bus,c,'controls')
        assert orig.keys()==rev.keys()
        edits=0;gains=[];bylane=[]
        for i in range(4):
            targets=[x for x in orig if x[0]==i]
            assert len(targets)==17
            for key in sorted(targets):
                a,b=orig[key],rev[key]
                if i<2:assert a==b
                if a!=b:
                    edits+=1
                    gains.append(b['max']-a['max'])
                pin=key[1]
                rows.append([c,f'f_v[{i}]',pin,'SRAM 쓰기' if pin.endswith('u_ram/we') else 'FIFO 제어',
                             a['max'],b['max'],round(a['max']+80,5),round(b['max']+80,5),a['min'],b['min']])
            def metrics(table):
                s=min(table[k]['max'] for k in targets)
                return dict(common_setup_ps=round(s+80,5),own_setup_ps=s,hold_ps=min(table[k]['min'] for k in targets),
                            common_fail=sum(table[k]['max']<-80 for k in targets))
            bylane.append(dict(lane=i,before=metrics(orig),after=metrics(rev)))
        assert edits==34 and min(gains)>0
        assert all(x['after']['hold_ps']>=0 for x in bylane)
        assert r1['hold_ps']>=r0['hold_ps']-.001 and r1['common_setup_ps']>=r0['common_setup_ps']-.001
        assert r1['cap']==r0['cap']==r1['fanout']==r0['fanout']==0
        stats.append(dict(corner=c,before=r0,after=r1,changed_endpoints=edits,min_gain_ps=round(min(gains),5),lanes=bylane))
        print('CONTROL',c,'WNS',r0['common_setup_ps'],r1['common_setup_ps'],'hold',r1['hold_ps'],'slew',r0['slew'],r1['slew'],
              'min_enable',min(x['after']['hold_ps'] for x in bylane),'min_gain',round(min(gains),2),flush=True)
    if set(corners)=={'TT','FF','SS'}:
        assert len(rows)==205
        dest=out/'NPU-edge-A-valid-comparison-KO.csv'
        with dest.open('w',encoding='utf-8-sig',newline='') as f:
            csv.writer(f,lineterminator='\n').writerows(rows)
        export(dest,folder/dest.name)
        for case in ['valid','controls']:
            for name in (['pins.tsv','guides.tsv','box.log','hold.tsv'] if case=='valid' else ['delta.json','proof.json','cuts.tsv','original.tsv','trial.tsv','reopened.tsv','tree.log','valid.tsv','bypass.log','eco_reopen.log']):
                export(bus/case/name,folder/case/name)
        export(bus/'supply/controls.log',folder/'controls/supply.log')
        for f in (q/'sta').iterdir():
            if f.suffix in ['.json','.log','.tcl']:export(f,folder/'sta'/(f.name+('.gz' if f.suffix=='.log' else '')))
        result=dict(scope='f_v only, relative to hold. Native setup uses 280 ps, common uses 200 ps. Block metrics from separate STA.',checks=stats)
        (folder/'comparison.json').write_text(json.dumps(result,indent=2)+'\n')

if __name__=='__main__':compare(*map(Path,sys.argv[1:4]),sys.argv[4:] or ['TT','FF','SS'])
