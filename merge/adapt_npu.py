#!/usr/bin/env python3
"""The lists of planted bugs of the NPU benches for the merged circuits: file names that moved with the split into macros, texts that changed.
Writes merge/hand/tb/{,engine/,attn/,vec/}mutate.py and records them. Run again after an owner's change."""
import subprocess, sys
from pathlib import Path
S = Path("$S"); M = S / "merge"; R = M / "repo"; N = S / "lay/rtl_npu"; P = S / "push_new"
def once(t, a, b, what):
    assert t.count(a) == 1, (what, t.count(a), a); return t.replace(a, b)
def show(c, f): return subprocess.run(["git", "-C", str(P), "show", f"{c}:{f}"], capture_output=True, text=True, check=True).stdout
def moved(t, old, news):
    """Lines '("name", "old", "text", ...)' whose text no longer stands in rtl/<old>: the one file of news that has it once."""
    out = []
    for l in t.splitlines(keepends=True):
        if f'"{old}", ' in l and l.lstrip().startswith("("):
            text = eval("(" + l.strip().lstrip("(").rstrip(",").rstrip(")") + ",)", {"E": "engine/"})[2]
            if (R / "rtl" / old).read_text().count(text) != 1:
                n = [x for x in news if (R / "rtl" / x).read_text().count(text) == 1]
                assert len(n) == 1, (l, n)
                l = l.replace(f'"{old}", ', f'"{n[0]}", ')
        out.append(l)
    return "".join(out)
done = []
def write(f, t):
    p = M / "hand" / f; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(t); done.append(f)

# tb/mutate.py: npu's texts for the tag and the repository's newest on the common state 72ce90a, then the review's patch of 17:44 (a page ends, not a beat)
w = M / "work/npu"; (w / "b.py").write_text(show("72ce90a", "tb/mutate.py")); (w / "m.py").write_text((N / "tb/mutate.py").read_text())
assert subprocess.run(["git", "merge-file", str(w / "m.py"), str(w / "b.py"), str(P / "tb/mutate.py")]).returncode == 0
t = (w / "m.py").read_text(); patch = (S / "pr1/npu_mutate.patch").read_text().splitlines(keepends=True)
old = "".join(l[1:] for l in patch if l.startswith("-") and not l.startswith("---")); new = "".join(l[1:] for l in patch if l.startswith("+") and not l.startswith("+++"))
t = once(t, old, new, "patch") if old in t else t             # the repository has it since 20:16, with one planted bug more
t = once(t, '"hbf_rd_lane.sv", "2\'(pop)) < 2\'d2;", "2\'(pop)) < 2\'d3;"', '"hbf_rd_lane_ctl.sv", "room   <= ($clog2(DEPTH+1))\'(DEPTH);", "room   <= ($clog2(DEPTH+1))\'(DEPTH + 1);"', "fifo")
t = moved(t, "hbf_rd_lane.sv", ["hbf_rd_lane_ctl.sv", "hbf_rd_lane_dp.sv"]); t = moved(t, "weight_stage.sv", ["weight_stage_ctl.sv"])
write("tb/mutate.py", t)

t = (N / "tb/engine/mutate.py").read_text()
t = once(t, '''E + "eng_reduce.sv", ".a(sd[3].first ? '0 : acc[sd[3].n][k])", ".a(acc[sd[3].n][k])"''', '''E + "eng_reduce.sv", "a3    <= sd[2].first ? '0 : fresh ? y : acc[sd[2].n];", "a3    <= fresh ? y : acc[sd[2].n];"''', "reduce")
t = once(t, '''E + "eng_gather.sv", "y_room[t] <= free[t] >= (RQ_LG+1)'(ROWS);", "y_room[t] <= 1'b1;"''', '''"npu/npu_results.sv", "y_room <= free >= (LG+1)'(ROWS);", "y_room <= 1'b1;"''', "gather")
t = t.replace('E + "eng_channel.sv", ', '"engine/eng_channel.sv", ')
t = moved(t, "engine/eng_channel.sv", ["npu/npu_mid_core.sv"]).replace('"engine/eng_channel.sv", ', 'E + "eng_channel.sv", '); t = moved(t, "weight_stage.sv", ["weight_stage_ctl.sv"])
write("tb/engine/mutate.py", t)

t = (R / "tb/attn/mutate.py").read_text()
if '"j_wp != j_rp && !used[F_LG];"' in t:
    t = once(t, '"j_wp != j_rp && !used[F_LG];", "j_wp != j_rp;"', '"j_wp != j_rp && !used[F_LG] &&", "j_wp != j_rp &&"', "attn")
if '"fp8_row.sv", ' in t:                                    # the row of the layout has another name, the texts are the same
    t = t.replace('"fp8_row.sv", ', '"fp8_row_core.sv", ')
write("tb/attn/mutate.py", t)

t = (R / "tb/vec/mutate.py").read_text()
if '"swiglu_q4.sv", ".a(y1[p][k+4])"' in t:
    t = once(t, '"swiglu_q4.sv", ".a(y1[p][k+4])", ".a(y1[p][(k+1)%4+4])"', '"swiglu_lane.sv", ".a(y1[k+4])", ".a(y1[(k+1)%4+4])"', "vec")
    t = once(t, '"swiglu_q4.sv", "16\'({1\'b1, ud[7][6:0]})"', '"swiglu_lane.sv", "16\'({1\'b1, ud[7][6:0]})"', "vec 2")
    t = once(t, '"rtl/mac_tile_fp4.sv", "rtl/pe_row_fp4.sv",', '"rtl/mac_tile_fp4.sv", "rtl/pe_group_fp4.sv", "rtl/pe_row_fp4.sv",', "vec 3")
write("tb/vec/mutate.py", t)
sys.exit(subprocess.run([sys.executable, str(M / "merge.py"), "hand", *done, "-w", "the planted bugs of the owners, file names and texts of the split circuits (merge/adapt_npu.py)"]).returncode)
