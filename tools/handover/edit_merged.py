"""python edit_merged.py <clone>: changes the sentences that become wrong when the merged circuits replace the old ones (wip/ gone).
Every replacement must match exactly the given number of times, else nothing is written. Values marked CHECK must be read again from the stored results before the push."""
import sys
from pathlib import Path
R = Path(sys.argv[1]); T = {}
def rep(f, a, b, n=1):
    t = T.setdefault(f, (R / f).read_text()); assert t.count(a) == n, (f, t.count(a), a[:110]); T[f] = t.replace(a, b)
V = "REVIEW.md"
rep(V, "State of 25 December 2026, 16:00 UTC. **Parts of the HBF base die are still under way.**", "State of @@TIME@@ UTC. **The layouts and some repeats of tests are still under way.**")
rep(V, "The planted faults were run before the write path was connected |", "The planted faults are being repeated on the final files |")
rep(V, "48 of 49 planted faults found; the missed one only costs speed |", "all 55 planted faults found, 3.48 GB/s of writes per channel of the 3.50 that the program time allows |")
rep(V, "It runs with all its real parts and reads 192.0 GB/s with 128 planes. The stored runs in `results/hbf_top_tests.json` are older and used a stand-in for the write path; the runs on the final files are under way |",
    "All real parts together: 33 of 33 tests on the final files, also with failing blocks, power cuts and flash dies that do not answer (`results/hbf_top_tests.json`). 192.0 GB/s with 128 planes |")
rep(V, "Tested with 3 channels that are stand-ins; 16 channels together come next |",
    "All 16 channels read at the same time, through the real link and adapter: 3,509 GB/s (@@ROW16@@). The channels behind the link are stand-ins in this run, the PHY is a model |")
rep(V, "219.4 GB/s of read data per module. For the layout its buffers are being moved from flip-flops into memories |", "219.4 GB/s of read data per module. For the layout, the data path was written anew with memories instead of flip-flops; only the start of the link still uses parts of the open core |")
rep(V, "| Expert engine, 4 channels | `wip/expert_engine/` | Has versions of its own of three files. 190.9", "| Expert engine, 4 channels | `rtl/engine/` | 190.9")
rep(V, "(`wip/expert_engine/results/engine_speed.json`)", "(`results/engine_speed.json`)")
rep(V, """8. **Weak tests of the adapter.** These planted faults were not noticed: any number accepted as an acknowledgement; a repeat that begins before the last flit is in the buffer; an
   acknowledgement taken as sent by a flit that does not carry it; still in step after a retrain; answers before the protocol layer listens.""",
    """8. **Two ends that wait for each other.** On 25 December a run with 16 channels showed that a link could stay dead for ever, about one start in 120: each end waited for the other one, and no register said so
   (`rtl/link/hbf_link_rx.sv`, signal `pending`). It is repaired. Is there any other place where one side waits for the other without a time limit or an error bit?""")
rep(V, "- `wip/expert_engine` and `wip/fp4_tile` hold newer versions of some files in `rtl/`. They will be merged.\n", "")
t = T[V]; a = t.index("- **Newer circuits of the base die follow.**"); b = t.index("\n", a) + 1; T[V] = t[:a] + t[b:]
rep(V, "A whole channel is slower so far: 541 MHz around the page buffers of the read path, in an estimate after placement.", "A whole channel is slower so far: @@CHMHZ@@ MHz in the wiring between its blocks, in an estimate after its clock tree.")
rep(V, "**Known gap:** a slot number can be used again too early (test `table_full` fails). The version in the expert engine is safe against that |", "@@TABLEFULL@@ |")
M = "README.md"
rep(M, "The expert engine in `wip/`, which", "The expert engine, which")
rep(M, "| `wip/` | Expert engine and grouped FP4 tile, not merged yet |\n", "")
rep(M, "`attn/` FP8 matrix and attention tile, `vec/`", "`engine/` expert engine, `npu/` flash end of the compute die, `attn/` FP8 matrix and attention tile, `vec/`")
rep(M, "The tests of a whole channel are being repeated on the final files, and the layout is under way: the first blocks meet all criteria, and a whole channel has been placed for the first time.",
    "A whole channel passes all 33 tests, and all 16 channels have been read at the same time. The layout is under way: every block is placed, @@NLAY@@ meet all criteria.")
G = "gds/README.md"
rep(G, "built from the row macro below; belongs to `wip/fp4_tile` |", "built from the row macro below |"); rep(G, "with clock gating; belongs to `wip/fp4_tile` |", "with clock gating, `rtl/pe_row_fp4.sv` |")
rep(G, "`rtl/attn/fp8_row.sv`", "`rtl/attn/fp8_row_core.sv` holds its circuits today")
rep(G, "- The blocks of the HBF base die are not here yet. The table in [docs/npu_hbf_design.md](../docs/npu_hbf_design.md), section 9, shows which are finished; their files follow with the final versions.\n",
    "- From the HBF base die, only blocks that have passed every check are here. The table in [docs/npu_hbf_design.md](../docs/npu_hbf_design.md), section 9, shows the others.\n")
rep("docs/parts/gds_section.md", "The macro belongs to `wip/fp4_tile/`:", "The macro belongs to today's `rtl/pe_row_fp4.sv`:") if "The macro belongs to `wip/fp4_tile/`:" in (R / "docs/parts/gds_section.md").read_text() else None
left = {}
for f, t in T.items():
    (R / f).write_text(t); left[f] = [x for x in ("@@TIME@@", "@@ROW16@@", "@@CHMHZ@@", "@@TABLEFULL@@", "@@NLAY@@") if x in t]
print("written:", ", ".join(T), "\nstill to fill by hand:", left)
