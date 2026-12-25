#!/usr/bin/env python3
"""Tests of one block of mine on its finished netlist, for lay/plan/sims.json (flow/gate_test.py calls it inside its copy of the sources).

  python3 tb/gates.py mgt | route | boot | cmd        the parameters are those of the layouts, gate_test.py checks them

The same tests with the same parameters pass on the RTL. Left out: what takes too long on a netlist (jobs_that_do_not_end waits for 2**26 cycles,
seconds_of_heat for whole seconds).
"""
import os
import subprocess
import sys

CSR = "tb/hbf_csr/run.py {} PL_LG=7 BLK_LG=10 LB_W=6 RST_GAP=1024 TMO_LG=16 OLD_LG=22 SEV_LG=12 S_US=1000000 MGT=2"
WHAT = {
    # the bench looks into the RTL beside the netlist: gate_test.py --pair
    "mgt": [({"PAIR": "1", "CASE": "^(?!.*(every_bit|bursts))"}, CSR.format("regs")),
            ({"PAIR": "1", "CASE": "^(?!.*(jobs_that_do_not_end|reset_command))"}, CSR.format("cmd")),
            ({"PAIR": "1", "CASE": "^(?!.*(reset_at_any_time|seconds_of_heat|by_the_clock|wrap))"}, CSR.format("log")),
            ({"PAIR": "1"}, CSR.format("all"))],
    "route": [({}, CSR.format("route,all"))],
    "boot": [({}, "tb/hbf_boot/run.py time PL_LG=7 BLK_LG=10 LB_W=6 SPARES=4 LIMIT=16000000 REST_LG=10 AGE_LG=44")],
    "cmd": [({"SEED": "1-2"}, "tb/hbf_blk/run.py cmd PL_LG=7 BLK_LG=10 LB_W=6 STAGES=4 MR_LAT=2")],
}
worst = 0
for env, cmd in WHAT[sys.argv[1]]:
    worst = max(worst, subprocess.call([sys.executable, *cmd.split()], env=os.environ | env | {"KEEP": "1"}))
    if worst and os.path.exists("fault"):               # gate_test.py has planted a fault, and it has been seen
        break
sys.exit(worst)
