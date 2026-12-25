// The FP8 tile with flat ports for cocotb, and counters that need no traffic between
// simulator and Python: beats, and the cycle numbers of the first and the last one.
`default_nettype none
module tb_attn import attn_pkg::*; #(
    parameter int ROWS    = 8,
    parameter int SLOT_LG = 3,
    parameter int BANK_LG = 7,
    parameter int NR      = 64,
    parameter int YF_LG   = 7,
    localparam int NP     = ROWS > NR ? ROWS / NR : 1,
    localparam int R_W    = $clog2(ROWS)
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [15:0]         cfg_c,
    input  wire  [5:0]          cfg_k,
    input  wire                 x_valid,
    output logic                x_ready,
    input  wire                 x_bank,
    input  wire  [R_W-1:0]      x_row,
    input  wire  [6:0]          x_addr,
    input  wire  [511:0]        x_data,
    output logic [1:0]          x_busy,
    input  wire                 job_valid,
    output logic                job_ready,
    input  wire                 job_att,
    input  wire                 job_bank,
    input  wire  [7:0]          job_tok,
    input  wire  [7:0]          job_tag,
    input  wire  [20:0]         job_addr,
    input  wire  [7:0]          job_beats,
    input  wire  [15:0]         job_outs,
    input  wire                 job_psum,
    input  wire                 blk_valid,
    output logic                blk_ready,
    input  wire  [20:0]         blk_addr,
    input  wire  [4:0]          blk_len,
    input  wire                 blk_last,
    output logic                kr_valid,
    input  wire                 kr_ready,
    output logic [20:0]         kr_addr,
    output logic [4:0]          kr_tag,
    input  wire                 kd_valid,
    input  wire  [4:0]          kd_tag,
    input  wire  [2047:0]       kd_data,
    input  wire  [NP-1:0]       p_valid,
    output logic [NP-1:0]       p_ready,
    input  wire  [NP*52-1:0]    p_data,
    output logic [NP-1:0]       y_valid,
    input  wire  [NP-1:0]       y_ready,
    output logic [NP*83-1:0]    y_bus,          // per port {last, tag, out, row, data}
    output logic                o_valid,
    input  wire                 o_ready,
    output logic [78+R_W:0]     o_bus,          // {last, tag, row, word, 4 x BF16}
    output logic [31:0]         cyc,            // cycles since reset
    output logic [31:0]         n_beat,         // beats into row 0
    output logic [31:0]         c_first,        // cycle of the first beat
    output logic [31:0]         c_last          // cycle of the last beat so far
);
    logic [NP-1:0][7:0]  y_tag;
    logic [NP-1:0][15:0] y_out;
    logic [NP-1:0][$clog2(NR)-1:0] y_row;
    logic [NP-1:0]       y_last;
    logic [NP-1:0][51:0] y_data;
    logic [7:0]          o_tag;
    logic [R_W-1:0]      o_row;
    logic [5:0]          o_word;
    logic                o_last, beat;
    logic [3:0][15:0]    o_data;
    attn_tile #(.ROWS(ROWS), .SLOT_LG(SLOT_LG), .BANK_LG(BANK_LG), .NR(NR), .YF_LG(YF_LG)) dut (.*);
    always_comb begin
        for (int p = 0; p < NP; p++) y_bus[p*83 +: 83] = {y_last[p], y_tag[p], y_out[p], 6'(y_row[p]), y_data[p]};
        o_bus = {o_last, o_tag, o_row, o_word, o_data};
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cyc     <= '0;
            n_beat  <= '0;
            c_first <= '0;
            c_last  <= '0;
        end else begin
            cyc <= cyc + 1;
            if (beat) begin
                n_beat <= n_beat + 1;
                if (n_beat == 0) c_first <= cyc;
                c_last <= cyc;
            end
        end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    for (genvar p = 0; p < NP; p++) begin : g_a
        a_y: assert property (@(posedge clk) disable iff (!rst_n) y_valid[p] && !y_ready[p] |=> y_valid[p] && $stable(y_bus[p*83 +: 83]));
    end
    a_o:  assert property (@(posedge clk) disable iff (!rst_n) o_valid && !o_ready |=> o_valid && $stable(o_bus));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
