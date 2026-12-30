"""Cross-check every timing path with the stages read from the OpenDB netlist."""
import csv,hashlib,json,re
from collections import defaultdict,Counter
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from collect import measurement,require,sha

def topology(d):
    require(d/'trace.ok')
    with (d/'paths.tsv').open() as f:
        paths={int(row['bit']):row for row in csv.DictReader(f,delimiter='\t')}
    assert sorted(paths)==list(range(2048))
    links=defaultdict(list)
    with (d/'links.tsv').open() as f:
        for row in csv.DictReader(f,delimiter='\t'):
            bit=int(row.pop('bit'))
            assert int(row['stage'])==len(links[bit])
            links[bit].append(row)
    buffers=set()
    names=set()
    for i,p in paths.items():
        seq=links[i]
        assert len(seq)==int(p['buffers'])+1 and p['first_net']==seq[0]['net']==f'f_d[{i}]'
        assert seq[-1]['sink']==p['macro'] and seq[-1]['pin']==p['pin']==f'wdata[{i%128}]'
        assert p['macro'].replace('\\','')==f'lane[{i//512}].u_f.m.col[{(i%512)//128}].u_ram'
        assert p['model']=='ram2p_64x128' and seq[-1]['model']==p['model']
        for k,row in enumerate(seq):
            assert row['net'] not in names
            names.add(row['net'])
            if k:
                assert seq[k-1]['sink']==row['driver'] and row['driver'] not in buffers
                buffers.add(row['driver'])
            if k<len(seq)-1:assert row['model'].startswith('BUFx') and row['pin']=='A'
    assert len(names)==36320 and len(buffers)==34272
    return paths,links

def timing(folder,c,paths):
    require(folder/(c+'.ok'))
    text=(folder/(c+'.log')).read_text()
    meta=json.loads((folder/(c+'.json')).read_text())
    assert meta['block']=='npu_edge_a' and meta['corner']==c
    assert 'GRT_VALIDATED npu_edge_a '+c+' '+sha(folder/(c+'.json')) in text
    assert 'finished 0 peak' in text and '[ERROR' not in text
    assert meta['inputs']['check.tcl']==sha(folder/'check.tcl')
    vals={k:{} for k in paths}
    for kind,slack,bit,pin in re.findall(r'^BUS_SLACK (max|min) ([-\d.]+) f_d\[(\d+)\] (\S+)$',text,re.M):
        i=int(bit);p=paths[i]
        assert pin==p['macro'].replace('\\','')+'/'+p['pin'] and kind not in vals[i]
        vals[i][kind]=float(slack)
    for kind in ['max','min']:
        assert f'BUS_COUNT {kind} 2048' in text and all(kind in r for r in vals.values())
    row={}
    for k in ['max','min']:
        hits=list(map(float,re.findall('^worst slack '+k+r' ([-\d.]+)$',text,re.M)))
        if k=='max':
            assert len(hits)==2
            row['own_setup_ps'],row['common_setup_ps']=hits
        else:
            assert len(hits)==1
            row['hold_ps']=hits[0]
    for k,name in [('slew','slew_violations'),('cap','cap_violations'),('fanout','fanout_violations')]:
        row[k]=int(re.search(r'^GRT_ESTIMATE asap7 npu_edge_a '+c+' '+name+r' (\d+)$',text,re.M)[1])
    row['total_negative_setup_ps']=list(map(float,re.findall(r'^tns max ([-\d.]+)$',text,re.M)))[1]
    row['total_negative_hold_ps']=float(re.search(r'^tns min ([-\d.]+)$',text,re.M)[1])
    return vals,row,meta['inputs']

def summarize(t):
    setup=[k['max'] for k in t.values()]
    hold=[k['min'] for k in t.values()]
    return dict(own_fail=sum(x<0 for x in setup),common_fail=sum(x<-300 for x in setup),
                own_setup_ps=min(setup),common_setup_ps=round(min(setup)+300,5),
                common_tns_ps=round(sum(min(0,x+300) for x in setup),5),
                hold_ps=min(hold),hold_fail=sum(x<0 for x in hold),
                worst_input=min(t,key=lambda i:t[i]['max']))

if __name__=='__main__':
    d=Path(sys.argv[1])
    p,v=topology(d)
    print(len(p),sum(len(a)-1 for a in v.values()))
    for c in ('TT','FF','SS'):
        if (d/'before/sta'/(c+'.ok')).exists():
            t,r,_=timing(d/'before/sta',c,p)
            print(c,summarize(t),r)
