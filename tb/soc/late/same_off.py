#!/usr/bin/env python3
"""same_off.py: proof that the circuits with cfg_ahead do in every cycle what they did before, as long as cfg_ahead is 0.

    OLD=<folder rtl of today>  NEW=<folder rtl with cfg_ahead>  python tb/soc/late/same_off.py [block ...] [faults]

The two versions of a block stand in one circuit with common inputs; cfg_ahead is 0 for the new one, every other new input is free. yosys (slang front end) reads
both, abc proves by induction over pairs of signals that no output ever differs, from a common state of all registers on. The blocks are proved from the inside out:
a changed inner block is cut out on both sides, behind a frame that gives it the ports of the old one and compares its cfg_ahead with 0, because the proof one step
further in is good for 0 alone; its new outputs are free inputs. Unchanged inner blocks are cut out as they are: their outputs are common inputs, their inputs are compared.
With `faults` one fault is planted in every block; then the answer has to be DIFFERENT. YOSYS and ABC name the programs.
"""
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

E = os.environ
OLD, NEW = Path(E["OLD"]).resolve(), Path(E["NEW"]).resolve()
YOSYS = E.get("YOSYS", "yosys")
ABC = E.get("ABC", YOSYS + "-abc")
WORK = Path(E.get("WORK", "build/late/same")).resolve()
PKG = "engine/eng_pkg.sv "
SMALL = PKG + "engine/eng_fifo.sv npu_ramfifo.sv npu/npu_link_tx.sv engine/eng_join.sv "
# files; changed inner blocks behind a frame; other blocks that are cut out; the file with the fault, its text, the text with the fault
BLOCKS = {
    "weight_stage_ctl": (PKG + "weight_stage_ctl.sv", "", "", "weight_stage_ctl.sv", "far  <= cfg_ahead != '0 && lead", "far  <= lead"),
    "weight_stage": (PKG + "weight_stage.sv", "weight_stage_ctl", "eng_fifo npu_ramfifo", "weight_stage.sv", "assign {cfg_ahead, ev_all} = '0;", "assign {cfg_ahead, ev_all} = {1'b0, tk_valid, 1'b0};"),
    "eng_xnet": (SMALL + "engine/eng_xnet.sv", "", "", "engine/eng_xnet.sv", ".i_valid(cm_v_o && cm_op_o == RJ)", ".i_valid(cm_v_o && cm_op_o == RJ && !gn_i)"),
    "npu_mid_core": (SMALL + "npu/npu_mid_copy.sv npu/npu_mid_core.sv", "weight_stage_ctl eng_xnet", "eng_gather eng_out ram_1r1w", "npu/npu_mid_core.sv", "assign {cfg_ahead, cfg_ring, cfg_s32,", "assign {cfg_ring, cfg_ahead, cfg_s32,"),
    "npu_strip": (SMALL + "npu/npu_strip.sv", "npu_mid_core", "npu_spine npu_edge_a npu_edge_b npu_hbm_end npu_act_seg mac_tile_fp4_core", "npu/npu_strip.sv", ".clk(ck_m), .rst_n(rn_m), .*);", ".clk(ck_m), .rst_n(rn_m), .cfg_i({cfg_i[CF_W-2:0], 1'b0}), .*);"),
    "npu_channel": (SMALL + "npu/npu_channel.sv", "npu_strip", "npu_flash_end", "npu/npu_channel.sv", ".dm_o(dm), .*);", ".dm_o(dm), .cfg_i({cfg_i[CF_W-2:0], 1'b0}), .*);"),
    "eng_channel": (SMALL + "engine/eng_channel.sv", "npu_strip", "npu_rd_core", "engine/eng_channel.sv", ".cfg_i({cfg_ahead, cfg_ring,", ".cfg_i({cfg_ring, cfg_ahead,"),
    "expert_engine": (SMALL + "engine/expert_engine.sv", "eng_channel", "npu_disp ram_1r1w", "engine/expert_engine.sv", ".cfg_pages, .cfg_ahead,", ".cfg_pages, .cfg_ahead(cfg_ahead ^ 2'(gn[i])),"),
}
PORT = re.compile(r"^\s*(input|output)\s+(?:wire|logic)\s*((?:\[[^\]]*\])*)\s*([\w, ]+?),?\s*$", re.M)


