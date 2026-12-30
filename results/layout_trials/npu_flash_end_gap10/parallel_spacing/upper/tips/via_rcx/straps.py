"""Prove that every reported unconstrained endpoint carries its physical lane number."""
from pathlib import Path
import csv
import gzip
import json
import re
import sys

from models import sha
if not __debug__:
    raise RuntimeError('Assertions required')


def concat(inst,port):
    body=re.search(r'\.'+port+r'\(\{([^}]+)\}\)',inst)[1]
    return [k.strip().lstrip('\\') for k in body.split(',')][::-1]


def functions(lib,cells,c):
    result={}
    inputs={}
    for kind,date in [('SIMPLE','211120'),('INVBUF','220122')]:
        file=lib/f'asap7sc7p5t_{kind}_RVT_{c}_nldm_{date}.lib.gz'
        inputs[file.name]=sha(file)
        with gzip.open(file,'rt') as f:
            current=None
            for line in f:
                if line.startswith('  cell ('):
                    current=line.split('(')[1].split(')')[0]
                if current in cells and line.strip().startswith('function :'):
                    assert current not in result
                    result[current]=line.split('"')[1]
    assert set(result)==cells
    for name,logic in result.items():
        assert logic==('1' if name.startswith('TIEHI') else '0' if name.startswith('TIELO') else 'A'),(name,logic)
    return dict(sources=inputs,truth=result)


def run(top,lane,stage,lib,out):
    p=top.read_text()
    r=lane.read_text()
    roots={}
    for src,dst in re.findall(r'^ assign (\S+) = (\S+);',r,re.M):
        assert src not in roots
        roots[src]=(dst,'assign','alias')
    for typ,inst,src,dst in re.findall(
            r'^ (BUFx\w+_ASAP7_75t_R) (\S+) \(\.A\((\S+?)\),\s*\.Y\((\S+?)\)\);',r,re.M):
        assert dst not in roots
        roots[dst]=(src,typ,inst)
    ties={}
    for cell,inst,pin,net in re.findall(
            r'^ (TIE(?:HI|LO)x1_ASAP7_75t_R) (\S+)\s+\(\.([LH])\((\w+)\)\);',p,re.M):
        assert net not in ties
        bit=int(cell.startswith('TIEHI'))
        assert (pin=='H')==bool(bit)
        ties[net]=(bit,cell,inst)
    link=re.search(r'^ npu_link_host u_link (.*?);',p,re.M|re.S)[1]
    children=re.findall(r'^ npu_rd_lane \\u_rd.lane\[(\d)\].u_lane\s+(.*?);',p,re.M|re.S)
    assert [n for n,x in children]==list('0123')
    endpoints={}
    used=set()
    for n,inst in children:
        lane_num=int(n)
        lanes=concat(inst,'lane_id')
        assert len(lanes)==2
        for name,bits in [('ar_addr',36),('ar_id',14)]:
            wire=concat(inst,name)
            dest=concat(link,name)
            assert len(wire)==bits and len(dest)==4*bits
            for j,net in enumerate(lanes):
                val,cell,driver=ties[net]
                assert val==(lane_num>>j)&1
                used.add(cell)
                pin=f'{name}[{j+12}]'
                sink=bits*lane_num+12+j
                assert dest[sink]==wire[j+12]
                path=[]
                k=pin
                while k in roots:
                    assert len(path)<32
                    src,kind,buf=roots[k]
                    if kind!='assign':
                        used.add(kind)
                    path.append([src,kind,buf,k])
                    k=src
                assert k==f'lane_id[{j}]',(pin,k)
                key=f'u_link/{name}[{sink}]'
                assert key not in endpoints
                endpoints[key]=dict(lane=lane_num,bit=j,value=val,tie=cell,source=driver,
                    strap=net,port=pin,wire=wire[j+12],path=path[::-1])
    assert len(endpoints)==16
    views={}
    for c in ('TT','FF','SS'):
        log=stage/c/f'signoff_{c}.txt'
        lines=log.read_text().splitlines()
        [i]=[i for i,s in enumerate(lines) if 'unconstrained endpoints' in s]
        assert lines[i]=='Warning: There are 16 unconstrained endpoints.'
        assert {s.strip() for s in lines[i+1:i+17]}==set(endpoints)
        views[c]=dict(log_sha256=sha(log),**functions(lib,used,c))
    print('CONSTANT_STRAPS',len(endpoints),sorted(used),[len(v['path']) for v in endpoints.values()][:4])
    result=dict(verification='physical constant propagation through tie, buffer and alias cells',
                netlist=sha(top),lane_netlist=sha(lane),views=views,endpoints=endpoints)
    (out/'straps.json').write_text(json.dumps(result,indent=2)+'\n')
    with (out/'straps.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('sink lane bit value driver tie_net buffers lane_output parent_net'.split())
        for name,x in endpoints.items():
            w.writerow([name,x['lane'],x['bit'],x['value'],x['tie'],x['strap'],
                        sum(k[1]!='assign' for k in x['path']),x['port'],x['wire']])


if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
