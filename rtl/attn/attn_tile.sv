// attn_tile: FP8 matrix and attention tile of the NPU, 64 multipliers in each of ROWS rows.
//
//   jobs, block list --> attn_seq --beats--> group 0 --> group 1 --> ...      attn_group: eight rows (fp8_row_core), each with
//                          ^  |                 |                             2 operand RAMs, two attn_exp (scores -> probabilities)
//   memory port <--------- |  +- attn_kvbuf ----+
//   (4 KiB blocks) --------+     (4-byte skewed RAMs)
//   operands --> attn_load --> loads     --> group 0 --> group 1 --> ...
//   results  <-- attn_norm --> drain     --> group 0 --> ...  and its words back <-- group 0 <-- group 1 <-- ...
//   sums     <-- attn_yport (64 rows) <----- group 0 <-- group 1 <-- ...      one such chain for each result port
//
// Every bus passes a register in each group, so the array can be as long as it likes. This level holds only wires: the head
// (attn_head) and the groups are cores of their own.
`default_nettype none
module attn_tile import attn_pkg::*; #(
    parameter int ROWS    = 128,                // multiple of 4, from 8 on of 8, from NR on of NR
    parameter int SLOT_LG = 3,                  // 4 KiB blocks in the KV buffer, log2
    parameter int BANK_LG = 7,                  // operand words per bank, log2; 6 halves the operand RAM (see attn_seq)
    parameter int HA_W    = 21,
    parameter int HT_W    = 5,
    parameter int TAG_W   = 8,
    parameter int OUT_W   = 16,
    parameter int NR      = 64,                 // rows per result port: 8, 16, 32 or 64
    parameter int YF_LG   = 7,                  // result FIFO per port, log2; 2 NR results, or sums of short products leave gaps
    localparam int NP     = ROWS > NR ? ROWS / NR : 1,
    localparam int R_W    = $clog2(ROWS),
    localparam int YR_W   = $clog2(NR)
) (
    input  wire                             clk,
    input  wire                             rst_n,
    // attention scale: log2 of a probability = (dot product - reference) * c * 2**(6 - k); constant while jobs run
    input  wire  [15:0]                     cfg_c,
    input  wire  [5:0]                      cfg_k,
    // operands: 64 E4M3 numbers of one row. Inputs 64*addr.. of a matrix product, or a query (addr 0..3)
    input  wire                             x_valid,
    output logic                            x_ready,
    input  wire                             x_bank,
    input  wire  [R_W-1:0]                  x_row,
    input  wire  [XA_W-1:0]                 x_addr,
    input  wire  [NM*8-1:0]                 x_data,
    output logic [1:0]                      x_busy,     // bank in use, do not load
    // jobs, see attn_seq
    input  wire                             job_valid,
    output logic                            job_ready,
    input  wire                             job_att,
    input  wire                             job_bank,
    input  wire  [TOK_W-1:0]                job_tok,
    input  wire  [TAG_W-1:0]                job_tag,
    input  wire  [HA_W-1:0]                 job_addr,
    input  wire  [7:0]                      job_beats,
    input  wire  [OUT_W-1:0]                job_outs,
    input  wire                             job_psum,
    input  wire                             blk_valid,
    output logic                            blk_ready,
    input  wire  [HA_W-1:0]                 blk_addr,
    input  wire  [4:0]                      blk_len,
    input  wire                             blk_last,
    // memory port: blocks of 16 words, words of a block in order, blocks in any order
    output logic                            kr_valid,
    input  wire                             kr_ready,
    output logic [HA_W-1:0]                 kr_addr,
    output logic [HT_W-1:0]                 kr_tag,
    input  wire                             kd_valid,
    input  wire  [HT_W-1:0]                 kd_tag,
    input  wire  [2047:0]                   kd_data,
    // sums of matrix products, units of 2**-18, one port per 64 rows; partial sums to be added
    input  wire  [NP-1:0]                   p_valid,
    output logic [NP-1:0]                   p_ready,
    input  wire  [NP-1:0][Y_W-1:0]          p_data,
    output logic [NP-1:0]                   y_valid,
    input  wire  [NP-1:0]                   y_ready,
    output logic [NP-1:0][TAG_W-1:0]        y_tag,
    output logic [NP-1:0][OUT_W-1:0]        y_out,
    output logic [NP-1:0][YR_W-1:0]         y_row,      // within the port
    output logic [NP-1:0]                   y_last,
    output logic [NP-1:0][Y_W-1:0]          y_data,
    // results of attention jobs, BF16, row by row, four dimensions per word
    output logic                            o_valid,
    input  wire                             o_ready,
    output logic [TAG_W-1:0]                o_tag,
    output logic [R_W-1:0]                  o_row,
    output logic [5:0]                      o_word,
    output logic                            o_last,
    output logic [NG-1:0][15:0]             o_data,
    output logic                            beat        // a beat enters row 0: for counters
);
    localparam int GN   = ROWS < 8 ? ROWS : 8;  // rows per gather unit
    localparam int NGR  = ROWS / GN;
    localparam int NGP  = NGR / NP;             // of them per result port

    if (ROWS % 4 != 0 || (ROWS > 8 && ROWS % 8 != 0) || (ROWS > NR && ROWS % NR != 0) || ROWS > 128 || BANK_LG < 6 || BANK_LG > XA_W ||
        NR < 8 || NR > 64 || NR != 1 << $clog2(NR) || (1 << YF_LG) < NR) begin : g_size
        $error("size not supported");
    end

    // ----------------------------------------------------- head
    // Buses along the groups: [g] enters group g, or on the way back leaves it towards the head.
    logic [NGR:0]                   v;
    beat_t [NGR:0]                  b;
    logic [NGR:0][NM-1:0][UN_W-1:0] w;
    logic [NGR:0]                   ld_v, ld_bank, dr_v, dr_bank, da_v;
    logic [NGR:0][R_W-1:0]          ld_row, dr_row;
    logic [NGR:0][XA_W-1:0]         ld_addr, dr_addr;
    logic [NGR:0][NM*8-1:0]         ld_data;
    logic [NGR:0][AW_W-1:0]         da;
    logic [NP-1:0]                  y_v;
    logic [NP-1:0][Y_W-1:0]         y_y;
    assign beat = v[0];
`ifdef HARD_MACROS
    attn_head u_head (
`else
    attn_head #(.ROWS(ROWS), .SLOT_LG(SLOT_LG), .BANK_LG(BANK_LG), .HA_W(HA_W), .HT_W(HT_W), .TAG_W(TAG_W), .OUT_W(OUT_W), .NR(NR), .YF_LG(YF_LG), .GN(GN)) u_head (
`endif
        .clk, .rst_n, .x_valid, .x_ready, .x_bank, .x_row, .x_addr, .x_data, .x_busy,
        .job_valid, .job_ready, .job_att, .job_bank, .job_tok, .job_tag, .job_addr, .job_beats, .job_outs, .job_psum,
        .blk_valid, .blk_ready, .blk_addr, .blk_len, .blk_last, .kr_valid, .kr_ready, .kr_addr, .kr_tag, .kd_valid, .kd_tag, .kd_data,
        .p_valid, .p_ready, .p_data, .y_valid, .y_ready, .y_tag, .y_out, .y_row, .y_last, .y_data,
        .o_valid, .o_ready, .o_tag, .o_row, .o_word, .o_last, .o_data,
        .v(v[0]), .b(b[0]), .w(w[0]), .ld_v(ld_v[0]), .ld_bank(ld_bank[0]), .ld_row(ld_row[0]), .ld_addr(ld_addr[0]), .ld_data(ld_data[0]),
        .dr_v(dr_v[0]), .dr_bank(dr_bank[0]), .dr_row(dr_row[0]), .dr_addr(dr_addr[0]), .da_v(da_v[0]), .da(da[0]), .g_v(y_v), .g_y(y_y));

    // -------------------------------------------------------------------- rows
    logic [NGR-1:0]             go_v, gi_v;                     // sums: out of group g, into it from the one behind
    logic [NGR-1:0][Y_W-1:0]    go_y, gi_y;
    assign da_v[NGR] = 1'b0;
    assign da[NGR]   = '0;
    for (genvar g = 0; g < NGR; g++) begin : grp
        localparam int LATER = NGP - 1 - g % NGP;               // groups of the same port behind this one
        if (LATER == 0) begin : tail
            assign gi_v[g] = 1'b0;
            assign gi_y[g] = '0;
        end else begin : pass
            assign gi_v[g] = go_v[g+1];
            assign gi_y[g] = go_y[g+1];
        end
