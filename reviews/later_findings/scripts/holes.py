"""The reviewer's crossings of the base die, planted one by one into a copy of today's files, and judged by the crossing check of the repository (tb/hbf_die/cdc.py).

  python reviews/later_findings/scripts/holes.py [RDC3a ...]          about a minute for each; without a name all seven"""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tb/hbf_die"))
import cdc
CH = "hbf_base_die_ch.sv"
old = {h[0]: h for h in cdc.HOLES}
ISO = ("hbf_sync_iso #(.W(12)) u_iso_ch (.on(l_ch),\n        .d({gate == G_SHUT, c_rst_req,", "hbf_sync_iso #(.W(11)) u_iso_ch (.on(l_ch),\n        .d({c_rst_req,",
       ".q({i_shut, i_req, i_type,", ".q({i_req, i_type,",
       "    // They fall with the channel's own reset: a clock that stands still", "    assign i_shut = SHUT;\n    // They fall with the channel's own reset: a clock that stands still")
def iso(shut): return tuple(x.replace("SHUT;", shut + ";") if x.startswith("    assign i_shut") else x for x in ISO)
MINE = [
    ("RDC3a gate == G_SHUT read without any gate", CH, *iso("gate == G_SHUT")),
    ("RDC3b as at 7d29c18: gate == G_SHUT and-ed with l_ch in plain logic", CH, *iso("l_ch && gate == G_SHUT")),
    ("RDC4a commands of a link in reset (hole of the repository)", *old["commands of a link in reset"][1:]),
    ("RDC6 interrupt of a channel in reset (hole of the repository)", *old["interrupt of a channel in reset"][1:]),
    ("RDC1 as at 7d29c18: raw c_shutdown into the adapter", CH, ".lp_linkerror(l_linkerror || k_level[0])", ".lp_linkerror(l_linkerror || c_shutdown)"),
    ("RDC2 as at 7d29c18: link status through the gate of the adapter only", CH, "21'd0, k_error, k_down, k_ready,", "21'd0, link_error, link_down, link_ready,"),
    ("RDC2x link status without a gate", CH, "u_iso_state (.on(l_link),", "u_iso_state (.on(1'b1),"),
]
if __name__ == "__main__":
    want = sys.argv[1:]
    for h in MINE:
        if want and not any(h[0].startswith(w) for w in want): continue
        t = time.time()
        f = cdc.Net(cdc.WORK / "hole", h).run()[1]
        print(f"{h[0]}: {len(f)} without a method ({time.time() - t:.0f} s)", flush=True)
        for x in f: print("    ", x, flush=True)
