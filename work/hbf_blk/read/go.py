"""The tests of hbf_blk with its logic as the synthesis has read it (small size) beside the RTL: the tool of the layout queue, with a run folder of my own.
S = work folder (with brief/, lay/, build/), M = the repository, both in the environment."""
import os, sys
S = os.environ["S"]; H = f"{S}/work_hbf_blk/read"
os.environ["LAY_HOME"] = H + "/home/lay"; sys.dont_write_bytecode = True
sys.path.insert(0, S + "/lay/flow")
import gate_test as g
g.YOSYS = H + "/yosys"
old = g.replace
def new(tree, run, pair, read=False):
    r = old(tree, run, pair, read)
    f = tree / "tb/hbf_blk/run.py"; t = f.read_text(); a = 'PAIR = ["+define+CORE=dut.u_rtl.u_core"] if "module hbf_blk_rtl" in (ROOT / "rtl/hbf/hbf_blk.sv").read_text() else []'
    assert t.count(a) == 1                                          # the bench looks into the RTL that stands beside it
    t = t.replace(a, 'PAIR = ["+define+CORE=dut.u_core.u_rtl"]'); assert t.count('"-CFLAGS", "-O2"') == 1
    f.write_text(t.replace('"-CFLAGS", "-O2"', '"-CFLAGS", "-O1", "--output-split", "8000", "-MAKEFLAGS", "OPT_SLOW=-O0 OPT_GLOBAL=-O1"'))
    return r
g.replace = new
g.main()