`ifdef HARD_MACROS
        attn_group u_grp (
`else
        attn_group #(.N(GN), .BANK_LG(BANK_LG), .R_W(R_W)) u_grp (
`endif
            .clk, .rst_n, .first(R_W'(g*GN)), .hold(3'(LATER)), .cfg_c, .cfg_k,
            .v_i(v[g]), .b_i(b[g]), .w_i(w[g]), .v_o(v[g+1]), .b_o(b[g+1]), .w_o(w[g+1]),
            .ld_v_i(ld_v[g]), .ld_bank_i(ld_bank[g]), .ld_row_i(ld_row[g]), .ld_addr_i(ld_addr[g]), .ld_data_i(ld_data[g]),
            .ld_v_o(ld_v[g+1]), .ld_bank_o(ld_bank[g+1]), .ld_row_o(ld_row[g+1]), .ld_addr_o(ld_addr[g+1]), .ld_data_o(ld_data[g+1]),
            .dr_v_i(dr_v[g]), .dr_bank_i(dr_bank[g]), .dr_row_i(dr_row[g]), .dr_addr_i(dr_addr[g]),
            .dr_v_o(dr_v[g+1]), .dr_bank_o(dr_bank[g+1]), .dr_row_o(dr_row[g+1]), .dr_addr_o(dr_addr[g+1]),
            .da_v_i(da_v[g+1]), .da_i(da[g+1]), .da_v_o(da_v[g]), .da_o(da[g]),
            .g_v_i(gi_v[g]), .g_y_i(gi_y[g]), .g_v_o(go_v[g]), .g_y_o(go_y[g]));
    end

    // The sums of the first port come from the group beside the head, those of the others over the groups between: a register halfway.
    assign y_v[0] = go_v[0];
    assign y_y[0] = go_y[0];
    for (genvar i = 1; i < NP; i++) begin : far
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) y_v[i] <= 1'b0;
            else        y_v[i] <= go_v[i*NGP];
        always_ff @(posedge clk) y_y[i] <= go_y[i*NGP];
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    for (genvar g = 0; g < NGR; g++) begin : g_use
        // A row reads its RAM one cycle after the beat came; until then the bank is taken.
        a_use: assert property (@(posedge clk) disable iff (!rst_n) v[g] |=> x_busy[$past(b[g].bank)]);
    end
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
