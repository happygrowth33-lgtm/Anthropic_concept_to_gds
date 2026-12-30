"""Recheck the captured physical experiment using only the Python standard library."""
from pathlib import Path
import csv, json, hashlib
from bisect import bisect_left

def check(root):
    def get(rel):return json.loads((root/rel).read_text())
    def lines(rel):return (root/rel).read_text().splitlines()
    samples={p:get(f'm4_{p}.json') for p in ('pins','pdn','guarded')}
    drc={p:get(f'drc_{p}.json') for p in samples}
    assert len(set(x['gds_sha256'] for x in samples.values()))==3
    assert all(x['rules_checked']==266 and x['windows']==8 for x in drc.values())
    assert [x['violations'] for x in drc.values()]==[0,516,0]
    assert [x['conservative_parent_conflicts'] for x in samples.values()]==[0,276,0]
    assert samples['guarded']['parent_included'] and samples['guarded']['parent_components']==887
    assert samples['guarded']['parent_overlap_shapes']==samples['guarded']['parent_spacing_markers']==0
    assert samples['guarded']['min_pitch']==144
    checks=get('guarded/reopened.json')
    pins={}
    for b in ('hbf_dat','hbf_rd_core'):
        legal=set(map(int,lines('scan/'+b+'/free_nm.txt')))
        rows=[s.split('\t') for s in lines('guarded/'+b+'/pins.tsv')]
        assert len(rows)==1425
        assert all(int(new) in legal and int(old) in legal for n,old,new in rows)
        assert all(int(a[2])+144<=int(b_[2]) for a,b_ in zip(rows,rows[1:]))
        pins[b]={n:int(new)+129600 for n,old,new in rows}
        m=checks[b]
        assert m['changed']==sum(was!=now for n,was,now in rows)
        assert m['changed_other_pins']==m['changed_supplies']==m['odb_lef_differences']==0
        assert m['unchanged']+m['changed']==m['terminals']
    assert len(pins['hbf_dat'])==1425 and pins['hbf_dat']==pins['hbf_rd_core']
    pads=list(csv.DictReader(lines('parent_m4.tsv'),delimiter='\t'))
    ys=sorted(set(int(p['y1'])+12 for p in pads))
    assert len(pads)==2661 and len(ys)==887
    assert all(int(p['y2'])-int(p['y1'])==24 and 431052<int(p['x1'])<int(p['x2'])<432948 for p in pads)
    for phase,count in [('routes.tsv',276),('guarded/routes.tsv',0)]:
        table=list(csv.DictReader(lines(phase),delimiter='\t'))
        assert len({r['net'] for r in table})==len(table)==1425
        assert all((int(t['left_edge_nm']),int(t['right_edge_nm']))==(431052,432948) for t in table)
        ys_wire={t['pin']:int(t['y_nm']) for t in table}
        assert len(ys_wire)==1425
        assert sum(bisect_left(ys,y-47)<bisect_left(ys,y+48) for y in ys_wire.values())==count
        if not count:assert ys_wire==pins['hbf_dat']
    if (root/'hbf_facing_guarded.gds').is_file():
        assert hashlib.sha256((root/'hbf_facing_guarded.gds').read_bytes()).hexdigest()==samples['guarded']['gds_sha256']
    assert sum(checks[b]['terminals'] for b in pins)==11252
    q=get('timing/ready.json')
    assert abs(q['corner']['TT']['no_wire_slack_ps']-q['parent_initial_slack_ps'])<0.01
    print('Verified 1425 M4 pairs, 887 parent pads, 276 -> 0 conflicts, 516 -> 0 markers')

if __name__=='__main__':
    check(Path(__file__).resolve().parent/'measured')
