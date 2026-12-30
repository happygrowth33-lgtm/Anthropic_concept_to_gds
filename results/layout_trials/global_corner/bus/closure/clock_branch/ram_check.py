"""Validate leaf substitutions and strict equality of every other cell, signal and supply."""
from pathlib import Path
from collections import Counter
import sys,json,hashlib
base,q=map(Path,sys.argv[1:])
spec=json.loads((q/'delta.json').read_text())
assert spec['source']==hashlib.file_digest((base/'short.odb').open('rb'),'sha256').hexdigest()
assert all(not v['new_overfull'] for v in spec['cost'].values())
ids=(q/'resize.txt').read_text().strip().split()
assert ids==spec['resize'] and len(ids)==len(set(ids))
assert 'BUS_REOPENED' in (q/'eco_reopen.log').read_text()
assert 'BUS_DPL_OK' in (q/'ram_full.log').read_text()
source='BUFx16f_ASAP7_75t_R'
target='BUFx24_ASAP7_75t_R'
for f in ('after.v','after-cells.tsv'):
    t=(base/f).read_text()
    for i in ids:
        assert i in '12367'
        name=f'clkbuf_leaf_{i}_clk'
        part=f'{source} {name} (' if f=='after.v' else f'{name}\t{source}\t'
        assert t.count(part)==1,part
        t=t.replace(part,part.replace(source,target))
    assert t==(q/f).read_text(),f
assert Counter((q/'reopened.tsv').read_text().splitlines())==Counter((q/'trial.tsv').read_text().splitlines())
for f in ['links.tsv','paths.tsv']:assert (base/f).read_bytes()==(q/f).read_bytes()
print('VERIFIED_SRAM_CLOCKS 64978',len(ids),len(spec['changes']))
