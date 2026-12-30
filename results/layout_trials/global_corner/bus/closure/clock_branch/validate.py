"""Require the original structural Verilog after undoing only one named buffer."""
from pathlib import Path
from collections import Counter
import json,sys,hashlib
def check(parent,trial):
    assert json.loads((trial/'delta.json').read_text())['source']==hashlib.file_digest((parent/'short.odb').open('rb'),'sha256').hexdigest()
    assert 'BUS_REOPENED' in (trial/'eco_reopen.log').read_text() and 'BUS_DPL_OK' in (trial/'full.log').read_text()
    model,x,y,orient=(trial/'cell.txt').read_text().split()
    name='clk_edge_a_split'
    lead='clknet_1_0_0_clk_regs'
    tail='clk_edge_a_repeated'
    target='clkbuf_3_2_0_clk_regs'
    def cells(d):
        return Counter((d/'after-cells.tsv').read_text().splitlines())
    a,b=cells(parent),cells(trial)
    assert sum(a.values())==64977 and b==a+Counter(['\t'.join([name,model,orient,x,y,'VDD=VDD,VSS=VSS'])])
    verilog=(trial/'after.v').read_text()
    assert verilog.count(tail)==3 and verilog.count(name)==1
    def remove_once(src,fragment,repl=''):
        assert src.count(fragment)==1,fragment
        return src.replace(fragment,repl)
    verilog=remove_once(verilog,f' wire {tail};\n')
    verilog=remove_once(verilog,f' {model} {name} (.A({lead}),\n    .VDD(VDD),\n    .VSS(VSS),\n    .Y({tail}));\n')
    verilog=remove_once(verilog,f'{target} (.A({tail}),',f'{target} (.A({lead}),')
    assert verilog==(parent/'after.v').read_text()
    for t in ['paths.tsv','links.tsv']:assert (parent/t).read_bytes()==(trial/t).read_bytes()
    assert Counter((trial/'trial.tsv').read_text().splitlines())==Counter((trial/'reopened.tsv').read_text().splitlines())
    print('VERIFIED_BRANCH 64978 1 0 0')
if __name__=='__main__':check(*map(Path,sys.argv[1:]))
