"""Screen same-size delay cells at the eight existing SRAM write-address hold buffers."""
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json
import re
import sys


def shapes(path, name):
    # The selected masters use rectangular LEF PORT geometry.
    body = path.read_text().split('MACRO '+name+'\n',1)[1].split('END '+name+'\n',1)[0]
    dims = re.search(r'SIZE (\S+) BY (\S+) ;',body).groups()
    assert [Decimal(v)*1000 for v in dims]==[270,270]
    ports={}
    for pin in ['A','Y','VDD','VSS']:
        port = body.split('PIN '+pin+'\n',1)[1].split('END '+pin+'\n',1)[0]
        assert re.findall(r'LAYER (\S+) ;',port)==['M1']
        assert 'POLYGON' not in port
        ports[pin]=[tuple(int(Decimal(c)*1000) for c in rect.split()) for rect in re.findall(r'RECT ([\d.\s-]+) ;',port)]
        assert ports[pin]
    return ports


def subset(rect, boxes):
    x,y=rect
    return any(x0<=x-9 and y0<=y-9 and x1>=x+9 and y1>=y+9 for x0,y0,x1,y1 in boxes)


def main(src, lef, dest):
    old, new='BUFx2_ASAP7_75t_R','HB2xp67_ASAP7_75t_R'
    before, after=shapes(lef,old),shapes(lef,new)
    for p in ('VDD','VSS'):
        assert before[p]==after[p]
    with src.open('rb') as f:
        placed={}
        for row in f:
            if row.startswith(b'END COMPONENTS'):
                break
            if not row.startswith(b'    - hold'):
                continue
            m=re.search(rb'^    - (hold\d+) (\S+).*?\( (\d+) (\d+) \) (\w+) ;',row)
            assert m
            name, master, x, y, orientation=m.groups()
            placed[name.decode()] = (master.decode(),int(x),int(y),orientation.decode())
        for row in f:
            if row.startswith(b'NETS '):
                break
        by_bit,via12={},{}
        for row in f:
            if row.startswith(b'END NETS'):
                break
            if b'( hold' not in row:
                continue
            head=row.decode().replace('\\','')
            pins=re.findall(r'\( (hold\d+) ([AY]) \)',head)
            if not pins:
                continue
            bit=re.search(r'\( u_wr.u_fw.fr_waddr\[(\d+)\]\$_DFFE_PN0P_ QN \)',head)
            if bit:
                assert len(pins)==1 and pins[0][1]=='A'
                by_bit[int(bit[1])]=pins[0][0]
            lines=bytearray(row)
            while not lines.rstrip().endswith(b';'):
                lines.extend(next(f))
            for k in pins:
                assert k not in via12
                via12[k]=dict(net=head.split()[1],centers=[tuple(map(int,p)) for p in re.findall(rb'\bM1 \( (\d+) (\d+) \) VIA12',lines)])
    assert set(by_bit)==set(range(8))
    rows=[]
    for i,name in sorted(by_bit.items()):
        master,x,y,ori=placed[name]
        assert ori in ('N','FS') and master==old, (i,name,placed[name])
        rec=dict(bit=i,inst=name,at_nm=[x,y],orientation=ori,pins={})
        for p in ['A','Y']:
            data = via12[name,p]
            local=[(a-x, b-y if ori=='N' else 270-b+y) for a,b in data['centers'] if 0<a-x<270 and 0<b-y<270]
            assert local, (name,p,x,y,data)
            rec['pins'][p]=dict(net=data['net'],via12_local_nm=local,
                full_18nm_box_in_original=all(subset(t,before[p]) for t in local),
                full_18nm_box_in_candidate=all(subset(t,after[p]) for t in local),
                other_pin_contact=any(subset(t,after['Y' if p=='A' else 'A']) for t in local))
        rec['eligible']=all(d['full_18nm_box_in_candidate'] and d['full_18nm_box_in_original'] and
                            not d['other_pin_contact'] for d in rec['pins'].values())
        rows.append(rec)
    with src.open('rb') as f:
        import hashlib
        digest=hashlib.file_digest(f,'sha256').hexdigest()
    record=dict(def_sha256=digest, lef_sha256=sha256(lef.read_bytes()).hexdigest(), source_master=old,
                trial_master=new, supply_pins_equal=True, sites=rows, approved=False,
                scope='Geometric pre-screen of A and Y access. Encloses a full 18 nm square in one LEF pin rectangle. No changes to the selected trial.')
    dest.write_text(json.dumps(record,indent=2)+'\n')
    print('CONTACTS',[(r['bit'],r['inst'],r['eligible']) for r in rows])


if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
