"""Compare all clock nets between replacement pairs with the extracted parent network."""
import json, re, sys
from pathlib import Path
here = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(here))
import measure
from parasitics import read_spef

def trace(folder):
    db=here/'measured/clock'
    proof=json.loads((db/'branches.json').read_text())
    files=json.loads((db/'enable.json').read_text())['digests']
    verilog=folder/'6_final.v'
    spef=folder/'6_final.spef'
    assert files=={p.name:measure.sha(p) for p in (verilog,spef)}
    netset=set(proof['intermediate_nets'])
    rc=read_spef(spef,netset,'npu_flash_end')
    netlist=verilog.read_text()
    result={}
    for net in sorted(netset):
        (source,term),(sink,end)=sorted(proof['intermediate_nets'][net],key=lambda p:p[1],reverse=True)
        assert term=='Y' and end=='A'
        assert rc[net]['driver']==source+'/Y' and rc[net]['loads']=={sink+'/A'}
        found={name:port for name,body in re.findall(r'^ \w+_ASAP7_75t_R (\S+) \((.*?)\);',netlist,re.M|re.S)
               for port,signal in re.findall(r'\.(\w+)\(([^)]+)\)',body) if signal.strip()==net}
        assert found=={source:term, sink:end}
        assert len(re.findall(r'\(\s*'+re.escape(net)+r'\s*\)',netlist))==2
        result[net]=dict(driver=source+'/Y',load=sink+'/A',resistors=rc[net]['resistors'],wire_fF=rc[net]['wire_fF'])
    assert len(result)==6
    (db/'pair_nets.json').write_text(json.dumps(dict(digests=files,intermediate=result),indent=2)+'\n')
    print('PAIR_NETS',len(result),'DEF + netlist + extracted SPEF')
if __name__=='__main__':
    trace(Path(sys.argv[1]))
