"""A copy of adapter and tests in which ucie_adapter is what the synthesis front end has read (out/gl.v)."""
import os
import re
import shutil
from pathlib import Path
S = Path(os.environ["S"])
R, W = S / "ucie_repo", Path(__file__).resolve().parent
T = W / "tree"
shutil.rmtree(T, ignore_errors=True)
shutil.copytree(R / "tb/ucie/adapter", T / "tb/ucie/adapter", ignore=shutil.ignore_patterns("__pycache__"))
(T / "rtl/ucie").mkdir(parents=True)
shutil.copy2(R / "rtl/ram_1r1w.sv", T / "rtl")
for f in (R / "rtl/ucie").glob("ucie_adapter*.sv"):
    a, b = f.read_bytes(), (W / "in" / f.name).read_bytes()
    assert a == b, f"{f.name} has changed since as_read.sh"
    shutil.copy2(f, T / "rtl/ucie")
f = T / "rtl/ucie/ucie_adapter.sv"
t = f.read_text()
head = t[:t.index("\n);\n") + 4]
f.write_text(head + """    if (RETRY_LG != 6 || ACK_FLITS != 8 || ACK_CYCLES != 16 || REPLAY_TMO != 375 || REPLAY_TRIES != 4 || RETRAIN_TRIES != 1
        || SB_REPEAT != 2000 || SB_HOLD != 8000 || SB_LIMIT != 16000 || !NUM_IN_CRC || CNT_W != 48) $error("other parameters than in the netlist");
    initial $display("NETLIST: this is the adapter as the synthesis reads it");
    ucie_adapter_gl u_gl (.*);
endmodule
`default_nettype wire
/* verilator lint_off CASEOVERLAP */
/* verilator lint_off CASEINCOMPLETE */
""" + (W / "out/gl.v").read_text())
r = T / "tb/ucie/adapter/run.py"
t = r.read_text()
t = re.sub(r"^WARN = .*$", 'WARN = ["-Wno-lint", "-Wno-style", "-Wno-fatal"]', t, count=1, flags=re.M)
r.write_text(t)
print("tree ready", len((T / "rtl/ucie/ucie_adapter.sv").read_text().splitlines()), "lines")
