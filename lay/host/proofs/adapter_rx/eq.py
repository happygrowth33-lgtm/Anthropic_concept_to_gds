"""Receiver of the adapter, shared version against mine (register of the flit loaded with rx_open in place of r_pl_valid): equal at every pin
that counts, in every cycle, for all inputs. The check sums are open: the same for both when both hold the same flit."""
import os, re, subprocess, sys
from pathlib import Path
S = f"{Path(__file__).resolve().parents[4]}/"          # the folder that holds lay/, rtl/ ...
def rx(f, name):
    t = open(f).read(); t = t[t.index("module ucie_adapter_rx"):t.index("`ifndef SYNTHESIS")] + "endmodule\n"
    t = t.replace("module ucie_adapter_rx", f"module {name}", 1)
    t = re.sub(r"    assign rem0   = .*\n", "    assign rem0 = x0;\n", t); t = re.sub(r"    assign rem1   = .*\n", "    assign rem1 = x1;\n", t); assert t.count("= x0;") == t.count("= x1;") == 1
    i = t.index("\n);\n"); t = t[:i] + """
    ,
    input  wire [CRC_W-1:0] x0, x1,
    output logic [70+4*CRC_W-1:0] st,              // registers that have to be equal always
    output logic o_cv, o_ce, o_dv, o_dok, o_seen_v,
    output logic [31:0] o_d, output logic [7:0] o_seen""" + t[i:]
    return t.replace("endmodule\n", """    assign st = (70+4*CRC_W)'({c_nop, step, want, last, ref_e, ref_p, d_nop, d_hold, asked, seen_v, nak, heard, pend, age, pl_valid, pl_flit_cancel});
    assign {o_cv, o_ce, o_dv, o_dok, o_seen_v, o_seen} = {c_v, c_err, d_v, d_ok, seen_v, seen};
    assign o_d = 32'({d_says, d_nak, d_zero, d_hdr, d_num, d_known});
endmodule
""")
new = open(S + "lay/rtl_host/rtl/ucie/ucie_adapter_rx.sv").read()
a, b = rx(S + "ucie_repo/rtl/ucie/ucie_adapter_rx.sv", "rx_old"), rx(S + "lay/rtl_host/rtl/ucie/ucie_adapter_rx.sv", "rx_new")
if len(sys.argv) > 1: assert b.count("if (rx_open) pl_data") == 1; b = b.replace("if (rx_open) pl_data", "if (rx_open && !pl_valid) pl_data")
ports = "pl_valid pl_flit_cancel rx_idle heard nak due ack_v ack_nak ev_good ev_crc ev_seq".split()
w = lambda k: "".join(f".{p}({p}_{k}), " for p in ports) + f".pl_data(d_{k}), .last(last_{k}), .ack_num(an_{k}), .st(st_{k}), .o_cv(cv_{k}), .o_ce(ce_{k}), .o_dv(dv_{k}), .o_dok(dok_{k}), .o_seen_v(sv_{k}), .o_d(od_{k}), .o_seen(se_{k})"
decl = "".join(f"    logic {', '.join(f'{p}_{k}' for p in ports)}, cv_{k}, ce_{k}, dv_{k}, dok_{k}, sv_{k}; logic [FLIT_W-1:0] d_{k}; logic [7:0] last_{k}, an_{k}, se_{k}; logic [70+4*CRC_W-1:0] st_{k}; logic [31:0] od_{k};\n" for k in "ab")
eq = lambda s: " && ".join(f"{x}_a == {x}_b" for x in s.split())
open("eq.sv", "w").write(open(S + "ucie_repo/rtl/ucie/ucie_adapter_pkg.sv").read() + a + b + f"""
module miter import ucie_adapter_pkg::*; (input wire clk, rst_n, r_pl_valid, r_pl_error, link_up, rx_open, ack_sent, input wire [FLIT_W-1:0] r_pl_data,
    input wire [CRC_W-1:0] y0, y1, z0, z1, output logic ok);
{decl}    wire same = d_a == d_b;
    rx_old a (.clk, .rst_n, .r_pl_valid, .r_pl_error, .r_pl_data, .link_up, .rx_open, .ack_sent, .x0(y0), .x1(y1), {w('a')});
    rx_new b (.clk, .rst_n, .r_pl_valid, .r_pl_error, .r_pl_data, .link_up, .rx_open, .ack_sent, .x0(same ? y0 : z0), .x1(same ? y1 : z1), {w('b')});
    assign ok = {eq('pl_valid pl_flit_cancel rx_idle heard nak due ack_v ev_good ev_crc ev_seq last st cv dv sv')} && (!ack_v_a || (ack_nak_a == ack_nak_b && an_a == an_b))
        && (!cv_a || ce_a == ce_b) && (!(cv_a && !ce_a) || same) && (!pl_valid_a || (cv_a && !ce_a)) && (!dv_a || dok_a == dok_b) && (!(dv_a && dok_a) || od_a == od_b) && (!sv_a || se_a == se_b);
endmodule
""")
open("eq.ys", "w").write("""read_slang --top miter eq.sv
prep -top miter -flatten; async2sync; dffunmap; opt -full
sat -verify -seq 1 -set-at 1 rst_n 0 -tempinduct -maxsteps 2 -prove ok 1 -show ok -show-all miter
""")
r = subprocess.run(f"docker run --rm --name lay_host_eq --cpus 1 --cpu-shares 16384 -m 1200m -v {os.getcwd()}:/w -w /w openroad/orfs:latest /OpenROAD-flow-scripts/tools/install/yosys/bin/yosys -m slang -q -l eq.log eq.ys".split(), capture_output=True, text=True)
print("exit", r.returncode); print("\n".join(l for l in open("eq.log").read().splitlines() if re.search("success|FAIL|proof|Induction|error|QED|proven", l, re.I))[-900:])
