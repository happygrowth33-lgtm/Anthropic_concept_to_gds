#!/bin/bash
# Quick lint of the die level: strips are the real glue with the small stand-ins of tb/hbf_die for link and flash channel.
S=$S; cd lay/rtl_die; export PATH=$S/eda/bin:$PATH   # host.sh ../die/lint_die.sh -GNCH=4
python - "$@" <<'P'
import sys, subprocess, os
sys.path.insert(0,'tb/hbf_die'); sys.argv=['run.py']+sys.argv[1:]
os.environ.setdefault("ADAPTER", "lay/rtl_die")
import run
src=[str(f) for f in run.sources("func") if f.name not in ("tb_die.sv","npu_end.sv","phy_model.sv","link_rules.sv")]
p=subprocess.run(["verilator","--lint-only","--assert","--timing",*run.WARN,"-Wno-fatal","-Wno-TIMESCALEMOD","--unroll-count","48","--top-module","hbf_base_die",*sys.argv[1:],
 f"+incdir+{run.AOU/'AXI4MUX_3X1'}",f"+incdir+{run.AOU/'LIB/ASYNC_APB_BRIDGE'}",*src],capture_output=True,text=True)
import re
said=re.findall(r"^%(?:Warning|Error).*",p.stderr,re.M)
mine=[s for s in said if "hbf_die" in s or "hbf_base_die.sv" in s or "hbf_base_die_ch" in s or s.startswith("%Error")]
print(p.returncode, len(said),len(mine)); print("\n".join(said[:3])); print("\n".join(mine[:30]))
P
