"""Check the typical parent-flow abstracts separately from the three STA corner views."""
from pathlib import Path
import json
import hashlib
import re
import sys
import gzip


def sha(f):
    with f.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def check(abstract,run,log,name):
    src=run/'results/asap7'/name/'base'
    dest=Path(__file__).resolve().parent.parent
    save=dest/('npu_rd_lane_timing/measured/spacing' if name=='npu_rd_lane' else 'weight_stage_ctl_repair/measured/ten')
    assert (save/'decision.txt').read_text().strip() in Path('flow/plan/judged.md').read_text()
    assert sha(abstract/(name+'.lef'))==sha(src/(name+'.lef'))==sha(Path('gds/views')/name/(name+'.lef'))
    lef=(abstract/(name+'.lef')).read_text()
    pins=dict(re.findall(r'^  PIN (\S+)\s+DIRECTION (\w+) ;',lef,re.M))
    assert len(pins)==(1511 if name=='npu_rd_lane' else 310)
    path=abstract/(name+'_typ.lib')
    raw=path.read_text()
    assert raw.startswith('library ('+name+') {') and 'cell ("'+name+'") {' in raw
    assert re.search(r'time_unit\s*:\s*"1ps"',raw)
    directions=dict(re.findall(r'^\s*pin\("([^"]+)"\) \{\s+direction : (\w+);',raw,re.M))
    assert directions=={n:'input' if n in ('VDD','VSS') else v.lower() for n,v in pins.items()}
    buses=set(re.findall(r'^\s*bus\("([^"]+)"\) \{',raw,re.M))
    assert buses=={p.split('[')[0] for p in pins if '[' in p}
    coverage=log.read_text()
    assert 'LIB_READ_OK' in coverage and '[ERROR' not in coverage
    names=re.findall(r'^PIN (.+)$',coverage,re.M)
    assert len(names)==len(set(names)) and set(names)==set(pins)|buses
    arcs=len(re.findall(r'^\s*timing\(\)',raw,re.M))
    assert arcs>0 and set(re.findall(r'^\s*related_pin : "([^"]+)";',raw,re.M))<=pins.keys()
    tt=run/'views'/(name+'_TT.lib')
    assert directions==dict(re.findall(r'^\s*pin\("([^"]+)"\) \{\s+direction : (\w+);',tt.read_text(),re.M))
    record=dict(run=run.name,scope='ORFS generate_abstract output for the parent flow. Per-corner STA uses the separately exported TT, SS and FF models.',
                lef_sha256=sha(src/(name+'.lef')),odb_sha256=sha(src/'6_final.odb'),spef_sha256=sha(src/'6_final.spef'),
                typ_sha256=sha(path),tt_sha256=sha(tt),signal_pins=len(pins)-2,supply_pins=2,bus_groups=len(buses),timing_groups=arcs)
    (save/'parent_model.json').write_text(json.dumps(record,indent=2)+'\n')
    (save/'parent_model.log.gz').write_bytes(gzip.compress(coverage.encode(),mtime=0))
    print(name,len(pins)-2,len(buses),arcs,sha(path)[:16])


if __name__=='__main__':
    check(*map(Path,sys.argv[1:4]),sys.argv[4])
