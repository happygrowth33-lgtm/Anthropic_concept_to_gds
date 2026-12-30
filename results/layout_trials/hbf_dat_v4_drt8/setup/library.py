"""Rank pin-compatible changes using TT fall-delay tables with extracted wire capacitance as a load proxy."""
import gzip
import hashlib
import json
import mmap
from pathlib import Path
import re
import sys


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def matrices(lib):
    out={}
    for item in gzip.decompress(lib.read_bytes()).decode().split('\n  cell (')[1:]:
        cell=item.split(')',1)[0]
        if not cell.startswith('BUFx'):
            continue
        t=item.split('cell_fall (')[1].split('}',1)[0]
        arrays=[tuple(map(float,x.split(','))) for x in re.findall(r'"([-\d., ]+)"',t)]
        assert len(arrays)==9 and all(len(a)==7 for a in arrays)
        out[cell]=arrays
    return out


def wire_ids(design,names):
    result={}
    with design.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as data:
        start=data.find(b'\nNETS ')
        assert start>0
        for name in names:
            pin=('( '+name+' Y )').encode()
            i=data.find(pin,start)
            assert i>=0 and data.find(pin,i+len(pin))<0
            row=data.rfind(b'\n    - ',start,i)
            result[name]=data[row+7:row+180].split()[0]
    return result


def caps(spef,signals):
    values={}
    with spef.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as data:
        end=data.find(b'*D_NET ')
        assert end>0 and b'*C_UNIT 1 PF' in data[:1000]
        lookup={name:num for num,name in re.findall(rb'^\*(\d+) (\S+)$',data[:end],re.M)}
        for instance,name in signals.items():
            key=b'*D_NET *'+lookup[name]+b' '
            i=data.find(key,end)
            assert i>=0,name
            values[instance]=round(1000*float(data[i:i+100].split()[2]),7)
    return values


def delay(matrix,load,transition):
    x,y,*values=matrix
    assert transition in x
    if load<y[0] or load>y[-1]:
        return None
    j=next(j for j in range(1,len(y)) if y[j]>=load)
    data=values[x.index(transition)]
    return data[j-1]+(data[j]-data[j-1])*(load-y[j-1])/(y[j]-y[j-1])


def main(root,design,lib,spef):
    directory=root/'setup/measured'
    source=json.loads((directory/'sites.json').read_text())
    timing=json.loads((root/'measured/seventh-tt.json').read_text())
    assert digest(design)==source['def_sha256'] and digest(spef)==timing['files']['measured.spef']
    cells=matrices(lib)
    signals=wire_ids(design,[s['inst'] for s in source['stages']])
    values=caps(spef,signals)
    checked=[]
    for s in source['stages']:
        name=s['inst']
        alternatives=[]
        for c in s['narrower']+s['wider']:
            delta={}
            for slew in (10,20,40,80):
                orig=delay(cells[s['master']],values[name],slew)
                alt=delay(cells[c['cell']],values[name],slew)
                if orig is not None and alt is not None:
                    delta[slew]=round(alt-orig,5)
            alternatives.append(dict(cell=c['cell'],shift_nm=c['shift_nm'],delta_ps=delta))
        checked.append(dict(inst=name,net=signals[name].decode(),original=s['master'],wire_ff=values[name],alternatives=alternatives))
    report=dict(library=lib.name,sha256=digest(lib),period_ps=1000,corner='TT',approved=False,stages=checked,
        scope='Screen only. TT falling output table interpolated at the D_NET total wire capacitance with input transitions of 10, 20, 40 and 80 ps. No extrapolation. Receiver pin loads, distributed RC, input capacitance and downstream slew changes are excluded. Not a path slack calculation.')
    (directory/'library.json').write_text(json.dumps(report,indent=2)+'\n')
    for s in checked:
        eligible=[a for a in s['alternatives'] if a['delta_ps'] and max(a['delta_ps'].values())<0]
        if eligible:
            print(s['inst'],s['wire_ff'],[(a['cell'].split('_')[0],a['delta_ps'][20]) for a in eligible])


if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
