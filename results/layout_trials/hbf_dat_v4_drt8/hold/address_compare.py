"""Match distinct negative internal endpoint pins across the three FF runs."""
from pathlib import Path
import json,sys,hashlib
from collections import Counter


def compare(root):
    hold=root/'hold/measured'
    paths=[root/'stream/measured/signoff-FF.json',hold/'hold-check-FF.json',hold/'address-check-FF.json']
    rows=[json.loads(p.read_text()) for p in paths]
    assert all(r['corner']=='FF' and not r['approved'] for r in rows)
    keys=('changed.odb','measured.spef','signoff.tcl','constraint.sdc','hbf_dat.sdc','busy.tcl')
    for k in keys:
        assert len({r['sha256'][k] for r in rows})==1
    assert all(r['sram_libraries']==rows[0]['sram_libraries'] for r in rows)
    results=[]
    for entry in rows:
        data=entry['example_failing_paths']
        assert 0<len(data)<100 and all(p['delay']=='min' and p['pin'] for p in data)
        by_pin={p['pin']:p['slack_ps'] for p in data}
        assert len(by_pin)==len(data)
        results.append(by_pin)
    base,first,batch=results
    assert len(base)==len(first)==37 and batch.keys()<base.keys()==first.keys() and len(batch)==31
    assert len(rows[2]['changed_buffers'])==7
    changed=[k for k in base if k not in batch or first[k]!=batch[k]]
    cleared=[k for k in first if k not in batch]
    assert len(cleared)==6 and len(changed)==7 and min(batch.values())==-8.5220
    old,new=(k for k in sorted(set(base)) if k.endswith(('waddr[0]','waddr[6]')) and 'u_flist' in k)
    assert base[old]==-13.2139 and first[old]==-.4041 and first[new]==-10.4781 and batch[new]==-2.0181
    counts=Counter(k.split('[')[0].split('.')[1] for k in batch)
    assert counts=={'u_there':25,'u_flist':4,'u_info':2}
    report=dict(approved=False,scope='FF 1000 ps. Same RC and project timing. One negative path per pin, limit 100. A missing negative path gives no exact positive margin.',
                inputs={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
                trials=['routed','Hold1','Hold1 plus seven address cells'],worst_ps=[min(d.values()) for d in results],
                negative_pins=[len(d) for d in results],remaining=counts,cleared=cleared,
                new_negative_pins=sorted(set(batch)-set(first)),
                table={k:[d.get(k) for d in results] for k in sorted(base)})
    (hold/'address-comparison.json').write_text(json.dumps(report,indent=2)+'\n')
    print(report['negative_pins'],report['worst_ps'],counts)


if __name__=='__main__':
    compare(Path(sys.argv[1]))
