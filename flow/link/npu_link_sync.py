#!/usr/bin/env python3
"""Bench tree of the compute die's link end (lay/npu/link): the link engineer's newest files, and on top of them what my side needs.
   python3 link_sync.py        then link_test.sh <log> func | bw | lanes NPU_TOP=1"""
import os
import shutil
from pathlib import Path
S = Path(os.environ["S"]); L, K = S / "lay/rtl_link", S / "lay/npu/link"
for f in [*(L / "rtl/link").glob("*.sv"), *(L / "tb/link").glob("*.*")]:
    if f.name != "host_model.sv": shutil.copy2(f, K / f.relative_to(L))          # host_model.sv is my wrapper of npu_host
def edit(name, pairs):
    p = K / "tb/link" / name; t = p.read_text()
    for a, b in pairs:
        assert t.count(a) == 1, (name, t.count(a), a); t = t.replace(a, b)
    p.write_text(t)
# npu_host takes fewer requests and write words at once than the open core
edit("link_lib.py", [('else [6, 6, 48, DEPTH["RX_R"], DEPTH["RX_B"]]', 'else ([4, 4, 32] if os.environ.get("HOST") == "npu" else [6, 6, 48]) + [DEPTH["RX_R"], DEPTH["RX_B"]]')])
edit("run.py", [('env = {"HOST": "model" if MODEL', 'env = {"HOST": "npu" if MODEL'),
                ('or sys.argv[1] == "model"\n', 'or sys.argv[1] == "model"\nif MODEL: os.environ["HOST"] = "npu"        # the environment goes before what is handed to the simulation\n'),
                ('+ ["model"] * MODEL +', '+ ["top"] * bool(os.environ.get("NPU_TOP")) + ["model"] * MODEL +'),
                ('== "0" else {"ASSERTION_ON": 1}\n', '== "0" else {"ASSERTION_ON": 1}\n    if os.environ.get("NPU_TOP"): defines["NPU_TOP"] = 1\n')])
print("ok")
