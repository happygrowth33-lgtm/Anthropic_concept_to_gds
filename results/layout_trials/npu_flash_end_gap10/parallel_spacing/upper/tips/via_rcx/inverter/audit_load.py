"""Trace changed SS transition checks through the gate netlist and the placement."""
from pathlib import Path
import csv
import re
import gzip
import json
import sys
from collections import Counter
from choose import components,digest
if not __debug__:raise RuntimeError('Enable checks')
here=Path(__file__).resolve().parent


def measure(nldm):
    table={}
    for corner in ('TT','SS','FF'):
        lib=nldm/('asap7sc7p5t_INVBUF_RVT_'+corner+'_nldm_220122.lib.gz')
        with gzip.open(lib,'rt') as f:
            s=f.read()
        assert re.search(r'capacitive_load_unit\s*\(\s*1\s*,\s*f[Ff]\s*\)',s,re.I)
        combo=[]
        for v in (1,2):
            [entry]=re.findall(r'^  cell \(INVx'+str(v)+r'_ASAP7_75t_R\) \{\n(.*?)^  \}',s,re.M|re.S)
            [pin]=re.findall(r'^    pin \(A\) \{\n(.*?)^    \}',entry,re.M|re.S)
            [cap]=re.findall(r'^      capacitance : (\S+);',pin,re.M)
            combo.append(float(cap))
        table[corner]=dict(x1_fF=combo[0],x2_fF=combo[1],extra_fF=round(combo[1]-combo[0],7),
                           factor=round(combo[1]/combo[0],4),library_sha256=digest(lib))
    return table


def assess(nldm,lef,db,pins,where):
    with (here/'measured/sites.csv').open() as f:
        sites={r['instance']:r['net'] for r in csv.DictReader(f)}
    checked=json.loads((here/'measured/verified.json').read_text())
    assert digest(db/'6_final.v')==checked['edits']['v']['sha256']
    assert digest(db/'6_final.def')==checked['edits']['def']['sha256']
    g=(db/'6_final.v').read_text()
    regs={net.strip():name.lstrip('\\') for name,net in re.findall(
        r' DFFHQNx1_ASAP7_75t_R (\S+)  \(\.CLK\([^)]+\),\n    \.D\([^)]+\),\n    \.QN\(([^)]+)\)\);',g)}
    inv={name:(net,output) for name,net,output in re.findall(
        r' INVx2_ASAP7_75t_R (\S+) \(\.A\((\S+?)\),\n    \.Y\((l_d\[\d+\])\)\);',g) if name in sites}
    assert {k:v[1] for k,v in inv.items()}==sites and len(inv)==129
    with pins.open() as f:
        values={p['pin']:p for p in csv.DictReader(f)}
    new={k for k,row in values.items() if row['status']=='added'}
    assert {k for k,row in values.items() if row['status']=='cleared'}=={k+'/Y' for k in inv}
    dff={regs[net] for net,_ in inv.values() if net in regs}
    loc={nm.replace('\\',''):(x,y,o) for nm,c,x,y,o in components(db/'6_final.def')
            if c=='DFFHQNx1_ASAP7_75t_R' and nm.replace('\\','') in dff}
    assert loc.keys()==dff
    lib=lef.read_text()
    data={}
    for v in (1,2):
        [body]=re.findall(r'^MACRO DFFHQNx'+str(v)+r'_ASAP7_75t_R\n(.*?)^END DFFHQNx',lib,re.S|re.M)
        [size]=re.findall(r'SIZE ([\d.]+) BY 0.27 ;',body)
        terms=dict(re.findall(r'^  PIN (\w+)\n(.*?)^  END \1$',body,re.M|re.S))
        data[v]=(round(float(size)*1000),terms)
    assert data[2][0]-data[1][0]==54
    for port in ('CLK','D'):assert data[1][1][port]==data[2][1][port]
    assert data[1][1]['QN']!=data[2][1]['QN']
    edges={(x+data[1][0],y):key for key,(x,y,o) in loc.items()}
    other={edges[x,y]:cell for nm,cell,x,y,o in components(db/'6_final.def') if (x,y) in edges}
    rows=[];linked=set();kind=Counter();mean=[]
    for k,(net,y) in sorted(inv.items()):
        r=regs.get(net,'')
        associated=[k+'/A']+([r+'/QN'] if r else [])
        affected=[p for p in associated if p in new]
        for p in associated:
            if p in values and values[p]['status']=='remained':
                mean.append(float(values[p]['change_if_both_ps']))
        if not affected:continue
        assert r and len(affected)==1
        target=affected[0]
        linked.add(target)
        cand=other.get(r,'unplaced gap')
        kind['free_filler' if cand.startswith('FILLER') else 'decap' if cand.startswith('DECAP') else 'other']+=1
        p=values[target];x,yy,o=loc[r]
        rows.append([y,k,net,r,target,p['after_if_over_ps'],p['limit_ps'],values[k+'/Y']['before_if_over_ps'],
                     x,yy,o,cand])
    assert linked==new
    summary=dict(capacitance=measure(nldm),direct_registers=len(loc),other_inputs=len(inv)-len(loc),
                 added=len(new),added_inv_inputs=sum(p.endswith('/A') for p in linked),
                 added_register_outputs=sum(p.endswith('/QN') for p in linked),
                 max_added_ps=max(float(r[5]) for r in rows),min_added_ps=min(float(r[5]) for r in rows),
                 changed_persistent=len(mean),min_change_ps=min(mean),max_change_ps=max(mean),
                 added_neighbors=kind,qn_pad_identical=False,dff_increase_nm=54)
    (where/'load.json').write_text(json.dumps(summary,indent=2)+'\n')
    with (where/'added.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(('net inverter source_net register new_pin slew_after_ps limit_ps old_output_ps '
                    'reg_x_nm reg_y_nm orient right_cell').split())
        w.writerows(rows)
    print({k:v for k,v in summary.items() if k!='capacitance'})


if __name__=='__main__':assess(*map(Path,sys.argv[1:]))
