"""Instantiate the same physical ECO recipe with an explicit, per-cell allowlist."""
from pathlib import Path
import json,re,sys
from collections import Counter
from refine import identity

def prepare(d,libs):
    plan=json.loads((d/'delta.json').read_text())
    rows=(d/'models.tsv').read_text().splitlines()
    cells=dict(row.split('\t') for row in rows)
    assert len(cells)==len(rows)==plan['removed']
    assert Counter(cells.values())==plan['identities']
    assert identity(libs,set(cells.values()))==plan['models']
    assert all(re.fullmatch(r'(?:hold|wire)\d+',name) for name in cells)
    assert Counter(n for x in plan['cuts'] for n in x['removed_buffers'])==Counter(cells.keys())
    source=Path(__file__).with_name('bypass.tcl').read_text()
    guard=next(line for line in source.splitlines() if 'not a hold buffer' in line)
    assert 'BUFx2_ASAP7_75t_R' in guard and source.count(guard)==1
    # The existing single-sink, signal-net, exact pin, guide and placement tests remain.
    new='''        if {[$cell isFixed] || ![dict exists $approved $inst] || [[$cell getMaster] getName] ne [dict get $approved $inst]} {error "unexpected cell $inst"}
        dict unset approved $inst'''
    approvals='set approved [dict create]\n'+''.join(f'dict set approved {name} {model}\n' for name,model in sorted(cells.items()))
    code=approvals+source.replace(guard,new).replace('puts "BUS_ECO','if {[dict size $approved]} {error "omitted buffer"}\nputs "BUS_ECO')
    (d/'apply_approved.tcl').write_text(code)

if __name__=='__main__':prepare(*map(Path,sys.argv[1:]))
