#!/usr/bin/env python3
"""Power of a laid-out hbf_ecc_dec in read traffic, from the change rate of every net of its finished netlist.

  python3 tb/hbf_ecc/power_layout.py <run folder> <work folder>

tb_power.sv sends 1,500 words in 2,000 cycles (3 words in 4 cycles, 1 GHz) through the netlist, with raw bit error rates of 1e-4 and 1e-3, and nothing
at all (idle); Verilator counts the changes per net. OpenSTA takes them on the routed layout (power_layout.tcl). The first number, "signoff", is the way
of flow/signoff.tcl: random inputs, and OpenSTA spreads the changes by itself. It adds up the changes of all inputs of an XOR, so for a decoder made of
XOR trees it is far too high. Counted changes hold no glitches, so the truth is higher than they say. Writes power_layout.json into the work folder.
"""
import gzip
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
run, work = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
CYCLES = 2000
CASES = {"rber1e-4": ["+p32=429497"], "rber1e-3": ["+p32=4294967"], "idle": ["+idle"]}

work.mkdir(parents=True, exist_ok=True)
exe = work / "obj/Vtb_power"
if not exe.exists():
    net = gzip.open(run / "gates/hbf_ecc_dec_gl.v.gz", "rt").read()
    gates = sorted(set(re.findall(r"^\s*(ICG\w+) ", net, re.M)))                   # clock gates: a latch and an AND
    (work / "net.v").write_text(net + "".join(f"""module {n} (input wire CLK, input wire ENA, input wire SE, output wire GCLK);
    logic q;
    always_latch if (!CLK) q = ENA | SE;
    assign GCLK = CLK & q;
endmodule
""" for n in gates))
    subprocess.run(["verilator", "--binary", "-j", "1", "--trace-saif", "--trace-underscore", "-Wno-fatal", "-Wno-lint", "-Wno-style", "--x-initial", "unique",
                    "--output-split", "20000", "--top-module", "tb_power", "-CFLAGS", "-O0 -fcoroutines", "-MAKEFLAGS", "OPT_FAST=-O1 OPT_SLOW=-O0", "--Mdir", str(work / "obj"),
                    str(ROOT / "rtl/hbf_ecc/bch_code_pkg.sv"), str(ROOT / "rtl/hbf_ecc/bch_enc.sv"), str(work / "net.v"), str(HERE / "tb_power.sv")],
                   check=True, stdout=open(work / "build.log", "w"), stderr=subprocess.STDOUT)
act = work / "act"
act.mkdir(exist_ok=True)
result = {"run": run.name, "cycles": CYCLES, "traffic": {}}
for name, args in CASES.items():
    out = subprocess.run([str(exe), f"+cycles={CYCLES}", f"+saif={work}/{name}.saif", *args], capture_output=True, text=True, cwd=work).stdout
    line = next(l for l in out.splitlines() if l.startswith("tb_power:"))
    print(name, line, flush=True)
    m = re.fullmatch(r"tb_power: (\d+) cycles, (\d+) words, (\d+) dirty, (\d+) right, (\d+) wrong", line)
    assert m and m[5] == "0", line
    result["traffic"][name] = dict(zip(("cycles", "words", "dirty", "right", "wrong"), map(int, m.groups())))
    with open(work / f"{name}.saif") as f, open(act / f"{name}.txt", "w") as g:
        end = None                                                      # the line that closes the instance u_gl, None outside of it
        for l in f:
            if end is None:
                m = re.match(r"(\s*)\(INSTANCE u_gl\s*$", l)
                end = m and m[1] + ")"
            elif l.rstrip() == end:
                break
            elif m := re.match(r"\s*\((\S+) \(T0 (\d+)\) \(T1 (\d+)\).*\(TC (\d+)\)\)", l):
                g.write(f"{m[1].replace(chr(92), '')} {int(m[4]) / CYCLES:.6g} {int(m[3]) / (int(m[2]) + int(m[3])):.4g}\n")
    (work / f"{name}.saif").unlink()
stage = "6_final" if (run / "results/asap7/hbf_ecc_dec/base/6_final.odb").exists() else "4_cts"
out = subprocess.run(["docker", "run", "--rm", "--memory", "2000m", "--cpus", "1", "-e", f"STAGE={stage}", "-v", f"{run}:/work:ro", "-v", f"{run}/src:/proj:ro",
                      "-v", f"{act}:/act:ro", "-v", f"{HERE}:/here:ro", os.environ.get("ORFS_IMAGE", "openroad/orfs:latest"),
                      "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad", "-exit", "-no_init", "-no_splash", "/here/power_layout.tcl"],
                     capture_output=True, text=True).stdout
(work / "sta.log").write_text(out)
result["stage"] = stage
for block in out.split("POWER ")[1:]:
    name = block.split()[0]
    mw = {}
    for k in ("Sequential", "Combinational", "Clock", "Total"):
        m = re.search(rf"^{k}\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)", block, re.M)
        mw[k.lower()] = round(1e3 * float(m[4]), 3)
    mw["leakage"] = round(1e3 * float(re.search(r"^Total\s+\S+\s+\S+\s+(\S+)", block, re.M)[1]), 4)
    words = result["traffic"].get(name, {}).get("words", 0) / CYCLES
    if words:
        mw["pj_per_word"] = round(mw["total"] / words, 2)               # mW at 1 GHz = pJ per cycle
    result[name + "_mw"] = mw
    print(name, mw)
for name in CASES:
    m = re.search(rf"ACTIVITY {re.escape(name)} nets (\d+) known, (\d+)", out)
    result["traffic"][name]["nets_counted"], result["traffic"][name]["nets_left_to_the_tool"] = int(m[1]), int(m[2])
(work / "power_layout.json").write_text(json.dumps(result, indent=1) + "\n")
