#!/usr/bin/env python3
"""Is new.sv the same circuit as old.sv at every pin in every cycle? Every wire and register with the same name in both is compared, proved by induction over
three cycles from any state (equiv_induct). run.py <file for gate> [FULL=1: with the real encoders]"""
import subprocess, sys
from pathlib import Path
S = Path(__file__).resolve().parents[3]; H = S / "lay/write/ld_proof"; sys.path.insert(0, str(S / "lay/flow"))
import lay  # noqa: E402
gate = sys.argv[1]; Y = "/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys"
files = "hbf_pkg.sv hbf_mgt_pkg.sv hbf_wr_pkg.sv bch_code_pkg.sv hbf_fifo.sv hbf_scr.sv bch_enc.sv"
G = "-G PL_LG=7 -G BLK_LG=10 -G UN_LG=6 -G RL=" + (sys.argv[2] if len(sys.argv) > 2 else "3")
(H / "p.ys").write_text("plugin -i slang\n" + "".join(f"""read_slang -D SYNTHESIS --top hbf_wr_ld {G} {files} {f}
hierarchy -top hbf_wr_ld
proc
flatten
opt_clean
memory -nomap
memory_map
async2sync
dffunmap
opt_expr
opt_clean
rename hbf_wr_ld {n}
design -stash {n}
""" for f, n in (("old.sv", "gold"), (gate, "gate"))) + """design -copy-from gold -as gold gold
design -copy-from gate -as gate gate
equiv_make gold gate eq
hierarchy -top eq
opt_expr
opt_clean
stat
equiv_simple -seq 2
equiv_status
equiv_induct -seq 3
equiv_status -assert
""")
r = subprocess.run(["docker", "run", "--rm", "--name", "write_ld", "--memory", "2500m", "--cpu-shares", "16384", "-v", f"{H}:/m", "-w", "/m", lay.IMAGE, "bash", "-c", f"{Y} -q -l /m/{gate}.log /m/p.ys 2>&1 | tail -5"])
