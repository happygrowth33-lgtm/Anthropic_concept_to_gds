"""same.py: proof that a changed block of the strip does in every cycle what the old one did, as long as nobody sends anything for a copy.

    python tb/soc/dma/same.py                     all blocks, each at product size, then one planted fault per block
    python tb/soc/dma/same.py npu_mid_core        one block; with faults behind it also its planted fault
    python tb/soc/dma/same.py npu_strip           the whole strip, with its pipeline registers (about ten times the work)
    python tb/soc/dma/same.py chan_port           what stands between the strip and its HBM port, with a DMA that gets no command

The old file (REV, the last commit before the DMA) and the new one stand in one circuit with common inputs. cu_k is 0 for the new one, everything else that is new
is free. Inner modules that have not changed are cut out: their outputs are common inputs, their inputs are compared. yosys (with the slang front end) reads both,
abc proves by induction over pairs of signals that the outputs are always equal, from a common state of all registers on. YOSYS and ABC name the programs.
chan_port is new, so it is compared with wires: from a reset on, with no command, every signal of the strip's HBM side has to pass in the same cycle, and nothing may go up
the strip or to the controller. What its memories give back is free, registers without a reset begin with 0."""
import os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(os.environ.get("ROOT") or Path(__file__).resolve().parents[3])
REV = os.environ.get("REV", "a5ead2c")
YOSYS = os.environ.get("YOSYS", "yosys")
ABC = os.environ.get("ABC", YOSYS + "-abc")
WORK = Path(os.environ.get("WORK", ROOT / "build/soc_dma/same"))
FIFO = "rtl/engine/eng_pkg.sv rtl/engine/eng_fifo.sv rtl/npu_ramfifo.sv rtl/npu/npu_link_tx.sv "
EDGES = "rtl/npu/npu_edge_a.sv rtl/npu/npu_edge_b.sv rtl/npu/npu_hbm_end.sv rtl/engine/eng_join.sv rtl/npu/npu_mid_core.sv "
# files, those that only the new one has, inner modules that are cut out, connections of the new one that differ
BLOCKS = dict(
    npu_edge_a=(FIFO + "rtl/npu/npu_edge_a.sv", "", "ram_1r1w npu_results",
                ".um_i({x_c, um_i}), .um_o({n_c, um_o}), .cu_k_i(3'd0), .cu_d_i(x_d), .dm_o(n_dm)", "assign dm_o = {285'd0, n_dm[42:0]};"),
    npu_edge_b=(FIFO + "rtl/npu/npu_edge_b.sv", "", "ram_1r1w npu_results eng_reduce",
                ".cu_k_i(3'd0), .hw_c_i(1'b0), .cu_k_o(), .cu_d_o(), .cs_i(x_c), .dm_o(n_dm)", "assign dm_o = {n_dm[327], 8'd0, n_dm[318:0]};"),
    npu_hbm_end=(FIFO + "rtl/npu/npu_hbm_end.sv", "", "ram_1r1w", ".dm({1'b0, x_c, dm[318:0]}), .fw_valid(), .fw_ready(x_1), .cu_k(3'd0), .cu_d(x_d), .cu_ready(), .cs()", ""),
    npu_mid_core=(FIFO + "rtl/engine/eng_join.sv rtl/npu/npu_mid_core.sv", "rtl/npu/npu_mid_copy.sv", "weight_stage_ctl eng_xnet eng_gather eng_out",
                  ".hw_c(), .cu_k_i(3'd0), .cu_d_i(x_d), .cu_k_o(), .cu_d_o(), .cs_i(x_c), .cs_o()", ""),
    npu_rd_core=(FIFO + "rtl/npu/npu_rd_lane.sv rtl/npu/npu_rd_core.sv", "rtl/npu/npu_wr_back.sv", "ram_1r1w hbf_rd_lane_ctl hbf_rd_lane_dp", ".cu_k(3'd0), .cu_d(x_d), .cs()", ""),
    npu_strip=(FIFO + EDGES + "rtl/npu/npu_spine.sv rtl/npu/npu_act_seg.sv rtl/npu/npu_strip.sv", "rtl/npu/npu_mid_copy.sv",
               "mac_tile_fp4_core ram_1r1w weight_stage_ctl eng_xnet eng_gather eng_out eng_reduce npu_results",
               ".fw_valid(), .fw_ready(x_1), .cu_k(3'd0), .cu_d(x_d), .cu_ready(), .cs(), .dm_o(n_dm)", "assign dm_o = {285'd0, n_dm[42:0]};"),
)
# something of the wires for copies reaches the old function: the proof has to find it
FAULT = dict(npu_edge_a=("f_pop  <= i_go;", "f_pop  <= i_go && !(cu_d_i[5] && i_valid);"), npu_edge_b=("hw_v_o <= hw_v_i;", "hw_v_o <= hw_v_i && !(cs_i == 8'h31);"),
             npu_hbm_end=("n    <= n + 5'(hw_v && !hw_m) - 5'(taken);", "n    <= n + 5'(hw_v && !hw_m && dm[326:319] != 8'h77) - 5'(taken);"),
             npu_mid_core=("assign pt_ready = st_rdy && (&fc_rdy) && !co_v;", "assign pt_ready = st_rdy && (&fc_rdy) && !(co_v || cs_i == 8'h13);"),
             npu_rd_core=(".wr_v_i(w_v[p])", ".wr_v_i(w_v[p] || w_k == 3'd0 && cu_d[7:0] == 8'h55)"))


