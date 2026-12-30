"""Possibilities for retaining the M1 contacts when strengthening the setup path to the clock gate."""
import collections
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import sys


def file_sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def nm(value):
    n=Decimal(value)*1000
    assert n==int(n)
    return int(n)


def main(report,stream,library,output):
    path,=[x for x in report.read_text().split('Startpoint: ')[1:] if x.startswith('u_wr.u_pln.we_valid') and 'Endpoint: splitgate__115027__33736' in x]
    path=path.split('u_wr.u_pln.we_valid$_DFFE_PN0P_/QN ')[1].split('data arrival time')[0]
    chain=[(inst, master,float(t)) for t,inst,master in re.findall(r'^\s+([\d.]+)\s+[\d.]+ [\^v] (\S+)/Y \((BUFx\w+)\)',path,re.M)]
    assert len(chain)==13
    names={inst for inst,master,t in chain}
    dims={}
    cells={}
    for macro in library.read_text().split('\nMACRO ')[1:]:
        name=macro.split('\n',1)[0].strip()
        body=macro.split('END '+name+'\n',1)[0]
        w,h=re.search(r'SIZE (\S+) BY (\S+) ;',body).groups()
        dims[name]=(nm(w),nm(h))
        if not name.startswith('BUFx'):
            continue
        cells[name]={}
        for pin in ['A','Y']:
            p=body.split('PIN '+pin+'\n',1)[1].split('END '+pin+'\n',1)[0]
            assert re.findall(r'LAYER (\S+) ;',p)==['M1'] and 'POLYGON' not in p
            cells[name][pin]=[tuple(map(nm,box.split())) for box in re.findall(r'RECT ([-\d.\s]+) ;',p)]
    rows=collections.defaultdict(list)
    drivers={}
    contacts={}
    with stream.open('rb') as f:
        for line in f:
            if line.startswith(b'COMPONENTS '):
                break
        for line in f:
            if line.startswith(b'END COMPONENTS'):
                break
            key,master=line.split()[1:3]
            key,master=key.decode(),master.decode()
            if master.startswith('ram2p_'):
                continue
            x,y,_,ori,_=line.split()[-5:]
            x,y,ori=int(x),int(y),ori.decode()
            width,height=dims[master]
            assert height==270
            rows[y].append((x,x+width,key))
            if key in names:
                assert ori in ('N','FS')
                drivers[key]=(master,x,y,ori)
        for line in f:
            if line.startswith(b'NETS '):
                break
        probe=re.compile(rb'\( ('+b'|'.join(x.encode() for x in sorted(names))+rb') ([AY]) \)')
        for line in f:
            if line.startswith(b'END NETS'):
                break
            if not line.startswith(b'    - '):
                continue
            matches=probe.findall(line)
            if not matches:
                continue
            body=bytearray(line)
            while not body.rstrip().endswith(b';'):
                body.extend(next(f))
            points=[tuple(map(int,xy)) for xy in re.findall(rb'\bM1 \( (\d+) (\d+) \) VIA12',body)]
            for key,pin in matches:
                name=key.decode()
                master,x,y,ori=drivers[name]
                local=[(u,v-y if ori=='N' else 270-v+y) for u,v in points if x<u<x+dims[master][0] and y<v<y+270]
                assert local,(name,pin)
                contacts[name,pin.decode()]=local
    result=[]
    for name,master,delay in chain:
        cell,x,y,ori=drivers[name]
        assert master==cell
        width,height=dims[cell]
        left=max(b for a,b,k in rows[y] if b<=x)
        right=min(a for a,b,k in rows[y] if a>=x+width)
        observed={pin:contacts[name,pin] for pin in ['A','Y']}
        def supports(pos,c):
            for pin,coords in observed.items():
                for px,py in coords:
                    if not any(a<=px-pos-9 and b<=py-9 and u>=px-pos+9 and v>=py+9 for a,b,u,v in cells[c][pin]):
                        return False
            return True
        # The via centre may fall at a pin boundary. Track the complete old
        # contact area as well as the stricter single-rectangle enclosure.
        def overlap(pos, c, pin, px, py):
            return {(u,v) for a,b,r,t in cells[c][pin]
                    for u in range(max(px-9,a+pos),min(px+9,r+pos))
                    for v in range(max(py-9,b),min(py+9,t))}
        old_contacts={(p,u,v):overlap(x,cell,p,u,v)
                      for p,coords in observed.items() for u,v in coords}
        assert all(old_contacts.values()), (name,old_contacts)
        def preserves(pos, c):
            for (pin,px,py),points in old_contacts.items():
                if not points.issubset(overlap(pos,c,pin,px,py)):
                    return False
                if overlap(pos,c,('A' if pin=='Y' else 'Y'),px,py):
                    return False
            return True
        candidates=[]
        for alt in sorted(cells):
            w,h=dims[alt]
            if w==width or w>right-left:
                continue
            for shift in range(min(width-w,0),max(width-w,0)+1,54):
                if x+shift<left or x+shift+w>right or not preserves(x+shift,alt):
                    continue
                candidates.append(dict(cell=alt,shift_nm=shift,full_single_box=supports(x+shift,alt),delta_width_nm=w-width))
        result.append(dict(inst=name,master=cell,xy_nm=[x,y],orientation=ori,stage_ps=delay,free_left_nm=x-left,
                           free_right_nm=right-x-width,via12_nm_x_absolute_y_in_cell=observed,baseline_contact_area_nm2=[len(v) for v in old_contacts.values()],baseline_box_support=supports(x,cell),wider=[c for c in candidates if c["delta_width_nm"]>0],narrower=[c for c in candidates if c["delta_width_nm"]<0]))
    output.write_text(json.dumps(dict(report_sha256=file_sha(report),def_sha256=file_sha(stream),lef_sha256=file_sha(library),
        stages=result,scope='Static adjacent-site and 18 nm M1 access screen. Requires a superset of every original contact and excludes overlap with the opposite pin. Requires placement, routing, timing and full geometry verification.',approved=False),indent=2)+'\n')
    print('SETUP',[(r['inst'],r['free_left_nm'],r['free_right_nm'],len(r['wider'])) for r in result])


if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
