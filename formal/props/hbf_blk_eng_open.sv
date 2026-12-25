// hbf_blk_eng, OPEN: the branch "another page 0 of the plane is between OPEN and its end" (answer 0x4) is never taken with a write path that
// keeps one page per plane there, which is proven for hbf_wr_dir (a_open there, r_wb in hbf_blk_eng.sv).
`default_nettype none
module blk_open_props #(parameter int PL_LG = 2) (
    input wire             clk, in_dec, is_wb, opens, p0, retired, busy, other,
    input wire [PL_LG-1:0] p, fp
);
    always @(posedge clk) begin
        a_never: assert (!(in_dec && is_wb && opens && p0 && !retired && !busy && other && p == fp));
        c_first: cover  (in_dec && is_wb && opens && p0 && !retired && !busy && p == fp);
    end
endmodule
bind hbf_blk_eng blk_open_props #(.PL_LG(PL_LG)) u_open (
    .clk, .in_dec(st == DEC), .is_wb(kind == K_WB), .opens(wop == WB_OPEN), .p0, .retired(m.retired), .busy(m.busy), .other(j.op_v), .p, .fp(u_props.fp));
`default_nettype wire
