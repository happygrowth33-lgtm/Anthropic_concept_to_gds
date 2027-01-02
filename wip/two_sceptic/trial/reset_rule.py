"""reset_rule.py [seed]: test_reset_rule.py with the simulator `npu NCH=2` of tb/hbf_die (build/npu2)"""
import os, sys
from pathlib import Path
from cocotb_tools.runner import get_runner
from cocotb_tools.check_results import get_results
W = Path(__file__).resolve().parent.parent
H, B = W / "two/tb/hbf_die", W / "build/npu2"
for x in (W / 'trial', H, W / 'two/tb'):
    sys.path.insert(1, str(x))
seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
work = B / f"rule_{seed}_{os.getpid()}"; work.mkdir()
env = {"PYTHONPATH": f"{H}:{W / 'trial'}:{os.environ.get('PYTHONPATH', '')}", "RESULTS": os.environ.get("RESULTS", str(work)), "WORK": str(work), "DIE_COMMAND": "python tb/hbf_die/run.py npu NCH=2",
       "DIE_SOURCES": (B / "sources").read_text(), "DIE_PARAMS": "NCH=2", "DIE_SEED": str(seed)}
xml = work / "results.xml"
try:
    get_runner("verilator").test(hdl_toplevel="tb_die", hdl_toplevel_lang="verilog", test_module="test_reset_rule", build_dir=B, test_dir=work, seed=seed, extra_env=env,
                                 plusargs=["+verilator+rand+reset+2", f"+verilator+seed+{seed}"], results_xml=str(xml))
    k, f = get_results(xml)
except (SystemExit, RuntimeError):
    k, f = 1, 1
print("reset rule, seed", seed, "failed:", "none" if k and not f else "yes"); sys.exit(not (k and not f))
