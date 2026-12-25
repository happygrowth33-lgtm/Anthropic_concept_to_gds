#!/usr/bin/env python3
"""make.py: the changes of round two that change no gate, as one patch on merge/repo.   python3 make.py -> round2/rtl/hbf/*.sv, text_only.patch
Every place is given with its whole text and must be there exactly once."""
import hashlib, subprocess
from pathlib import Path
H = Path(__file__).resolve().parent; R = H.parent / "repo"; md5 = lambda b: hashlib.md5(b).hexdigest()[:8]
E = {
 # Verilator 5.054: an assertion that joins two properties with "and" is not switched off by `disable iff` when both halves fail at the first clock edge
 "hbf_csr.sv": [("""        a_f: assert property (@(posedge clk) disable iff (!rst_n) (r_free[p] |-> r_busy[p]) and (b_free[p] |-> b_busy[p]))
            else $error("an answer was taken that is not there");
""", """        a_fr: assert property (@(posedge clk) disable iff (!rst_n) r_free[p] |-> r_busy[p]) else $error("an answer on R was taken that is not there");
        a_fb: assert property (@(posedge clk) disable iff (!rst_n) b_free[p] |-> b_busy[p]) else $error("an answer on B was taken that is not there");
""")],
 "hbf_wr_ld.sv": [("""    a_place: assert property (@(posedge clk) disable iff (!rst_n)
        (o_v[0] && o_t.last |-> f_rdy[o_t.plane[0]]) and (ec_valid && ec_ready |-> f_rdy[ec_plane[0]]))
        else $error("no place for a command");
""", """    a_place_l: assert property (@(posedge clk) disable iff (!rst_n) o_v[0] && o_t.last |-> f_rdy[o_t.plane[0]]) else $error("no place for a load");
    a_place_e: assert property (@(posedge clk) disable iff (!rst_n) ec_valid && ec_ready |-> f_rdy[ec_plane[0]]) else $error("no place for an erase");
""")],
 # the fourth job of the ADMIN commands had its name twice, in the two files that use it
 "hbf_mgt_pkg.sv": [("""    localparam logic [1:0] AD_CLEAR   = 2'd2;   // take back the log of lost pages of a zone
""", """    localparam logic [1:0] AD_CLEAR   = 2'd2;   // take back the log of lost pages of a zone
    localparam logic [1:0] AD_FREE    = 2'd3;   // end rewrites that were not finished, give up their old blocks
""")],
 "hbf_blk_eng.sv": [("""    localparam logic [1:0] AD_FREE = 2'd3;      // give up the old blocks of rewrites that were not finished
""", "")],
 "hbf_csr_job.sv": [("""    localparam logic [1:0] AD_FREE = 2'd3;      // end rewrites that were not finished, give up their old blocks
""", "")],
 "hbf_channel.sv": [("rst_req,        // the host wants a reset (BUCR); level until it comes\n", "rst_req,        // the host wants a reset (BUCR); stands for 256 cycles, or until the reset comes (hbf_csr)\n"),
  ("""    logic                       ic_valid, ic_ready;
    logic [LBP_W-1:0]           ic_block;
""", ""),
  ("""    // ------------------------------------------------------------ write path: the host's half, 0.9 mm, the half at the core dies
""", """    // ------------------------------------------------------------ write path: the host's half, 0.9 mm, the half at the core dies
    logic                       ic_valid, ic_ready;     // from u_way_ib: the contents of a block are gone
    logic [LBP_W-1:0]           ic_block;
""")],
 "hbf_rd_port.sv": [("""// beat of the older one is on its way out. Different IDs never wait for each other.
""", """// beat of the older one is on its way out. Answers of different IDs come in any order, but the commands of a port go to
// the directory in the order in which they came: behind one that waits in s1, or that has got no page buffer yet, wait
// all younger ones of this port, also those whose page is there (rule 8, l. 2224, not kept to the letter: latency only).
""")],
}
out = H / "rtl/hbf"; out.mkdir(parents=True, exist_ok=True); patch = []
for f, places in E.items():
    a = (R / "rtl/hbf" / f).read_text(); t = a
    for old, new in places:
        assert t.count(old) == 1, f"{f}: {t.count(old)} times: {old[:60]!r}"
        t = t.replace(old, new)
    (out / f).write_text(t)
read = next((H.parent / "store").glob("3a48ddef*"))                     # read's own file (18:50): the reset of the read core in the simulation follows rst_n from the start
(out / "hbf_rd_core.sv").write_bytes(read.read_bytes())
for f in sorted([*E, "hbf_rd_core.sv"]):
    d = subprocess.run(["diff", "-u", "--label", f"a/rtl/hbf/{f}", "--label", f"b/rtl/hbf/{f}", R / "rtl/hbf" / f, out / f], capture_output=True, text=True).stdout
    patch.append(d); print(f"{f:18} {md5((R / 'rtl/hbf' / f).read_bytes())} -> {md5((out / f).read_bytes())}")
(H / "text_only.patch").write_text("".join(patch))
