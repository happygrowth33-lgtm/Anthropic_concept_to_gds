"""Reverse exactly the two clock buffers and four drive changes in the saved netlist."""
from pathlib import Path
from collections import Counter
import sys,json,hashlib
base,mid,q=map(Path,sys.argv[1:])
spec=json.loads((q/'delta.json').read_text())
assert spec['source']==hashlib.file_digest((base/'short.odb').open('rb'),'sha256').hexdigest()
for s in (spec,json.loads((mid/'delta.json').read_text())):assert not any(r['new_overfull'] for r in s['cost'].values())
assert 'BUS_REOPENED' in (q/'eco_reopen.log').read_text()
assert 'BUS_DPL_OK' in (q/'leaf_full.log').read_text()
assert 'EST-0026' not in (q/'TT.ram.log').read_text() and 'RAM_TOTAL 31 0 ' in (q/'TT.ram.log').read_text()
assert (mid/'resize.txt').read_text().strip()=='1 2 7 6'
before=(base/'after.v').read_text();v=(q/'after.v').read_text()
def replace(s,a,b):
    assert s.count(a)==1,a
    return s.replace(a,b)
def cellmap(folder):
    return {r[0]:r[1:] for line in (folder/'after-cells.tsv').read_text().splitlines() if (r:=line.split('\t'))}
was=cellmap(base);now=cellmap(q)
assert len(was)==64978 and len(now)==64980
for i in [1,2,7,6]:
    name=f'clkbuf_leaf_{i}_clk'
    v=replace(v,f' BUFx24_ASAP7_75t_R {name} (',f' BUFx16f_ASAP7_75t_R {name} (')
    assert now[name][0]=='BUFx24_ASAP7_75t_R' and was[name][0]=='BUFx16f_ASAP7_75t_R'
    now[name][0]=was[name][0]
    if i==1:
        assert now[name][2]=='139914' and was[name][2]=='139752'
        now[name][2]=was[name][2]
for lead,tail,endpoint,name,model,x,y,o,*_ in spec['changes']:
    assert now.pop(name)==[model,o,str(x),str(y),'VDD=VDD,VSS=VSS']
    v=replace(v,f' wire {tail};\n','')
    v=replace(v,f' {model} {name} (.A({lead}),\n    .VDD(VDD),\n    .VSS(VSS),\n    .Y({tail}));\n','')
    inst='\\'+endpoint.replace('\\','')
    v=replace(v,f' {inst}  (.clk({tail}),',f' {inst}  (.clk({lead}),')
assert now==was and v==before
assert Counter((q/'reopened.tsv').read_text().splitlines())==Counter((q/'combined.tsv').read_text().splitlines())
for f in ['links.tsv','paths.tsv']:assert (base/f).read_bytes()==(q/f).read_bytes()
print('VERIFIED_LEAFS 64980 4 1 2')
