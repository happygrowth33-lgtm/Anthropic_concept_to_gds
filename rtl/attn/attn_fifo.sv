// attn_fifo: control of a FIFO whose storage is a RAM outside, full rate.
//
// The writer reserves room before it sends (see attn_yport, attn_norm), so there is no
// ready on that side. On the other side the RAM's own output and one spare register hold
// up to two words: the read enable needs to know nothing about o_ready.
`default_nettype none
module attn_fifo #(
    parameter int DW = 52,
    parameter int LG = 7
) (
    input  wire            clk,
    input  wire            rst_n,
    input  wire            w_valid,
    input  wire  [DW-1:0]  w_data,
    output logic           m_we,
    output logic [LG-1:0]  m_waddr,
    output logic [DW-1:0]  m_wdata,
    output logic           m_re,
    output logic [LG-1:0]  m_raddr,
    input  wire  [DW-1:0]  m_rdata,             // one cycle after m_re, holds without m_re
    output logic           o_valid,
    input  wire            o_ready,
    output logic [DW-1:0]  o_data
);
    logic [LG:0]   wp, rp;
    logic          q_v, s_v;                    // word on the RAM output, word in the spare register
    logic [DW-1:0] s_d;
    logic          pop;
    assign m_we    = w_valid;
    assign m_waddr = wp[LG-1:0];
    assign m_wdata = w_data;
    assign m_re    = wp != rp && !(q_v && s_v);
    assign m_raddr = rp[LG-1:0];
    assign o_valid = q_v || s_v;
    assign o_data  = s_v ? s_d : m_rdata;       // the spare word is the older one
    assign pop     = o_valid && o_ready;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wp  <= '0;
            rp  <= '0;
            q_v <= 1'b0;
            s_v <= 1'b0;
        end else begin
            wp <= wp + (LG+1)'(w_valid);
            rp <= rp + (LG+1)'(m_re);
            // The word on the RAM output leaves it by going out, or by moving over
            // when the next one is on its way.
            q_v <= m_re || (q_v && !(pop && !s_v));
            s_v <= s_v ? !pop : q_v && m_re && !pop;
        end
    always_ff @(posedge clk) if (m_re && !s_v) s_d <= m_rdata;
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_room: assert property (@(posedge clk) disable iff (!rst_n) w_valid |-> wp - rp < (LG+1)'(1 << LG));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
