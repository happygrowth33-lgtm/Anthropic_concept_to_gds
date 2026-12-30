"""Recreate the link host's RTLIL black box for RTL-to-synthesis comparison.

The read-only timing library has two physical power pins that the original
synthesis interface never had. Emit a separate logic-only Liberty view in
a fresh evidence directory. No STA, routing or physical checks use this view.
"""
import hashlib,json,re,sys
from pathlib import Path

def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def check(il,net,final,lib,lef,dest):
    name='npu_link_host'
    record,=re.findall(r'^module \\npu_link_host\n(.*?)^end$',il.read_text(),re.S|re.M)
    wires=re.findall(r'^  wire (?:width (\d+) )?(input|output) (\d+) \\(\S+)$',record,re.M)
    assert len(wires)==record.count('\n  wire ')==64
    macro={}
    for width,direction,_,port in wires:
        bits=[port] if not width else [f'{port}[{i}]' for i in range(int(width))]
        for bit in bits:
            assert bit not in macro
            macro[bit]=direction
    rails={'VDD':'POWER','VSS':'GROUND'}
    assert not macro.keys()&rails.keys()
    inst,=re.findall(r'^  cell \\npu_link_host \\u_link\n(.*?)^  end$',il.read_text(),re.M|re.S)
    connected=set(re.findall(r'^    connect \\(\S+) ',inst,re.M))
    all_names={row[-1] for row in wires}
    assert all_names-connected=={'r_last','r_resp'}
    assert all(row[1]=='output' for row in wires if row[-1] not in connected)
    for f in net,final:
        text,=re.findall(r'^\s*npu_link_host\s+u_link\s*\((.*?)\);',f.read_text(),re.M|re.S)
        names=re.findall(r'\.(\w+)\s*\(',text)
        assert len(names)==len(set(names)) and set(names)==(connected if f==net else all_names)
        if f==final:
            for port,count in [('r_last',4),('r_resp',12)]:
                expr,=re.findall(r'\.'+port+r'\(([^)]*)\)',text)
                bits=re.sub(r'[\s{}]','',expr).split(',')
                assert len(set(bits))==len(bits)==count
                assert all(re.fullmatch(r'_NC\d+',bit) for bit in bits)
                assert all(len(re.findall(r'\b'+bit+r'\b',f.read_text()))==2 for bit in bits)
    assert re.search(r'^MACRO npu_link_host$',lef.read_text(),re.M)
    pins=dict((n,(d,u)) for n,d,u in re.findall(r'^  PIN (\S+)\n    DIRECTION (\w+) ;\n    USE (\w+) ;',lef.read_text(),re.M))
    assert set(pins)==macro.keys()|rails.keys()
    for k,d in macro.items():assert pins[k][0].lower()==d and pins[k][1] in ['SIGNAL','CLOCK']
    for k,u in rails.items():assert pins[k]==('INOUT',u)
    text=lib.read_text()
    def directions(src):
        p=re.findall(r'^    pin\("([^"]+)"\) \{\n      direction : (\w+);',src,re.M)
        assert len(p)==len(dict(p))==src.count('    pin("')
        return dict(p)
    assert directions(text)==macro|{'VDD':'input','VSS':'input'}
    logic=text
    for k in rails:
        shape='    pin("'+k+'") {\n      direction : input;\n      capacitance : 0.0000;\n      max_transition : 320.000;\n    }\n'
        assert logic.count(shape)==1 and logic.count(k)==1
        logic=logic.replace(shape,'')
    assert directions(logic)==macro
    dest.mkdir(parents=True,exist_ok=True)
    out=dest/(name+'_TT.lib')
    assert out.resolve()!=lib.resolve()
    out.write_text(logic)
    data=dict(scope='Logic-only black box with the exact 64-port RTLIL interface. Physical supplies require separate layout connectivity checks.',
              inputs={p.name:sha(p) for p in [il,net,final,lib,lef]},formal_sha256=sha(out),ports=len(wires),signal_bits=len(macro),unloaded_outputs=sorted(all_names-connected),
              inputs_bits=list(macro.values()).count('input'),outputs_bits=list(macro.values()).count('output'),supply_use=rails)
    (dest/'interface.json').write_text(json.dumps(data,indent=2)+'\n')
    print('INTERFACE_MATCH',len(wires),len(macro),sha(out)[:12])
if __name__=='__main__':check(*map(Path,sys.argv[1:]))
