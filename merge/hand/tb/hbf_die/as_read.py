"""The die level as the synthesis reads it, for run.py with AS_READ=1.

A simulator and the front end of a synthesis can understand one line differently, and a comparison of two netlists that went through the same
front end does not see it. So the tests run once with what yosys has read: hbf_base_die with all that belongs to this level, and hbf_sbreg_host,
written out as Verilog before any gate is chosen. Flash channel, link core and adapter stay outside, as black boxes. In the layout these know
no parameters (macro SIZE in hbf_base_die_ch): here they keep them, because the bench has other times and sizes than the layout.

  READER=docker (default)   yosys of the image openroad/orfs, the one that flow/run_orfs.sh uses
  READER=<program>          another yosys that knows read_slang
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = "/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys"
BOXES = ["ucie_adapter_wrap", "hbf_link_dev", "hbf_channel"]
PARTS = {"hbf_base_die": {}, "hbf_sbreg_host": {"LIMIT": "REG_LIMIT"}}  # parameters that have another name in tb_die


def parameters(text):
    """Name -> default of every `parameter int` of a module."""
    return {n: v.replace("_", "") for n, v in re.findall(r"parameter int\s+(\w+)\s*=\s*([\d_]+)", text)}


def header(text, name):
    """From what stands before `module` (imports of the file) to the end of the port list."""
    return text[:text.index("\n);", text.index(f"module {name}")) + 3]


def netlists(files, boxes, params, folder):
    """files: all of this level with its packages, boxes: files whose ports are enough. Returns the files to simulate in place of `files`."""
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    bench = {**parameters((HERE / "tb_die.sv").read_text()), **params}
    names = []
    for f in [*boxes, *files]:
        text = f.read_text().replace("`define SIZE(p)\n", "`define SIZE(p) #p\n")
        (folder / f.name).write_text(header(text, f.stem) + "\nendmodule\n" if f in boxes and f.stem in BOXES else text)
        names.append(f.name)
    out = []
    for top, other in PARTS.items():
        text = next(f for f in files if f.stem == top).read_text()
        values = {n: bench[other.get(n, n)] for n in parameters(text) if other.get(n, n) in bench}
        (folder / f"{top}.ys").write_text(
            f"read_slang -D SYNTHESIS --keep-hierarchy --compat=vcs --ignore-assertions --top {top} "
            + " ".join(f"-G {n}={v}" for n, v in values.items()) + "".join(f" --blackboxed-module {b}" for b in BOXES) + f" {' '.join(names)}\n"
            f"hierarchy -check -top {top}\nproc\nopt_clean\nrename {top} {top}_gl\nbwmuxmap\nopt_clean\nstat -top {top}_gl\nwrite_verilog -noattr {top}_gl.v\n")
        tool = os.environ.get("READER", "docker")
        if tool == "docker":
            cmd = ["docker", "run", "--rm", "--name", f"die_read_{os.getpid()}", "--memory", "1500m", "-v", f"{folder}:/w", "-w", "/w", "openroad/orfs:latest",
                   "bash", "-c",
                   f"if {TOOL} -m slang -V >/dev/null 2>&1; then {TOOL} -m slang {top}.ys; else {TOOL} {top}.ys; fi"]
        else:
            cmd = [tool, f"{top}.ys"]
        p = subprocess.run(cmd, cwd=folder, capture_output=True, text=True)
        (folder / f"{top}.log").write_text(p.stdout + p.stderr)
        assert p.returncode == 0 and (folder / f"{top}_gl.v").exists(), f"reading of {top} failed: {folder}/{top}.log"
        # the bench finds the module it knows; with other parameters than those that were read it is not built
        wrong = " || ".join(f"{n} != {v}" for n, v in values.items())
        (folder / f"{top}_read.sv").write_text(
            f"{header(text, top)}\n    if ({wrong}) $error(\"read with other parameters\");\n    {top}_gl u_gl (.*);\nendmodule\n`default_nettype wire\n")
        gl = folder / f"{top}_gl.v"
        rules = ("WIDTH", "UNOPTFLAT", "PINMISSING", "CASEOVERLAP", "CASEINCOMPLETE", "MULTIDRIVEN", "SYNCASYNCNET", "ASCRANGE")
        gl.write_text(" ".join(f"/* verilator lint_off {r} */" for r in rules) + "\n" + gl.read_text())
        out += [gl, folder / f"{top}_read.sv"]
    return out
