#!/usr/bin/env python3
"""Synthesis check of the die level of the HBF base die -> results/hbf_die_synth.json.

  python tb/hbf_die/synth.py [unit ...]       synthesise and report
  REPORT=1 python tb/hbf_die/synth.py         report runs that are there
  FLOW_ROOT, CPUS as for flow/run_orfs.sh; ADAPTER, YOSYS as for cdc.py

ASAP7 typical, clock 1000 ps with 200 ps taken at each port, no wires. The die-to-die adapter may stand outside this
repository and one unit needs stand-ins, so every run gets a folder of its own with the files it reads.

hbf_base_die_ch is the glue of one channel: adapter, link core and flash channel are registers only (stubs), whose area is
not counted; its reference clock has 5000 ps. hbf_rst, hbf_aon and hbf_die_aon run at that clock, too: 1000 ps shows how much is left.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import cdc
from run import AOU, MINE, OUT, PKG, ROOT, link_core

FLOW = Path(os.environ.get("FLOW_ROOT", ROOT / "build/flow"))
NODE, PS = "asap7", 1000
SYNC = ["hbf_sync", "hbf_sync_iso", "hbf_sync_rst", "hbf_sync_req", "hbf_sync_bus"]
SBREG = ["hbf_pkg", "hbf_csr_pkg", "hbf_sbreg_pkg", *SYNC[:2], "hbf_sbreg_mux"]
UNITS = {  # name: files besides its own, parameters, how many the die has
    "hbf_rst": (SYNC[:1], "NCH 16", 1),
    "hbf_aon": (["hbf_pkg", "hbf_csr_pkg", "hbf_sbreg_pkg"], "NCH 16", 1),
    "hbf_die_aon": (["hbf_pkg", "hbf_csr_pkg", "hbf_sbreg_pkg", "hbf_die_pkg", *SYNC, "hbf_rst", "hbf_aon"], "NCH 16",
                    1),    # these two and what is around them
    "hbf_sbreg": (SBREG, "", 16),
    "hbf_base_die_fdi": (SYNC[1:2], "", 16),
    "hbf_base_die_ch": (["hbf_pkg", "hbf_mgt_pkg", "hbf_csr_pkg", "hbf_sbreg_pkg", *SYNC, "hbf_sbreg_mux", "hbf_sbreg", "hbf_base_die_fdi",
                         "hbf_way"],
                        "PL_LG 4", 16),                 # as in cdc.py; it changes only the width of wires that pass through
    "hbf_sbreg_host": (SBREG, "", 0),                   # for the NPU end
    "hbf_link_dev": (None, "", 16),
}
TWO_CLOCKS = f"""current_design hbf_base_die_ch
create_clock -name lclk   -period {PS} [get_ports lclk]
create_clock -name refclk -period 5000 [get_ports refclk]
set_clock_groups -asynchronous -group lclk -group refclk
foreach c {{lclk refclk}} {{
    set_input_delay  -add_delay {PS // 5} -clock $c [all_inputs -no_clocks]
    set_output_delay -add_delay {PS // 5} -clock $c [all_outputs]
}}
"""


def stubs(folder):
    """The three big parts with their ports and nothing but registers: one chain through all outputs, one register behind each input."""
    cdc.netlist(folder)
    mods = json.loads((folder / "flat.json").read_text())["modules"]
    text = "// Made by tb/hbf_die/synth.py: ports of the parts below hbf_base_die_ch, registers behind them.\n`default_nettype none\n"
    for name, m in mods.items():
        if name not in cdc.BOXES or name == "hbf_die_chain":
            continue
        cell = next(c for c in mods[cdc.TOP]["cells"].values() if c["type"] == name)
        ports = [(n, p["direction"], len(p["bits"])) for n, p in m["ports"].items()]
        ins, outs = ([(n, w) for n, d, w in ports if d == k and n not in ("clk", "rst_n")] for k in ("input", "output"))
        n_in, n_out = (sum(w for _, w in x) for x in (ins, outs))
        par = ", ".join(f"parameter int {p} = 0" for p in cell.get("parameters", {}))
        text += (f"(* keep_hierarchy *) module {name}{f' #({par})' if par else ''} (\n    "
                 + ",\n    ".join(f"{d} wire [{w - 1}:0] {n}" for n, d, w in ports) + ");\n"
                 f"    reg [{n_in - 1}:0] i_q; reg [{n_out - 1}:0] o_q;\n"
                 f"    always @(posedge clk) begin i_q <= {{{', '.join(n for n, _ in ins)}}}; o_q <= {{o_q[{n_out - 2}:0], ^i_q[63:0]}}; end\n"
                 f"    (* keep *) reg [{(n_in + 63) // 64 - 1}:0] p_q;\n"
                 f"    always @(posedge clk) for (int k = 0; k < {(n_in + 63) // 64}; k++) p_q[k] <= ^({n_in
                                                                                                        + 64}'(i_q) >> 64 * k & 64'hFFFF_FFFF_FFFF_FFFF);\n"
                 f"    assign {{{', '.join(n for n, _ in outs)}}} = o_q;\nendmodule\n")
    return text + "`default_nettype wire\n"


def run(top):
    more, params, count = UNITS[top]
    base, work = FLOW / top, FLOW / top / "flow_out"
    out = work / (f"{top}_{NODE}_{PS}" + (f"_{params.replace(' ', '')}" if params else ""))
    env = {**os.environ, "FLOW_ROOT": str(work), "PARAMS": params}
    if not os.environ.get("REPORT"):
        shutil.rmtree(base, ignore_errors=True)
        base.mkdir(parents=True)
        shutil.copytree(ROOT / "flow", base / "root/flow", ignore=shutil.ignore_patterns("platforms", "__pycache__"))
        src = [ROOT / f"rtl/hbf/{f}.sv" for f in [*(more or []), top]] if more is not None else link_core()
        files = [f.relative_to(ROOT) for f in src]
        for f in files:
            (base / "root" / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / f, base / "root" / f)
        extra = ""
        if top == "hbf_base_die_ch":
            (base / "root/stubs.sv").write_text(stubs(base / "ports"))
            files.insert(0, Path("stubs.sv"))
            shutil.copy(cdc.UCIE / "rtl/ucie/ucie_adapter_pkg.sv", base / "root")
            files.insert(0, Path("ucie_adapter_pkg.sv"))
            (base / "root/flow/constraint.sdc").write_text(TWO_CLOCKS)
        if more is None:                                # the open core is large: keep its modules apart
            extra += "export SYNTH_HIERARCHICAL = 1\nexport VERILOG_INCLUDE_DIRS = " + " ".join(
                f"/proj/{(AOU / d).relative_to(ROOT)}" for d in ("AXI4MUX_3X1", "LIB/ASYNC_APB_BRIDGE")) + "\n"
        with open(base / "root/flow/config.mk", "a") as f:
            f.write(extra)
        env["FILES"] = " ".join(map(str, files))
        subprocess.run([base / "root/flow/run_orfs.sh", top, NODE, str(PS), "60", "synth"], cwd=base, env=env, check=True)
        (out / "sta.txt").write_text(subprocess.run([base / "root/flow/synth_sta.sh", top, NODE, str(PS)], cwd=base, env=env, check=True,
                                                    capture_output=True, text=True).stdout)
    stat = (out / f"reports/{NODE}/{top}/base/synth_stat.txt").read_text()
    areas = {m: float(a) for m, a in re.findall(r"Chip area for (?:top )?module '\\?(\S+?)': ([\d.]+)", stat)}
    left_out = sum(a for m, a in areas.items() if m.split("$")[0] in cdc.BOXES and m.split("$")[0] != top)
    text = (out / "sta.txt").read_text()
    paths = re.findall(r"Startpoint: (\S+)\s+\(([^)]*)\).*?Endpoint: (\S+)(.*?)Path Group: (\S+).*?([-\d.]+)\s+slack", text, re.S)
    worst = min((p for p in paths if p[4] != "asynchronous"), key=lambda p: float(p[5]))
    period = {c: float(p) for c, p in re.findall(r"^(\S+) period_min = ([\d.]+)", text, re.M)}
    total = areas.get(top, max(areas.values()))
    return {"parameters": params, "in_the_die": count, "area_um2": round(total - left_out, 1), "min_period_ps": period, "ram_bits": 0,
            "worst_path": f"{worst[0]} -> {worst[2]}", "from_port": "input port" in worst[1], "to_port": "output port" in worst[3],
            "command": f"python tb/hbf_die/synth.py {top}"}


def main():
    f = OUT / "hbf_die_synth.json"
    res = json.loads(f.read_text()) if f.exists() else {"units": {}}
    for top in sys.argv[1:] or UNITS:
        res["units"][top] = run(top)
        print(top, res["units"][top], flush=True)
    res["note"] = f"{NODE} typical, clock {PS} ps, 200 ps taken at each port, after synthesis, without wires"
    f.write_text(json.dumps(res, indent=1) + "\n")


if __name__ == "__main__":
    main()
