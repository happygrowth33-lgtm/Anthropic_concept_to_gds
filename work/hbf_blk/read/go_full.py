"""The full-size tests of hbf_blk on the design that the third layout was made from, as the synthesis has read it, beside its RTL.
S = work folder (with brief/, lay/, build/), M = the repository, both in the environment."""
import os, sys
S = os.environ["S"]; H = f"{S}/work_hbf_blk/read"
os.environ["LAY_HOME"] = H + "/home/lay"; sys.dont_write_bytecode = True
sys.path.insert(0, S + "/lay/flow")
import gate_test as g
g.YOSYS = H + "/yosys"
g.main()
