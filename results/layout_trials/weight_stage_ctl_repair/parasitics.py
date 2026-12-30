"""Confirm physical changes in the extracted network, including every original sink."""
from pathlib import Path
import csv
import json
import re
import sys

root = Path(__file__).resolve().parent
out = root/'measured'


def read_spef(path, wanted, design="weight_stage_ctl"):
    result = {}
    with path.open('rb') as f:
        header=[]
        for line in f:
            if line.strip()==b'*NAME_MAP':
                break
            header.append(line.strip())
        for tag in (b'*C_UNIT 1 PF', b'*R_UNIT 1 OHM', f'*DESIGN "{design}"'.encode()):
            assert tag in header, tag
        ids={}
        for line in f:
            if line.startswith((b'*PORTS',b'*D_NET')):
                break
            if line.startswith(b'*'):
                key, value=line.strip().split(None,1)
                ids[key]=value.decode()
        keys={k for k,v in ids.items() if v in wanted}
        assert len(keys)==len(wanted),wanted-{ids[k] for k in keys}
        assert line.startswith(b'*PORTS')
        for line in f:
            if not line.startswith(b'*D_NET '):continue
            _,key,total=line.split()
            if key not in keys:continue
            name=ids[key]
            assert name not in result
            pins={}
            edges={}
            section=None
            for line in f:
                line=line.strip()
                if line==b'*END':break
                if line in (b'*CONN',b'*CAP',b'*RES'):
                    section=line
                elif section==b'*CONN' and line:
                    bits=line.split()
                    assert bits[0]==b'*I', (name,line)
                    inst,pin=bits[1].split(b':')
                    assert bits[1] not in pins and bits[2] in (b'I',b'O')
                    pins[bits[1]]=(ids[inst].replace('\\','')+'/'+pin.decode(),bits[2])
                elif section==b'*RES' and line:
                    _,a,b,r=line.split()
                    r=float(r)
                    assert r>=0
                    edges.setdefault(a,[]).append((b,r))
                    edges.setdefault(b,[]).append((a,r))
            source,=[p for p,(n,t) in pins.items() if t==b'O']
            seen={source}
            stack=[source]
            while stack:
                node=stack.pop()
                for other,_ in edges[node]:
                    if other not in seen:
                        seen.add(other)
                        stack.append(other)
            assert set(pins)<=seen and seen==set(edges),name
            result[name]=dict(driver=pins[source][0], loads={n for n,t in pins.values() if t==b'I'},
                              wire_fF=round(1000*float(total),6),resistors=sum(map(len,edges.values()))//2)
            if len(result)==len(wanted):break
    assert set(result)==wanted
    return result


def main(original,current):
    rows=list(csv.DictReader((root/'buffers.csv').open()))
    parents={r['net'] for r in rows}
    branches={r['branch'] for r in rows}
    old=read_spef(original,parents|{'net326'})
    new=read_spef(current,parents|branches|{'net326'})
    expected={line[2] for x in (root/'weight_stage_ctl.drivers').read_text().splitlines()
              if (line:=x.split()) and line[0]=='SINK' and line[3]=='1'}
    placement=(out/'reopen.log').read_text()
    buffers={a:c for a,b,c in re.findall(r'^REOPENED (\S+) (\S+) (\S+)',placement,re.M)}
    moved=set()
    details=[]
    for row in rows:
        name=row['net']
        p,s,b=old[name],new[name],new[row['branch']]
        buf=buffers[name]
        assert p['driver']==s['driver']==row['driver']+'/Y'
        assert b['driver']==buf+'/Y' and buf+'/A' in s['loads']
        assert s['loads'] & b['loads']==set()
        assert p['loads']==(s['loads']-{buf+'/A'}) | b['loads']
        assert len(b['loads'])==int(row['moved_loads'])
        moved.update(b['loads'])
        details.append(dict(net=name,output=row['branch'],original_fF=p['wire_fF'],
                            source_fF=s['wire_fF'],branch_fF=b['wire_fF'],
                            source_change_pct=round(100*(s['wire_fF']/p['wire_fF']-1),3),
                            source_resistors=s['resistors'],branch_resistors=b['resistors'],
                            verified_sinks=len(b['loads']),original_TT_slew_pins=len(b['loads'] & expected)))
    assert len(moved)==91 and len(expected)==49 and expected<=moved
    assert old['net326']['driver']==new['net326']['driver']
    assert old['net326']['loads']==new['net326']['loads']
    result=dict(original_nets=len(old),rerouted_nets=len(new),verified_moved_sinks=len(moved),
                original_violating_sinks=len(expected),connected_resistor_graphs=len(new),
                source_wire_cap_lower=sum(r['source_fF']<r['original_fF'] for r in details),
                source_original_fF=round(sum(r['original_fF'] for r in details),5),
                source_after_fF=round(sum(r['source_fF'] for r in details),5),
                branch_after_fF=round(sum(r['branch_fF'] for r in details),5),
                net326_wire_fF=[old['net326']['wire_fF'],new['net326']['wire_fF']],
                scope='OpenRCX total wire capacitance, not pin load or a slew or timing check.')
    with (out/'rc.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=details[0].keys(),lineterminator='\n')
        w.writeheader()
        w.writerows(details)
    (out/'rc.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result)


if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
