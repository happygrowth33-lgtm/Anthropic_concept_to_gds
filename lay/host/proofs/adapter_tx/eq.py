"""Output stage of ucie_adapter_tx, shared version against mine: equal at every pin in every cycle, for all inputs (yosys sat, induction)."""
import os, re, subprocess, sys
from pathlib import Path
S = f"{Path(__file__).resolve().parents[4]}/"          # the folder that holds lay/, rtl/ ...
def stage(f, name, ports, extra):
    t = open(f).read(); a = t.index("    // ------------------------------------------------------------ output with"); b = t.index("    // New flits only when the header stage", a)
    return f"""module {name} #(parameter int FLIT_W = 16) (input wire clk, rst_n, run, want_send, r_pl_trdy, input wire [FLIT_W-1:0] f_d,
    output logic r_lp_valid, quiet, go, k_v_n_o, output logic [FLIT_W-1:0] r_lp_data, {ports});
    wire send = go && run && want_send;
    assign k_v_n_o = k_v_n;{extra}
{t[a:b]}endmodule
"""
new = S + "lay/rtl_host/rtl/ucie/ucie_adapter_tx.sv"
t = open(new).read(); turn = t[t.index("(* keep_hierarchy *)"):t.index("`default_nettype wire", t.index("(* keep_hierarchy *)"))].replace("(* keep_hierarchy *)", "")
bug = len(sys.argv) > 1
x = stage(new, "out_new", "output logic in_o, output logic [15:0] at_o, output logic [1:0][FLIT_W-1:0] d_o", "\n    assign at_o = o_at; assign in_o = o_in; assign d_o = o_d;")
if bug: assert x.count("(k_v || send) && (r_pl_trdy") == 1; x = x.replace("(k_v || send) && (r_pl_trdy", "(send) && (r_pl_trdy")
open("eq.sv", "w").write(stage(S + "ucie_repo/rtl/ucie/ucie_adapter_tx.sv", "out_old", "output logic [FLIT_W-1:0] d_o", "\n    assign d_o = k_d;") + x + turn + """
module miter (input wire clk, rst_n, run, want_send, r_pl_trdy, input wire [15:0] f_d, output logic ok);
    logic v0, q0, g0, k0, v1, q1, g1, k1, in; logic [15:0] d0, d1, kd, at; logic [1:0][15:0] od;
    out_old a (.clk, .rst_n, .run, .want_send, .r_pl_trdy, .f_d, .r_lp_valid(v0), .quiet(q0), .go(g0), .k_v_n_o(k0), .r_lp_data(d0), .d_o(kd));
    out_new b (.clk, .rst_n, .run, .want_send, .r_pl_trdy, .f_d, .r_lp_valid(v1), .quiet(q1), .go(g1), .k_v_n_o(k1), .r_lp_data(d1), .at_o(at), .in_o(in), .d_o(od));
    // the contents of the second place, seen from both sides
    wire second = g0 || kd == od[!at[0]];
    assign ok = {v0, q0, g0, k0} == {v1, q1, g1, k1} && (!v0 || d0 == d1) && second && at == {16{at[0]}} && (in == at[0]) == !g1 && (v1 || g1);
endmodule
""")
open("eq.ys", "w").write("""read_verilog -sv eq.sv
prep -top miter -flatten; async2sync; dffunmap; opt -full
sat -verify -seq 1 -set-at 1 rst_n 0 -tempinduct -prove ok 1 -set-def-inputs -show-inputs -show ok miter
""")
r = subprocess.run([S + "eda/bin/yowasp-yosys", "-q", "-l", "eq.log", "eq.ys"], capture_output=True, text=True)
print("exit", r.returncode); print("\n".join(l for l in open("eq.log").read().splitlines() if re.search("success|FAIL|proof|Induction|ERROR|QED", l, re.I))[-900:])
