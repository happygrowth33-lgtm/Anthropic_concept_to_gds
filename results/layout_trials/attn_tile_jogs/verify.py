"""Prove the DEF delta is limited to the planned paths, down to the via sequence."""
from collections import Counter
import csv
import hashlib
from pathlib import Path
import json,re,sys

def read_def(path):
    raw=path.read_text()
    head,net,tail=re.split(r'^NETS \d+ ;\n|^END NETS\n',raw,flags=re.M)
    sep=[p.strip() for p in net.split(';') if p.strip()]
    pairs={p.split()[1].replace('\\',''):p for p in sep}
    assert len(sep)==len(pairs)==39658
    return head,tail,pairs


def check(folder):
    assert (folder/'repair.def').read_bytes()==(folder/'reopened.def').read_bytes()
    h,t,base=read_def(folder/'base.def')
    new_h,new_t,new=read_def(folder/'repair.def')
    assert h==new_h and t==new_t and base.keys()==new.keys()
    with (folder/'geometry.tsv').open() as f:
        terminals={r['net'].replace('\\',''):r for r in csv.DictReader(f,delimiter='\t')}
    assert len(terminals)==34987
    plan={}
    for line in (folder/'plan.txt').read_text().splitlines():
        key,*args=line.split()
        assert key not in plan
        plan[key]=list(map(int,args))
    diff={k for k,v in base.items() if new[k]!=v}
    assert diff==plan.keys() and len(diff)==1264
    bands=Counter()
    original_wire=0
    repaired_wire=0
    for key in diff:
        ax,ay,bx,by,lo,p,hi=plan[key]
        old_header,old=base[key].split('+ ROUTED')
        new_header,actual=new[key].split('+ ROUTED')
        assert old_header==new_header
        r=terminals[key]
        assert [ax,ay,bx,by]==[int(r[k]) for k in ['ax','ay','bx','by']]
        assert r['layer_a']==r['layer_b']=='M5' and abs(ax-bx)==48
        y=int(r['upper_edge_a'])
        assert y+300<=lo<hi<=int(r['lower_edge_b'])-300
        assert hi-lo in (128,832) and p%64==lo%64==hi%64==16
        bands[y]+=1
        expected=f'M5 ( {ax} {ay} ) ( * {lo} ) VIA56 ( {p} * ) VIA67 ( * {hi} ) VIA67 ( {bx} * ) VIA56 ( * {by} )'
        assert ' '.join(actual.split())==expected,(key,actual)
        assert old.count('VIA56')==2 and old.count('NEW M6')==2 and old.count('VIA67')==0
        # Every original jog carried a further 32 nm open-ended stub.
        m=re.search(r'NEW M6 \( (-?\d+) (\d+) \) \( (-?\d+) \* \)',old)
        assert m and int(m[1])==bx and abs(bx-int(m[3]))==32
        original_wire+=by-ay+abs(ax-bx)+32
        repaired_wire+=by-ay+abs(ax-p)+abs(bx-p)
    assert len(bands)==3
    summary=dict(all_DEF_nets=len(base),internal_pairs=len(terminals),unchanged_nets=len(base)-len(diff),changes=len(diff),
                 changed_by_band_nm=dict(sorted(bands.items())),DEF_prefix_identical=True,
                 DEF_suffix_identical=True,changed_route_headers_identical=True,reopened_def_byte_identical=True,
                 changed_paths_before_nm=original_wire,changed_paths_after_nm=repaired_wire,
                 centerline_delta_nm=repaired_wire-original_wire,V6_extra=2*len(diff),
                 generated_by='OpenROAD write_def',sha256={file:hashlib.sha256((folder/file).read_bytes()).hexdigest()
                     for file in ['base.def','repair.def','repair.odb','geometry.tsv','terminals.tsv','plan.txt']})
    (folder/'def_check.json').write_text(json.dumps(summary,indent=2)+'\n')
    print('TILE_DEF_VERIFIED',len(base),len(diff),repaired_wire-original_wire)

if __name__=='__main__':
    check(Path(sys.argv[1]))
