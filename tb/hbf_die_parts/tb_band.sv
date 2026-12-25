// The finished netlist of hbf_die_band against its RTL: wires only, so every output is compared after every random input. Two wires that
// are exchanged differ in half of the vectors. Every output bit must have been 0 and 1, otherwise the comparison says nothing about it.
module tb_band;
    import hbf_die_pkg::*;
    parameter int ODD = 0;
    localparam int FAR = 8, N = 3000;
    localparam int PL = $bits(pl_t), LP = $bits(lp_t), AL = $bits(all_t), CM = $bits(cmd_t), RS = $bits(rsp_t);
    logic [1:0] p_lclk; logic [4095:0] p_pl_data, s_lp_data; logic [2*PL-1:0] p_pl; logic [2*LP-1:0] s_lp; logic [2*RS-1:0] s_rsp;
    logic [AL-1:0] m_all; logic [FAR*CM-1:0] m_cmd; logic [FAR*RS-1:0] f_rsp;
    localparam int OUT = 2 + 4096 + 2*PL + 4096 + 2*LP + 2 + 2 + 2*AL + 16 + FAR*RS + AL + FAR*CM;
    logic [OUT-1:0] o [2], hi = '0, lo = '0;

`define PORTS(m, i) .p_lclk, .p_pl_data, .p_pl, .s_lp_data, .s_lp, .s_rsp, .m_all, .m_cmd, .f_rsp, \
        .s_lclk(o[i][0 +: 2]), .s_pl_data(o[i][2 +: 4096]), .s_pl(o[i][4098 +: 2*PL]), .p_lp_data(o[i][4098+2*PL +: 4096]), .p_lp(o[i][8194+2*PL +: 2*LP]), \
        .p_sb_rst_n(o[i][8194+2*PL+2*LP +: 2]), .p_mb_rst_n(o[i][8196+2*PL+2*LP +: 2]), .s_all(o[i][8198+2*PL+2*LP +: 2*AL]), .s_cmd(o[i][8198+2*PL+2*LP+2*AL +: 16]), \
        .m_rsp(o[i][8214+2*PL+2*LP+2*AL +: FAR*RS]), .f_all(o[i][8214+2*PL+2*LP+2*AL+FAR*RS +: AL]), .f_cmd(o[i][8214+2*PL+2*LP+3*AL+FAR*RS +: FAR*CM])
    hbf_die_band #(.ODD(ODD), .FAR(FAR)) u_rtl (`PORTS(rtl, 0));
    hbf_die_band_gl                      u_gl  (`PORTS(gl, 1));

    int wrong = 0, still;
    initial begin
        for (int n = 0; n < N; n++) begin
            for (int i = 0; i < 4096; i += 32) begin p_pl_data[i +: 32] = $urandom(); s_lp_data[i +: 32] = $urandom(); end
            for (int i = 0; i < 2*PL; i++) p_pl[i] = 1'($urandom());
            for (int i = 0; i < 2*LP; i++) s_lp[i] = 1'($urandom());
            for (int i = 0; i < 2*RS; i++) s_rsp[i] = 1'($urandom());
            for (int i = 0; i < AL; i++) m_all[i] = 1'($urandom());
            for (int i = 0; i < FAR*CM; i++) m_cmd[i] = 1'($urandom());
            for (int i = 0; i < FAR*RS; i++) f_rsp[i] = 1'($urandom());
            p_lclk = 2'($urandom());
            #1;
            if (o[0] !== o[1]) begin wrong++; if (wrong < 4) for (int i = 0; i < OUT; i++) if (o[0][i] !== o[1][i]) begin $display("vector %0d: output bit %0d is %b, RTL %b", n, i, o[1][i], o[0][i]); break; end end
            hi |= o[1]; lo |= ~o[1];
        end
        still = OUT - $countones(hi & lo);
        // the two places of f_cmd behind the last channel are constants
        $display("%s: %0d wrong vectors of %0d, %0d outputs, %0d of them never moved (constants: %0d)", wrong == 0 && still == 2*CM ? "passed" : "FAILED", wrong, N, OUT, still, 2*CM);
        $finish;
    end
endmodule
