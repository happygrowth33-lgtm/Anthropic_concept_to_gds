"""python tb/run.py [TRAP=1]: random inputs into rtl/lec_test.sv, for the checks of lay/flow (lec_rtl.py, gate_test.py --read)"""
import os, sys
from pathlib import Path
from cocotb_tools.runner import get_runner
R = Path(__file__).resolve().parents[1]; b = Path(os.environ.get("BUILD_ROOT", R / "build")); r = get_runner("verilator"); sys.path.insert(0, str(R / "tb")); os.environ["PYTHONPATH"] = str(R / "tb")
r.build(sources=[R / "rtl/lec_test.sv"], hdl_toplevel="lec_test", build_dir=b, parameters=dict(a.split("=") for a in sys.argv[1:]), build_args=["--x-assign", "unique", "--x-initial", "unique", "-Wno-fatal"], always=True)
r.test(hdl_toplevel="lec_test", test_module="test_lec", build_dir=b, plusargs=["+verilator+rand+reset+2"])
