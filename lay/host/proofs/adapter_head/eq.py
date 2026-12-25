"""Sender of the adapter as a whole, shared version (header stage loads with take) against mine (loads with pl_trdy): equal at every pin that
counts, in every cycle, for all inputs, with the parameters of the layout. The check sums of the payload are open: the same for both when both
hold the same payload. A flit has 128 bits in place of 2,048: the payload bits only pass through, all in the same way."""
import os, re, subprocess, sys
from pathlib import Path
S = f"{Path(__file__).resolve().parents[4]}/"          # the folder that holds lay/, rtl/ ...
W = str(Path(__file__).resolve().parent)
CTL = "run_q nxt newest ackd cnt wr_ptr want left rd_v tmo since give_up s_v s_new s_rep s_expl fresh sent_num alt r_lp_valid k_v o_in o_at pl_trdy".split()
def tx(f, name):
    t = open(f).read(); i = t.index("module ucie_adapter_tx"); j = t.index("`ifndef SYNTHESIS", i); t = t[i:j] + "endmodule\n"
    t = t.replace("module ucie_adapter_tx", f"module {name}", 1)
    t = re.sub(r"    assign t0        = .*\n", "    assign t0 = x0;\n", t); t = re.sub(r"    assign t1        = .*\n", "    assign t1 = x1;\n", t); assert t.count("= x0;") == t.count("= x1;") == 1
    i = t.index("\n);\n"); t = t[:i] + """
    ,
    input  wire [CRC_W-1:0] x0, x1,
    output logic [255:0] ctl, output logic o_sv, o_kv, o_rdv, o_left, o_u, output logic [15:0] o_rd,
    output logic [PAY_W-1:0] o_sd, output logic [63+2*CRC_W:0] o_s, output logic [1:0][FLIT_W-1:0] o_od""" + t[i:]
    return t.replace("endmodule\n", f"""    assign ctl = 256'({{{', '.join(CTL)}}});
    assign {{o_sv, o_kv, o_rdv, o_left}} = {{s_v, k_v, rd_v, left != '0}}; assign o_u = o_at == {{16{{o_at[0]}}}} && (o_in == o_at[0]) == k_v;
    assign o_rd = 16'({{rd_ptr, rd_num}}); assign o_sd = s_d; assign o_s = 64'({{s_num, s_addr}}) << (2*CRC_W) | (64+2*CRC_W)'(s_crc); assign o_od = o_d;
endmodule
""")
old, new = S + "ucie_repo/rtl/ucie/ucie_adapter_tx.sv", S + "lay/rtl_host/rtl/ucie/ucie_adapter_tx.sv"
if len(sys.argv) > 1 and sys.argv[1] != "bug": old = sys.argv[1]
t = open(new).read(); turn = t[t.index("(* keep_hierarchy *)"):t.index("`default_nettype wire", t.index("(* keep_hierarchy *)"))].replace("(* keep_hierarchy *)", "")
a, b = tx(old, "tx_old"), tx(new, "tx_new"); assert a.replace("tx_old", "tx_new") != b
if "bug" in sys.argv: assert b.count("s_num  <= pl_trdy ? nxt : rd_num;") == 1; b = b.replace("if (pl_trdy || rd_take) begin", "if (pl_trdy || rd_take || s_rep) begin")
outs = "pl_trdy r_lp_valid quiet give_up progress ack_sent ram_we ram_re ev_new ev_out ev_again ev_nop ev_replay".split()
w = lambda k: ", ".join(f".{p}({p}_{k})" for p in outs) + f", .r_lp_data(d_{k}), .ram_waddr(wa_{k}), .ram_wdata(wd_{k}), .ram_raddr(ra_{k}), .ctl(c_{k}), .o_sv(sv_{k}), .o_kv(kv_{k}), .o_rdv(rv_{k}), .o_left(l_{k}), .o_u(u_{k}), .o_rd(rd_{k}), .o_sd(sd_{k}), .o_s(s_{k}), .o_od(od_{k})"
decl = "".join(f"    logic {', '.join(f'{p}_{k}' for p in outs)}, sv_{k}, kv_{k}, rv_{k}, l_{k}, u_{k}; logic [FLIT_W-1:0] d_{k}; logic [5:0] wa_{k}, ra_{k}; logic [KEEP_W-1:0] wd_{k}; logic [255:0] c_{k}; logic [15:0] rd_{k}; logic [PAY_W-1:0] sd_{k}; logic [63+2*CRC_W:0] s_{k}; logic [1:0][FLIT_W-1:0] od_{k};\n" for k in "ab")
eq = lambda s: " && ".join(f"{x}_a == {x}_b" for x in s.split())
ins = "clk rst_n lp_valid lp_irdy lp_data r_pl_trdy tx_en fdi_open num_in_crc rx_last rx_nak rx_due ack_v ack_nak ack_num ram_rdata".split()
have = set(re.findall(r"^\s*input\s+wire\s*(?:\[[^\]]*\])?\s*(\w+)", a[:a.index(");")], re.M)); assert have - {"x0", "x1"} == set(ins), (have, ins)
con = ", ".join(f".{p}" for p in ins)
pkg = open(S + "ucie_repo/rtl/ucie/ucie_adapter_pkg.sv").read()
for x, y in (("FLIT_W   = 2048;", "FLIT_W   = 128;"), ("HALF_W   = 1024;", "HALF_W   = 64;")): assert pkg.count(x) == 1; pkg = pkg.replace(x, y)
open(W + "/eq.sv", "w").write(pkg + a + b + turn + f"""
module miter import ucie_adapter_pkg::*; (input wire clk, rst_n, lp_valid, lp_irdy, r_pl_trdy, tx_en, fdi_open, num_in_crc, rx_nak, rx_due, ack_v, ack_nak,
    input wire [FLIT_W-1:0] lp_data, input wire [7:0] rx_last, ack_num, input wire [KEEP_W-1:0] ram_rdata, input wire [CRC_W-1:0] y0, y1, z0, z1, output logic ok);
{decl}    wire same = sd_a == sd_b;
    tx_old #(.RETRY_LG(6), .REPLAY_TMO(375), .REPLAY_TRIES(4)) a ({con}, .x0(y0), .x1(y1), {w('a')});
    tx_new #(.RETRY_LG(6), .REPLAY_TMO(375), .REPLAY_TRIES(4)) b ({con}, .x0(same ? y0 : z0), .x1(same ? y1 : z1), {w('b')});
    wire pins = {eq(' '.join(outs))} && (!r_lp_valid_a || d_a == d_b) && (!ram_we_a || (wa_a == wa_b && wd_a == wd_b)) && (!ram_re_a || ra_a == ra_b);
    wire regs = c_a == c_b && (!sv_a || (same && s_a == s_b)) && (!(l_a || rv_a) || rd_a == rd_b) && (!pl_trdy_a || (!kv_a && !rv_a))
        && (!kv_a || od_a == od_b) && (!ram_we_a || sv_a) && (r_lp_valid_a || !kv_a) && u_a;
    assign ok = pins && regs;
endmodule
""")
open(W + "/eq.ys", "w").write("""read_slang --top miter eq.sv
prep -top miter -flatten; async2sync; dffunmap; opt -full
sat -verify -seq 1 -set-at 1 rst_n 0 -tempinduct -maxsteps 2 -prove ok 1 miter
""")
r = subprocess.run(f"docker run --rm --name lay_host_eq --cpus 1 --cpu-shares 16384 -m 1500m -v {W}:/w -w /w openroad/orfs:latest /OpenROAD-flow-scripts/tools/install/yosys/bin/yosys -m slang -q -l eq.log eq.ys".split(), capture_output=True, text=True)
print("exit", r.returncode); print("\n".join(l for l in open(W + "/eq.log").read().splitlines() if re.search("success|FAIL|Induction|error|QED|proven", l, re.I))[-900:])