def head(root, name):
    """The ports of a module, without comments."""
    for f in sorted((root / "rtl").rglob("*.sv")):
        if m := re.search(rf"^module {name}\b.*?^\);", f.read_text(), re.S | re.M):
            return re.sub(r"[ \t]*//[^\n]*", "", m.group(0))
    sys.exit(f"{name} not found")


def wrap(old, block, ties, more):
    h = head(old, block)
    par = re.findall(r"^\s*parameter int (\w+)", h, re.M)
    h = h.replace(f"module {block}", "module pair", 1)
    h = h[:h.rindex(")")].rstrip() + ",\n    input  wire  [7:0] x_c,\n    input  wire x_1,\n    input  wire  [127:0] x_d\n);"
    return ("`default_nettype none\n" + h + f"\n    logic [327:0] n_dm;\n    logic [7:0] n_c;\n    {more}\n    {block} #(" + ", ".join(f".{p}({p})" for p in par) +
            ") u (" + ", ".join([".*"] + ([ties] if ties else [])) + ");\nendmodule\n")


def prove(block, old, fault=False):
    files, plus, box, ties, more = BLOCKS[block]
    d = WORK / (block + "_fault" * fault)
    shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True)
    s = ["plugin -i slang"]
    for side, root in (("old", old), ("new", ROOT)):
        src = [root / f for f in (files + " " + (plus if side == "new" else "")).split()]
        if fault and side == "new":
            f = root / f"rtl/npu/{block}.sv"
            t = f.read_text(); assert t.count(FAULT[block][0]) == 1
            (d / f.name).write_text(t.replace(*FAULT[block]))
            src[src.index(f)] = d / f.name
        (d / f"{side}_box.sv").write_text("`default_nettype none\n" + "\n".join(head(root, n) + "\nendmodule\n" for n in box.split()))
        (d / f"{side}.sv").write_text(wrap(old, block, *((ties, more) if side == "new" else ("", ""))))
        s += [f"read_slang --top pair --std latest --unroll-limit 200000 -D SYNTHESIS {' '.join(map(str, src))} {d}/{side}_box.sv {d}/{side}.sv " + " ".join(f"--blackboxed-module {x}" for x in box.split()),
              "hierarchy -check -top pair", "proc", "flatten", "async2sync", "opt_clean", "memory -nordff -nomap", "memory_map", "expose -evert " + " ".join(f"t:*{x}*" for x in box.split()),
              "opt -full", "opt_clean -purge", f"rename pair {side}", f"write_rtlil {d}/{side}.il", "design -reset"]
    s += [f"read_rtlil {d}/old.il", f"read_rtlil {d}/new.il", "miter -equiv -flatten old new both", "hierarchy -top both", "opt -full", "setundef -undriven -zero", "simplemap", "techmap", "opt -fast",
          "dffunmap", "simplemap", "opt_expr", "opt_clean", "setundef -undriven -init -zero", "aigmap", "opt_clean -purge", f"write_aiger -zinit {d}/both.aig"]
    return ask(block, d, s, fault)


def ask(block, d, s, fault):
    (d / "run.ys").write_text("\n".join(s) + "\n")
    t = time.time()
    r = subprocess.run([YOSYS, "-Q", "-l", str(d / "log.txt"), "-s", str(d / "run.ys")], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"{block}: yosys failed, see {d}/log.txt\n" + (r.stderr or r.stdout)[-600:])
    a = subprocess.run([ABC, "-c", f"read_aiger {d}/both.aig; print_stats; scorr; print_stats; dprove -T 900"], capture_output=True, text=True, cwd=d).stdout
    (d / "abc.txt").write_text(a)
    same = "UNSATISFIABLE" in a or "Networks are equivalent" in a
    size = re.findall(r"i/o =\s*(\d+).*?lat =\s*(\d+)\s+and =\s*(\d+)", a)
    good = same != fault
    print(f"{block:13} {'equal in every cycle' if same else 'DIFFERENT' if 'not equivalent' in a else 'NO ANSWER'}{'  (with a planted fault)' if fault else ''}: {size[0][1]} registers and {size[0][2]} gates in both, "
          f"{time.time() - t:.0f} s{'' if good else '   <-- NOT AS IT HAS TO BE'}", flush=True)
    return good


