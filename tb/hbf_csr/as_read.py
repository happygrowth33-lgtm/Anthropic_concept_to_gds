"""Do simulation and synthesis read the RTL alike?

  python tb/hbf_csr/as_read.py PARAM=value ...      all groups of tests; KINDS="cmd log" only these, CASE and SEED as in run.py
  TRAP=1 python tb/hbf_csr/as_read.py PL_LG=4       proof that the check sees it: one index is written so that they differ

Some lines mean one thing to the simulator and another to the front end of the synthesis. The index x[4'(i)] with an int i is -8 for
i = 8, as a cast keeps the sign: the simulator takes element 8, the synthesis an undefined value, and the logic is gone without a warning.
The proof that a netlist fits its RTL does not find it either, because it reads the RTL with the same front end. So hbf_route, hbf_csr
and hbf_log as yosys reads them (sizes of the bench, flattened and optimised, no cells of a library) take the place of the RTL in a copy of
the bench. The RTL runs beside them on the same inputs, and their registers are compared at every clock: those with a reset, and
in a second run in which all registers start at 0 the others, too.  -> results/hbf_csr_as_read.json
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from run import RTL, made_from

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_csr")) / "as_read"
KEPT = ROOT / "results/hbf_csr_as_read.json"
TOPS = ("hbf_route", "hbf_csr", "hbf_log")
TRAP = ("hbf_csr_job.sv", "if (left[i]) pick = 4'(i);", "if (left[4'(i)]) pick = 4'(i);")
QUIET = "".join(f"/* verilator lint_off {w} */\n" for w in "WIDTH UNOPTFLAT SYNCASYNCNET UNUSED UNDRIVEN DECLFILENAME VARHIDDEN PROCASSINIT "
                "CASEOVERLAP CASEINCOMPLETE CASEX PINMISSING MULTIDRIVEN UNSIGNED CMPCONST".split())
IMAGE = os.environ.get("ORFS_IMAGE", "openroad/orfs:latest")
SCRIPT = """read_slang -D SYNTHESIS --compat=vcs --ignore-assertions --top {top} {params} {files}
hierarchy -check -top {top}
proc; flatten; opt_clean
write_json {top}_raw.json
opt; memory_collect; memory_map; opt; wreduce; peepopt; opt; bwmuxmap; opt_clean
rename {top} {top}_gl
write_json {top}_gl.json
write_verilog -noattr {top}_gl.v
"""


def copy():
    """Sources and tests; the bench looks into the RTL beside the netlist and sets the registers of both."""
    shutil.rmtree(WORK, ignore_errors=True)
    (WORK / "rtl/hbf").mkdir(parents=True)
    (WORK / "results").mkdir()
    for f in RTL:
        shutil.copy(ROOT / f"rtl/hbf/{f}.sv", WORK / "rtl/hbf")
    shutil.copy(ROOT / "rtl/ram_1r1w.sv", WORK / "rtl")
    shutil.copytree(HERE, WORK / "tb/hbf_csr", ignore=shutil.ignore_patterns("__pycache__"))
    if os.environ.get("TRAP"):
        change(WORK / "rtl/hbf" / TRAP[0], [TRAP[1:]])
    bench = WORK / "tb/hbf_csr/tb_hbf_csr.sv"
    text = bench.read_text()
    sets = re.findall(r"^ *u_log\.(\w+) *= .*;$", text, re.M)
    text = re.sub(r"^( *)u_log\.(\w+ *= .*;)$", r"\1u_log.u_rtl.\2 u_log.u_gl.\2", text, flags=re.M)
    text, n = re.subn(r"\bu_csr\.(?=\w)", "u_csr.u_rtl.", text)
    assert n and sets, "the bench looks nowhere into the modules any more"
    bench.write_text(text)
    return text


def change(path, pairs):
    text = path.read_text()
    for old, new in pairs:
        assert text.count(old) == 1, f"{path.name}: {old}"
        text = text.replace(old, new)
    path.write_text(text)


def netlist(top, sizes):
    """The module as the synthesis reads it: Verilog, its registers {with a reset?: [(name, bits)]}, and undefined bits that are used."""
    params = " ".join(f"-G {k}={v}" for k, v in sizes.items())
    (WORK / f"{top}.ys").write_text(SCRIPT.format(top=top, params=params, files=" ".join(f"rtl/hbf/{f}.sv" for f in RTL)))
    subprocess.run(["docker", "run", "--rm", "--memory", "1500m", "--cpu-shares", os.environ.get("SHARES", "1024"), "-v", f"{WORK}:/w", "-w", "/w",
                    IMAGE, "bash", "-c", f"source /OpenROAD-flow-scripts/env.sh > /dev/null 2>&1; yosys -q -m slang {top}.ys"], check=True)
    net = json.loads((WORK / f"{top}_gl.json").read_text())["modules"][f"{top}_gl"]
    drive = {b: c["type"] in ("$adff", "$adffe", "$aldff", "$aldffe", "$dffsr", "$dffsre")
             for c in net["cells"].values() if re.fullmatch(r"\$\w*dff\w*", c["type"]) for b in c["connections"]["Q"]}
    assert not any("latch" in c["type"] or c["type"].startswith("$mem") for c in net["cells"].values()), f"{top}: latch or memory"
    # Undefined operands before anything is optimised. This finds not all of them: "if (x)" is gone already here, only the comparison shows
    # it. An undefined value behind a selection is one that nobody may ask for (a table with 3 places); that, too, the comparison would show.
    raw = json.loads((WORK / f"{top}_raw.json").read_text())["modules"][top]
    undefined = [f"{top}: {c['type']}.{port} from {c['attributes'].get('src')}"
                 for c in raw["cells"].values() for port, bits in c["connections"].items()
                 if "x" in bits and not (c["type"] in ("$mux", "$pmux", "$bmux") and port in "AB") and (c["type"], port) != ("$memrd_v2", "CLK")]
    names = {True: [], False: []}
    for name, n in net["netnames"].items():
        bits = [b for b in n["bits"] if isinstance(b, int)]
        if bits and "x" not in n["bits"] and not n["hide_name"] and "$" not in name and all(b in drive for b in bits):
            names[all(drive[b] for b in bits)].append((name, len(n["bits"])))    # bits that nobody reads (WLAST) are gone
    return (WORK / f"{top}_gl.v").read_text(), names, undefined


def wrap(top, sizes):
    """<top>.sv of the copy: the RTL under another name, the netlist, and a module with the old name that holds both."""
    path = WORK / f"rtl/hbf/{top}.sv"
    text = path.read_text()
    begin = re.search(rf"^module {top}\b", text, re.M).start()
    head = text[begin:re.compile(r"^\);", re.M).search(text, begin).end()]
    params = re.findall(r"^ *parameter .*?(\w+) *=", head, re.M)
    outs = re.findall(r"^ *output +(?:logic|wire) +(.*?) *(\w+) *,? *(?://.*)?$", head, re.M)
    assert len(outs) == len(re.findall(r"^ *output\b", head, re.M))
    gl, names, undefined = netlist(top, {p: sizes[p] for p in params if p in sizes})
    cleared, others = names[True], names[False]
    inside = lambda n: n if re.fullmatch(r"\w+", n) else f"\\{n} "
    look = lambda names: "".join(f"        if ({w}'(u_rtl.{n}) != u_gl.{inside(n)}) "
                                 f'$error("AS_READ {top}.{n}: RTL %h, synthesis %h", u_rtl.{n}, u_gl.{inside(n)});\n' for n, w in names)
    both = [head.replace("import ", "/* verilator lint_off DECLFILENAME */ import ", 1), "\n", QUIET,
            *(f"    {'logic ' if not t or t[0] == '[' else ''}{t} beside_{n};\n" for t, n in outs),
            f"    {top}_rtl #({', '.join(f'.{p}({p})' for p in params)}) u_rtl (.*", *(f", .{n}(beside_{n})" for _, n in outs), ");\n",
            f"    {top}_gl u_gl (.*);\n    logic every;\n    initial every = $test$plusargs(\"every\") != 0;\n",
            "    always @(negedge clk) if (rst_n) begin\n", look(cleared), "    end\n",
            "    always @(negedge clk) if (rst_n && every) begin\n", look(others), "    end\nendmodule\n"]
    path.write_text(re.sub(rf"^module {top}\b", f"module {top}_rtl", text, flags=re.M) + "\n" + "".join(both) + gl)
    return len(cleared), len(others), undefined


def main():
    given = dict(a.split("=") for a in sys.argv[1:])
    bench = copy()
    sizes = {**dict(re.findall(r"^ *parameter int (\w+) *= (\d+)", bench, re.M)), **given}
    count = {top: wrap(top, sizes) for top in TOPS}
    undefined = [u for n in count.values() for u in n[2]]
    print("registers with and without a reset:", {t: n[:2] for t, n in count.items()}, "undefined bits in use:", undefined[:20], flush=True)
    rows = json.loads(KEPT.read_text()) if KEPT.exists() else {}
    bad = bool(undefined)
    for kind in os.environ.get("KINDS", "route cmd regs log all").split():
        for plus in ("", "+every +verilator+rand+reset+0"):
            p = subprocess.run([sys.executable, str(WORK / "tb/hbf_csr/run.py"), kind, *sys.argv[1:]], cwd=WORK, capture_output=True, text=True,
                               env={"JOBS": "1", **os.environ, "BUILD_ROOT": str(WORK / "build"), "KEEP": "1", "PLUS": plus})
            out = p.stdout + p.stderr
            (WORK / f"{kind}{'_every' if plus else ''}.log").write_text(out)
            n = [sum(int(x) for x in re.findall(rf"\b{w}=(\d+)", out)) for w in ("PASS", "FAIL")]
            differ = sorted(set(re.findall(r"AS_READ (\S+?):", out)))
            bad |= p.returncode != 0
            print(kind, plus, "passed", n[0], "failed", n[1], "differ", differ[:6], "" if n[0] else out[-1500:], flush=True)
            if not os.environ.get("TRAP") and not os.environ.get("CASE"):
                rows[" ".join([kind, *sys.argv[1:], *(["all registers from 0"] if plus else [])])] = {
                    "passed": n[0], "failed": n[1], "differ": differ, "undefined": len(undefined), "sources": made_from(kind),
                    "registers": sum(a + (b if plus else 0) for a, b, _ in count.values())}
                KEPT.write_text("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(rows[k])}" for k in sorted(rows)) + "\n}\n")
    sys.exit(bad)


if __name__ == "__main__":
    main()