def head(root, name):
    """The ports of a module, without comments."""
    for f in sorted(root.rglob("*.sv")):
        if m := re.search(rf"^module {name}\b.*?^\);", f.read_text(), re.S | re.M):
            return re.sub(r"[ \t]*//[^\n]*", "", m.group(0))
    sys.exit(f"{name} not found in {root}")


def ports(h):
    return [(way, width, n.strip()) for way, width, names in PORT.findall(h[h.index("\n"):]) for n in names.split(",") if n.strip()]


def pars(h):
    return re.findall(r"^\s*parameter int (\w+)", h, re.M)


def news(name):
    """New ports of a changed block: inputs, outputs."""
    was = {p[2] for p in ports(head(OLD, name))}
    now = [p for p in ports(head(NEW, name)) if p[2] not in was]
    assert was <= {p[2] for p in ports(head(NEW, name))}
    return [p[2] for p in now if p[0] == "input"], [p[2] for p in now if p[0] == "output"]


def frame(name, side):
    """The block with its ports, in it a box with the ports of the old one; what is new goes to boxes of its own, so that both sides have the same cut wires."""
    h, old = head(NEW if side == "new" else OLD, name), head(OLD, name)
    into, out = news(name)
    assert set(into) <= {"cfg_ahead", "ev_all", "gn_i", "first"} and set(out) <= {"gn_o"}, (into, out)
    bus = any(p[2] == "cfg_i" for p in ports(old))
    con = [f".{p[2]}({p[2]})" for p in ports(old) if p[2] not in ("cfg_i", "cfg_o")]
    cf = "$bits(cfg_i) - 2" if side == "new" else "$bits(cfg_i)"
    body = ""
    if bus:
        con += [f".cfg_i(cfg_i[{cf}-1:0])", f".cfg_o(cfg_o[{cf}-1:0])"]
        body += "    assign cfg_o[$bits(cfg_i)-1 -: 2] = '0;     // the block itself is proved to do so\n" if side == "new" else ""
    zero = "2'd0" if side == "old" else "cfg_ahead" if "cfg_ahead" in into else "cfg_i[$bits(cfg_i)-1 -: 2]" if bus else "2'd0"
    free = "gn_o" if side == "new" and out else ""
    body += f"    {name}_box #({', '.join(f'.{p}({p})' for p in pars(old))}) u_box ({', '.join(con)});\n    zero_box u_zero (.z({zero}));\n    free_box u_free (.y({free}));\n"
    return f"{h}\n{body}endmodule\n", old.replace(f"module {name}", f"module {name}_box", 1) + "\nendmodule\n"


def pair(block, side):
    """The block under a common head: the old ports, free wires for the new inputs, the upper bits of the settings on their way out."""
    h = head(OLD, block)
    into, out = news(block)
    bus = any(p[2] == "cfg_i" for p in ports(h))
    top = h.replace(f"module {block}", "module pair", 1)
    top = top[:top.rindex(")")].rstrip() + ",\n    input  wire  [7:0] x_free,\n    output logic [1:0] x_top\n);"
    ties = []
    if side == "new":
        ties = [f".{n}({dict(cfg_ahead=chr(50) + chr(39) + 'd0', ev_all='x_free[0]', gn_i='x_free[1]', first='x_free[2]')[n]})" for n in into] + [f".{n}()" for n in out]
        ties += [".cfg_i({2'd0, cfg_i})", ".cfg_o({x_top, cfg_o})"] if bus else []
    fix = "" if side == "new" and bus else "    assign x_top = '0;\n"
    return f"{top}\n{fix}    {block} #({', '.join(f'.{p}({p})' for p in pars(h))}) u ({', '.join(['.*'] + ties)});\nendmodule\n"