def idle(fault=False):
    d = WORK / ("chan_port" + "_fault" * fault)
    shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True)
    ports = re.findall(r"^\s*(input|output)\s+(?:wire|logic)\s*(\[[^\]]*\])?\s*([\w, ]+?),?$", head(ROOT, "chan_port"), re.M)
    ports = [(way, width, n.strip()) for way, width, names in ports for n in names.split(",")]
    zero = {"cp_valid": "1'b0", "fw_valid": "1'b0", "cs": "8'd0"}
    (d / "idle.sv").write_text("`default_nettype none\nmodule idle #(parameter int A_W = 25, parameter int HAD_W = 24) (\n    " +
        ",\n    ".join(f"input wire {w} {n}" for way, w, n in ports if way == "input" and n not in zero) + ",\n    output logic bad\n);\n" + "".join(f"    logic {w} {n};\n" for way, w, n in ports if way == "output") +
        "    logic first = 1'b1;                     // a reset in the first cycle\n    always_ff @(posedge clk) first <= 1'b0;\n    chan_port u (" +
        ", ".join(f".{k}({v})" for k, v in (zero | {"rst_n": "rst_n && !first"}).items()) + ", .*);\n"
        "    assign bad = !first && !(hw_valid == s_hw_valid && s_hw_ready == hw_ready && hw_addr == A_W'(s_hw_addr) && hw_data == s_hw_data && hr_valid == s_hr_valid && s_hr_ready == hr_ready\n"
        "        && hr_addr == A_W'(s_hr_addr) && s_hd_valid == hd_valid && s_hd_data == hd_data && cu_k == '0 && !dn_valid && !er_valid);\nendmodule\n")
    (d / "box.sv").write_text("`default_nettype none\n" + head(ROOT, "ram_1r1w") + "\nendmodule\n")
    src = [ROOT / "rtl/engine/eng_fifo.sv"] + sorted((ROOT / "rtl/soc").glob("chan_*.sv"))
    if fault:                                   # with one pattern on the data pins of HBM a word of the strip is held back
        a = "assign hw_valid   = wc ? cw_valid : s_hw_valid;"
        t = (ROOT / "rtl/soc/chan_mem.sv").read_text(); assert t.count(a) == 1
        (d / "chan_mem.sv").write_text(t.replace(a, "assign hw_valid   = wc ? cw_valid : s_hw_valid && !(hd_valid && hd_data[7:0] == 8'h5a);"))
        src = [d / "chan_mem.sv" if f.name == "chan_mem.sv" else f for f in src]
    s = ["plugin -i slang", f"read_slang --top idle --std latest --unroll-limit 200000 -D SYNTHESIS {' '.join(map(str, src))} {d}/box.sv {d}/idle.sv --blackboxed-module ram_1r1w", "hierarchy -check -top idle", "proc",
         "flatten", "async2sync", "opt_clean", "memory -nordff -nomap", "memory_map", "expose -evert t:*ram_1r1w*", "delete -output o:* o:bad %d", "opt -full", "opt_clean", "setundef -undriven -zero", "simplemap", "techmap",
         "opt -fast", "dffunmap", "simplemap", "opt_expr", "opt_clean", "setundef -undriven -init -zero", "aigmap", "opt_clean", f"write_aiger -zinit {d}/both.aig"]
    return ask("chan_port", d, s, fault)


if __name__ == "__main__":
    names = [x for x in sys.argv[1:] if x in BLOCKS or x == "chan_port"] or [b for b in BLOCKS if b != "npu_strip"] + ["chan_port"]
    with tempfile.TemporaryDirectory() as tmp:
        old = Path(tmp)
        subprocess.run(f"git -C '{ROOT}' archive {REV} rtl | tar -x -C '{old}'", shell=True, check=True)
        ok = [idle() if b == "chan_port" else prove(b, old) for b in names]
        if len(sys.argv) == 1 or "faults" in sys.argv:
            ok += [idle(True) if b == "chan_port" else prove(b, old, True) for b in names if b in FAULT or b == "chan_port"]
    print(f"{len(ok)} proofs, {ok.count(False)} not as they have to be")
    sys.exit(not all(ok))
