#!/usr/bin/env python3
"""Do simulation and synthesis read hbf_boot and hbf_therm alike?

  python tb/hbf_boot/as_read.py             both circuits; CASE as in run.py. ONLY=hbf_therm: this one
  TRAP=1 python tb/hbf_boot/as_read.py      proof that a difference is seen: the index [i] of a loop is written [4'(i)] in a copy

A cast keeps the sign, so with an int i the index x[4'(i)] is -8 for i = 8: the simulator takes element 8, the front end of the synthesis an
undefined value, and the logic is gone without a warning. A proof that the netlist fits the RTL reads it with the same front end and does
not find it either. So the circuits as yosys reads them (flattened and optimised, no cells of a library) take the place of the RTL in a copy
of the benches. The RTL runs beside them on the same inputs, and the registers are compared at every clock: those with a reset, and in a
second run in which all registers start at 0 the others, too.  -> results/hbf_boot_as_read.json. As for the registers and logs, tb/hbf_csr.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from run import SRC, digest

ROOT = Path(__file__).resolve().parents[2]
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_boot")) / "as_read"
KEPT = ROOT / "results/hbf_boot_as_read.json"
# circuit: (kind of test, its parameters, the tests)
TESTS = {"hbf_therm": ("therm", "", "states|arithmetic|periods"),
         "hbf_boot": ("boot", "PL_LG=4 BLK_LG=3 LB_W=3 SPARES=2", "first_start|service|warm|damage|levels|foreign|half_a_stop|silent$")}
FILES = {"hbf_therm": [f for f in SRC["tb_hbf_therm"] if f.startswith("rtl/")],
         "hbf_boot": [f for f in SRC["tb_hbf_boot"] if re.search(r"/(bch_\w+|hbf_pkg|hbf_mgt_pkg|hbf_boot\w*)\.sv$", f)]}
TRAP = {"hbf_therm": ("rtl/hbf/hbf_therm.sv", "part = {rest[15:0], quo[31]}", "part = {rest[15:0], quo[5'(LEAK_LG + 22)]}"),
        "hbf_boot": ("rtl/hbf/hbf_boot_io.sv", "look_n += 5'(look[i])", "look_n += 5'(look[4'(i)])")}
QUIET = "".join(f"/* verilator lint_off {w} */\n" for w in "WIDTH UNOPTFLAT SYNCASYNCNET UNUSED UNDRIVEN DECLFILENAME VARHIDDEN PROCASSINIT "
                "CASEOVERLAP CASEINCOMPLETE CASEX PINMISSING MULTIDRIVEN UNSIGNED CMPCONST".split())
SCRIPT = """read_slang -D SYNTHESIS --compat=vcs --ignore-assertions --top {top} {params} {files}
hierarchy -check -top {top}
proc; flatten; opt_clean
opt; memory_collect; memory_map; opt; wreduce; peepopt; opt; bwmuxmap; opt_clean
rename {top} {top}_gl
write_json {top}_gl.json
write_verilog -noattr {top}_gl.v
"""


def netlist(top, sizes):
    """The circuit as the synthesis reads it: Verilog, and its registers {with a reset?: [(name, bits)]}."""
    params = " ".join(f"-G {k}={v}" for k, v in sizes.items())
    (WORK / f"{top}.ys").write_text(SCRIPT.format(top=top, params=params, files=" ".join(FILES[top])))
    subprocess.run(["docker", "run", "--rm", "--name", f"boot_as_read_{os.getpid()}", "--memory", "2g", "--cpu-shares", os.environ.get("SHARES", "1024"),
                    "-v", f"{WORK}:/w", "-w", "/w", os.environ.get("ORFS_IMAGE", "openroad/orfs:latest"), "bash", "-c",
                    f"source /OpenROAD-flow-scripts/env.sh > /dev/null 2>&1; yosys -q -m slang {top}.ys"], check=True)
    net = json.loads((WORK / f"{top}_gl.json").read_text())["modules"][f"{top}_gl"]
    drive = {b: c["type"] in ("$adff", "$adffe", "$aldff", "$aldffe", "$dffsr", "$dffsre")
             for c in net["cells"].values() if re.fullmatch(r"\$\w*dff\w*", c["type"]) for b in c["connections"]["Q"]}
    assert not any("latch" in c["type"] or c["type"].startswith("$mem") for c in net["cells"].values()), f"{top}: latch or memory"
    names = {True: [], False: []}
    for name, n in net["netnames"].items():
        bits = [b for b in n["bits"] if isinstance(b, int)]
        if bits and "x" not in n["bits"] and not n["hide_name"] and "$" not in name and all(b in drive for b in bits):
            names[all(drive[b] for b in bits)].append((name, len(n["bits"])))
    return (WORK / f"{top}_gl.v").read_text(), names


def both(top, bench, given):
    """<top>.sv of the copy: the RTL under another name, the netlist, and a module with the old name that holds the two."""
    path = WORK / f"rtl/hbf/{top}.sv"
    text = path.read_text()
    begin = re.search(rf"^module {top}\b", text, re.M).start()
    head = text[begin:re.compile(r"^\);", re.M).search(text, begin).end()]
    params = re.findall(r"^ *parameter .*?(\w+) *=", head, re.M)
    outs = re.findall(r"^ *output +(?:logic|wire) +(.*?) *(\w+) *,? *(?://.*)?$", head, re.M)
    typed = re.findall(r"^ *output +(\w+_t) +(\w+) *,? *(?://.*)?$", head, re.M)
    assert len(outs) + len(typed) == len(re.findall(r"^ *output\b", head, re.M)), "a port that is not understood"
    sizes = {**dict(re.findall(r"^ *parameter int (\w+) *= (\d+)", bench, re.M)), **given}
    gl, names = netlist(top, {p: sizes[p] for p in params if p in sizes})
    inside = lambda n: n if re.fullmatch(r"\w+", n) else f"\\{n} "
    look = lambda names: "".join(f"        if ({w}'(u_rtl.{n}) != u_gl.{inside(n)}) "
                                 f'$error("AS_READ {top}.{n}: RTL %h, synthesis %h", u_rtl.{n}, u_gl.{inside(n)});\n' for n, w in names)
    path.write_text(re.sub(rf"^module {top}\b", f"module {top}_rtl", text, flags=re.M) + "\n" + "".join([
        head.replace("import ", "/* verilator lint_off DECLFILENAME */ import ", 1), "\n", QUIET,
        *(f"    {'logic ' if not t or t[0] == '[' else ''}{t} beside_{n};\n" for t, n in outs + typed),
        f"    {top}_rtl {f'#({chr(44).join(f'.{p}({p})' for p in params)}) ' if params else ''}u_rtl (.*", *(f", .{n}(beside_{n})" for _, n in outs + typed), ");\n",
        f"    {top}_gl u_gl (.*);\n    logic every;\n    initial every = $test$plusargs(\"every\") != 0;\n",
        "    always @(negedge clk) if (rst_n) begin\n", look(names[True]), "    end\n",
        "    always @(negedge clk) if (rst_n && every) begin\n", look(names[False]), "    end\nendmodule\n"]) + gl)
    return len(names[True]), len(names[False])


def main():
    trap, bad = os.environ.get("TRAP"), False
    rows = json.loads(KEPT.read_text()) if KEPT.exists() else {}
    for top in [os.environ["ONLY"]] if "ONLY" in os.environ else TESTS:
        kind, params, case = TESTS[top]
        shutil.rmtree(WORK, ignore_errors=True)
        for f in {f for s in ("tb_hbf_boot", "tb_hbf_therm") for f in SRC[s] if f.startswith("rtl/")}:
            (WORK / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / f, WORK / f)
        for d in ("tb/hbf_boot", "tb/hbf"):
            shutil.copytree(ROOT / d, WORK / d, ignore=shutil.ignore_patterns("__pycache__"))
        (WORK / "results").mkdir()
        if trap:
            f, old, new = TRAP[top]
            text = (WORK / f).read_text()
            assert text.count(old) == 1, old
            (WORK / f).write_text(text.replace(old, new))
        count = both(top, (WORK / f"tb/hbf_boot/tb_{top}.sv").read_text(), dict(a.split("=") for a in params.split()))
        print(top, "registers with and without a reset:", count, flush=True)
        for plus in ("", "+every +verilator+rand+reset+0"):
            p = subprocess.run([sys.executable, str(WORK / "tb/hbf_boot/run.py"), kind, *params.split()], cwd=WORK, capture_output=True, text=True,
                               env={"JOBS": "1", "CASE": case, **os.environ, "BUILD_ROOT": str(WORK / "build"), "KEEP": "1", "PLUS": plus})
            out = p.stdout + p.stderr
            (WORK.parent / f"as_read_{top}{'_every' if plus else ''}.log").write_text(out)
            n = [sum(int(x) for x in re.findall(rf"\b{w}=(\d+)", out)) for w in ("PASS", "FAIL")]
            differ = sorted(set(re.findall(r"AS_READ (\S+?):", out)))
            bad |= p.returncode != 0
            print(top, plus, "passed", n[0], "failed", n[1], "differ", differ[:6], "" if sum(n) else out[-1500:], flush=True)
            if not trap and "CASE" not in os.environ:
                rows[" ".join([f"{top}: python tb/hbf_boot/as_read.py", *(["(all registers from 0)"] if plus else [])])] = {
                    "tests": f"{kind} {params}: {case}", "passed": n[0], "failed": n[1], "registers_compared": count[0] + (count[1] if plus else 0), "differ": differ,
                    "sources": digest([ROOT / f for f in FILES[top]])}
                KEPT.write_text("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(rows[k])}" for k in sorted(rows)) + "\n}\n")
        shutil.rmtree(WORK, ignore_errors=True)
    sys.exit(bad)


if __name__ == "__main__":
    main()