def prove(block, fault):
    files, inner, box, where, good, bad = BLOCKS[block]
    d = WORK / (block + "_fault" * fault)
    again = bool(os.environ.get("REUSE")) and (d / "both.aig").exists()     # the solver alone, on the circuits that Yosys has written before
    if not again:
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
    s = ["plugin -i slang"]
    for side, root in (("old", OLD), ("new", NEW)):
        src = [root / f for f in files.split() if (root / f).exists()]
        if fault and side == "new":
            t = (root / where).read_text()
            assert t.count(good) == 1, (block, t.count(good))
            (d / Path(where).name).write_text(t.replace(good, bad))
            src[src.index(root / where)] = d / Path(where).name
        boxes = [head(root, n) + "\nendmodule\n" for n in box.split()] + ["module zero_box (input wire [1:0] z);\nendmodule\n", "module free_box (output wire y);\nendmodule\n"]
        frames = []
        for n in inner.split():
            f, b = frame(n, side)
            frames.append(f)
            boxes.append(b)
        (d / f"{side}_box.sv").write_text("`default_nettype none\n" + "\n".join(boxes + frames))
        (d / f"{side}.sv").write_text("`default_nettype none\n" + pair(block, side))
        cut = box.split() + [f"{n}_box" for n in inner.split()] + ["zero_box", "free_box"]
        s += [f"read_slang --top pair --std latest --unroll-limit 200000 -D SYNTHESIS {' '.join(map(str, src))} {d}/{side}_box.sv {d}/{side}.sv " + " ".join(f"--blackboxed-module {x}" for x in cut),
              "hierarchy -check -top pair", *(f"setattr -set keep 1 t:*{x}*" for x in cut), "proc", "flatten", "async2sync", "opt_clean", "memory -nordff -nomap", "memory_map", "expose -evert " + " ".join(f"t:*{x}*" for x in cut) if inner or box else "",
              "opt -full", "opt_clean -purge", f"rename pair {side}", f"write_rtlil {d}/{side}.il", "design -reset"]
    s += [f"read_rtlil {d}/old.il", f"read_rtlil {d}/new.il", "miter -equiv -flatten old new both", "hierarchy -top both", "opt -full", "setundef -undriven -zero", "simplemap", "techmap", "opt -fast",
          "dffunmap", "simplemap", "opt_expr", "opt_clean", "setundef -undriven -init -zero", "aigmap", "opt_clean -purge", f"write_aiger -zinit {d}/both.aig"]
    (d / "run.ys").write_text("\n".join(x for x in s if x) + "\n")
    t0 = time.time()
    r = None if again else subprocess.run([YOSYS, "-Q", "-l", str(d / "log.txt"), "-s", str(d / "run.ys")], capture_output=True, text=True)
    if r and r.returncode:
        print(f"{block}: yosys failed, see {d}/log.txt\n" + (r.stderr or r.stdout)[-900:], flush=True)
        return False
    for side in ("old", "new"):                         # the comparison of cfg_ahead with 0 at every inner block must really be there
        n = len(set(re.findall(r"wire .*output \d+ (\S*u_zero\S*)", (d / f"{side}.il").read_text())))
        if bool(n) != bool(inner):
            print(f"{block}: {n} comparisons of cfg_ahead in {side}.il", flush=True)
            return False
    a = subprocess.run([ABC, "-c", f"read_aiger {d}/both.aig; print_stats; " + ("bmc3 -F 8 -T 300" if fault else "lcorr; print_stats; scorr; print_stats; dprove -T 600")], capture_output=True, text=True, cwd=d).stdout
    (d / "abc.txt").write_text(a)
    same = "UNSATISFIABLE" in a or "Networks are equivalent" in a
    size = re.findall(r"i/o =\s*(\d+).*?lat =\s*(\d+)\s+and =\s*(\d+)", a) or [("?",) * 3]
    text = (d / "log.txt").read_text()
    outs = len(re.findall(r"Creating miter cell", text)), len(re.findall(r"^\s*output ", (d / "both.aig").with_name("new.il").read_text(), re.M))
    ok = same != fault
    print(f"{block:17}{'equal in every cycle' if same else 'DIFFERENT' if 'not equivalent' in a or 'was asserted' in a or 'SATISFIABLE' in a else 'NO ANSWER'}{' (planted fault)' if fault else ''}: {size[0][1]} registers and {size[0][2]} gates in both, "
          f"{time.time() - t0:.0f} s{'' if ok else '   <-- NOT AS IT HAS TO BE'}", flush=True)
    return ok


if __name__ == "__main__":
    names = [x for x in sys.argv[1:] if x in BLOCKS] or list(BLOCKS)
    ok = [prove(b, False) for b in names] if "only" not in sys.argv else []
    if "faults" in sys.argv:                            # "only faults": the right circuits have been compared before
        ok += [prove(b, True) for b in names]
    print(f"{len(ok)} proofs, {ok.count(False)} not as they have to be")
    sys.exit(not all(ok))
