#!/usr/bin/env python3
"""The files of the NPU side that are made by hand out of two or three versions; writes merge/hand. Every text must stand there exactly once."""
from pathlib import Path
S = Path("$S"); N, P, H, M = S / "lay/rtl_npu", S / "push_new", S / "merge/hand", Path("this repository")
def make(f, src, pairs):
    t = src.read_text()
    for a, b in pairs:
        assert t.count(a) == 1, (f, t.count(a), a)
        t = t.replace(a, b)
    (H / f).parent.mkdir(parents=True, exist_ok=True); (H / f).write_text(t); print("made:", f)
make("rtl/m4_slice.sv", N / "rtl/m4_slice.sv", [
    ("    parameter int PART_LG = 6,\n", "    parameter int PART_LG = 7,\n"),
    ("       // HBM words the ring may use\n", "       // how full the ring may get, in words; all 2**HA_W words belong to it\n")])
make("rtl/weight_stage.sv", N / "rtl/weight_stage.sv", [
    ("    parameter int PART_LG = 6,                  // parts between flash request and release\n",
     "    parameter int PART_LG = 7,                  // parts between flash request and release; 64 hold a layer of 96 experts back (176 instead of 192 GB/s)\n"),
    ("// (rj_*), which is read when no group in the ring can be used. The ring starts at\n// address 0 of HBM, resident parts lie behind it.\n",
     "// (rj_*), which is read when no group in the ring can be used. The ring is the words\n// 0 to 2**HA_W - 1 of HBM, whatever cfg_ring says; resident parts start at 2**HA_W.\n"),
    ("       // ring space in use, at most 2**HA_W words\n", "       // how full the ring may get. It limits the fill, not the addresses: all 2**HA_W words belong to it\n"),
    ("    // parts in stream order; the slot number names the part until it is released\n",
     "    // Parts in stream order. A slot number names a part up to the release of its last group to a tile. The tile\n"
     "    // still computes then, and the slot may already belong to a new part: results are named by tk_tag, not by the slot.\n")])
rule = (M / "rtl/hbf_rd_lane.sv").read_text(); a = rule.index("// Each beat of a page has a status of its own"); b = rule.index("`default_nettype none")
rule = rule[a:b].rstrip("/\n ")
make("rtl/hbf_rd_lane.sv", N / "rtl/hbf_rd_lane.sv", [
    ("// ends the way. Same ports as before the two were cut apart.\n", "// ends the way. Same ports as before the two were cut apart.\n//\n" + rule + "\n"),
    ("    parameter int ROUNDS_LG = 15        // 134 ms without a single page: give up all that is asked for\n", "    parameter int ROUNDS_LG = 15        // 134 ms without the end of a page: give up all that is asked for\n")])
make("tb/run.py", P / "tb/run.py", [
    ('sorted((ROOT / "rtl").glob("*.sv"))\n', 'sorted((ROOT / "rtl").glob("*.sv")) + [ROOT / "rtl/engine/eng_fifo.sv"]\n'),
    ("rtl {digest([f for f in src if f.parent.name == 'rtl'])}", "rtl {digest([f for f in src if f.is_relative_to(ROOT / 'rtl')])}"),
    ('        return [verilate + ["--hierarchical"], first, compile]',
     '        # a module compiled once counts as one combinational block: rows that pass weights down and\n'
     '        # results up look like a loop, although every output on that way is a register\n'
     '        return [verilate + ["--hierarchical", "-Wno-UNOPTFLAT"], first, compile]')])
