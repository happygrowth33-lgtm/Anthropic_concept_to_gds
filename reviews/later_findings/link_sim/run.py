#!/usr/bin/env python3
"""Two small simulations of the sideband, for the answers "NEW-ADP-1, rest" and "3.2 with the PHY that was begun" (answers/link.json).

  python reviews/later_findings/link_sim/run.py           both; about a minute, needs Verilator 5
  BUILD_ROOT: where to build (default: build/ in the repository)

old_answer: PHY model of the die bench, today's hbf_sbreg with its multiplexer, receiver of the adapter. 200 Retrains with an answer under way: does it count
behind the Retrain? The model is Active again 5 cycles after the last word; copies of it wait 6, 7 and 8 cycles. Expected: it counts with 5, 6 and 7, never with 8.
damaged_header: receiver of the sideband in the PHY that was begun, multiplexer, receiver of the adapter. A header loses the bit "data follow"."""
import os
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RTL = ROOT / "rtl"
OUT = Path(os.environ.get("BUILD_ROOT", ROOT / "build")).resolve() / "later_findings/link_sim"
ADAPTER = [RTL / "ucie/ucie_adapter_pkg.sv"]
SBREG = [RTL / "hbf" / f for f in ("hbf_sbreg_pkg.sv", "hbf_sync_iso.sv", "hbf_sbreg_mux.sv")]


def sim(name, files):
    d = OUT / name
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "build.log", "w") as log:
        subprocess.run(["verilator", "--binary", "--timing", "-CFLAGS", "-fcoroutines -std=c++20", "-j", "2", "-O3", "--x-assign", "unique", "--x-initial", "unique", "-Wno-fatal", "-Wno-lint", "-Wno-style",
                        "--top-module", "tb", "-Mdir", str(d / "obj"), *map(str, files)], check=True, stdout=log, stderr=subprocess.STDOUT)
    return subprocess.run([str(d / "obj/Vtb"), "+verilator+rand+reset+2"], check=True, capture_output=True, text=True).stdout


model = (ROOT / "tb/hbf_die/phy_model.sv").read_text()
line = re.compile(r"(else if \(cnt >= )(\d+)(\) begin pl_state_sts <= \{2\{ST_ACTIVE\}\}; phase <= P_ACTIVE; end)")
now = int(line.search(model)[2])
good = True
for n in sorted({now, 5, 6, 7}):
    OUT.mkdir(parents=True, exist_ok=True)
    phy = OUT / f"phy_model_{n}.sv"
    phy.write_text(line.sub(rf"\g<1>{n}\g<3>", model))
    text = sim(f"old_answer_{n}", [*ADAPTER, RTL / "hbf/hbf_csr_pkg.sv", *SBREG, RTL / "hbf/hbf_sbreg.sv", RTL / "ucie/ucie_adapter_sb.sv", phy, HERE / "old_answer_tb.sv"])
    print(f"model counts to {n}{' (as it is)' if n == now else ''}")
    print("".join(f"  {x}\n" for x in text.splitlines() if "Retrains" in x), end="")
    counted = sum(int(x) for x in re.findall(r"behind the multiplexer in (\d+)", text))
    good &= (counted == 0) == (n >= 7)
print("damaged header, PHY that was begun")
text = sim("damaged_header", [*ADAPTER, RTL / "ucie/ucie_phy_pkg.sv", RTL / "ucie/ucie_sideband_rx.sv", *SBREG, RTL / "ucie/ucie_adapter_sb.sv", HERE / "damaged_header_tb.sv"])
print("".join(f"  {x}\n" for x in text.splitlines() if "PHY drops" in x), end="")
raise SystemExit(0 if good else "not as expected: see the head of this file")
