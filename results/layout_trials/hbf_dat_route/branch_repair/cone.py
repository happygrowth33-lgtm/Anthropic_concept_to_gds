"""Trace each SRAM read address bit to its actual launch pin in write_verilog."""
from collections import defaultdict
from pathlib import Path
import json
import re
import sys

def read_cells(filename):
    std = re.compile(r'^ ((?:BUF|INV|DFFHQN)x\w+) (\\?\S+) +\(')
    ram = re.compile(r'^ (ram2p_2048x128) (\\u_wr\.bank\[\d\]\.u_data\.m\.col\[\d\]\.u_ram) +\(')
    with filename.open() as fp:
        for s in fp:
            match = std.match(s) or ram.match(s)
            if not match:
                continue
            kind, name = match.groups()
            if kind.startswith("DFF") and not name.startswith(r"\u_wr.dr_a["):
                continue
            lines=[s]
            while not lines[-1].endswith(');\n'):
                lines.append(next(fp))
            conn=dict(re.findall(r'\.(\w+)\(([^()]*)\)', ''.join(lines)))
            yield kind, name.lstrip('\\'), {k:v.strip().lstrip('\\') for k,v in conn.items()}

def trace(netlist):
    drv, bits, sinks = {}, {}, defaultdict(dict)
    for kind, name, p in read_cells(netlist):
        if kind.startswith("ram"):
            assert p['raddr'].startswith('{')
            bus=p['raddr'][1:-1].split(',')
            assert len(bus)==11
            for idx,q in enumerate(reversed(bus)):
                sinks[idx][name]=q.strip().lstrip('\\')
        elif kind.startswith('DFF'):
            bits[p['QN']]=name
        else:
            if 'Y' not in p:continue
            assert p['Y'] not in drv
            drv[p['Y']]=(kind,name,p['A'])
    assert len(bits)==11 and len(sinks)==11
    result={}
    for idx,loads in sorted(sinks.items()):
        assert len(loads)==8
        paths={}
        for name, q in sorted(loads.items()):
            steps=[]
            while q in drv:
                kind,inst,a=drv[q]
                steps.append((inst,kind,a,q))
                assert len(steps)<150
                q=a
            assert q in bits and bits[q].startswith('u_wr.dr_a[%s]'%idx), (name,idx,q)
            assert sum(k.startswith('INV') for _,k,_,_ in steps)%2==1
            paths[name]=steps[::-1]
        shared=[]
        for stage in zip(*paths.values()):
            if len(set(stage))!=1:break
            shared.append(stage[0])
        result[idx]=dict(source=bits[q],source_net=q,common=shared,paths=paths)
    return result

if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    result=trace(Path(sys.argv[1]))
    for idx,a in result.items():
        print(idx,a['source_net'],len(a['common']),[v[0] for v in a['common']],
              [sum(k.startswith('hold') for k,*_ in steps) for steps in a['paths'].values()])
    Path(sys.argv[2]).write_text(json.dumps(result,indent=2)+'\n')
