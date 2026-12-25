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
// Every bus passes a register in each group, so the array can be as long as it likes. The groups stand in columns of two, one column goes down,
// the next one up, with an attn_turn between them. attn_trunk and attn_spine bring the clock. This level holds only wires: the head (attn_head),
// the groups and these small blocks are layouts of their own.
`ifdef HARD_MACROS
 `define ATTN_P(p)
`else
 `define ATTN_P(p) #p
`endif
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

    localparam int NC   = (NGR + 1) / 2;        // columns
    localparam int G_W  = NGR > 1 ? $clog2(NGR) : 1;
    localparam int NF   = NP > 1 ? NP - 1 : 1;  // ports that do not begin beside the head

    // ----------------------------------------------------- buses
    // [g] of a bus *_x: out of group g - 1 (0: the head); of *_e: into group g. Words on their way back: _e out of group g, _x into group g - 1.
    logic [NGR:0][G_W-1:0]          num_x, num_e;
    logic [NGR:0][15:0]             cc_x, cc_e;
    logic [NGR:0][5:0]              ck_x, ck_e;
    logic [NGR:0]                   v_x, v_e;
    beat_t [NGR:0]                  b_x, b_e;
    logic [NGR:0][NM-1:0][UN_W-1:0] w_x, w_e;
    logic [NGR:0]                   ld_v_x, ld_v_e, ld_bank_x, ld_bank_e, dr_v_x, dr_v_e, dr_bank_x, dr_bank_e, da_v_x, da_v_e, g_v_x, g_v_e;
    logic [NGR:0][R_W-1:0]          ld_row_x, ld_row_e, dr_row_x, dr_row_e;
    logic [NGR:0][XA_W-1:0]         ld_addr_x, ld_addr_e, dr_addr_x, dr_addr_e;
    logic [NGR:0][NM*8-1:0]         ld_data_x, ld_data_e;
    logic [NGR:0][AW_W-1:0]         da_x, da_e;
    logic [NGR:0][Y_W-1:0]          g_y_x, g_y_e;
    logic [NC-1:0]                  gt_v;                               // sums that leave a turn at the outer edge
    logic [NC-1:0][Y_W-1:0]         gt_y;
    logic [NF-1:0]                  f_v, h_v;                           // sums of the other ports: into attn_trunk, out of it
    logic [NF-1:0][Y_W-1:0]         f_y, h_y;
    logic [NC-1:0]                  ck_c, rn_c;
    logic                           ck_h, rn_h;

    // ----------------------------------------------------- head
    logic [NP-1:0]                  y_v;
    logic [NP-1:0][Y_W-1:0]         y_y;
    assign y_v[0] = g_v_x[0];
    assign y_y[0] = g_y_x[0];
    if (NP > 1) begin : others
        assign y_v[NP-1:1] = h_v;
        assign y_y[NP-1:1] = h_y;
        for (genvar i = 1; i < NP; i++) begin : far
            if (i * NGP % 4 == 0) begin : tap                           // a column that goes down begins with this port
                assign f_v[i-1] = gt_v[i*NGP/2];
                assign f_y[i-1] = gt_y[i*NGP/2];
            end else begin : wire_only                                  // small tiles in tests
                assign f_v[i-1] = g_v_e[i*NGP];
                assign f_y[i-1] = g_y_e[i*NGP];
            end
        end
    end else begin : single
        assign {f_v, f_y} = '0;
    end
    attn_trunk `ATTN_P((.NC(NC), .NF(NF))) u_trunk (.clk, .rst_n, .ck_c, .rn_c, .ck_h, .rn_h, .g_v_i(f_v), .g_y_i(f_y), .g_v_o(h_v), .g_y_o(h_y),
        .zero({da_v_x[NGR], da_x[NGR], g_v_x[NGR], g_y_x[NGR]}));
    attn_head `ATTN_P((.ROWS(ROWS), .SLOT_LG(SLOT_LG), .BANK_LG(BANK_LG), .HA_W(HA_W), .HT_W(HT_W), .TAG_W(TAG_W), .OUT_W(OUT_W), .NR(NR), .YF_LG(YF_LG), .GN(GN))) u_head (
        .clk(ck_h), .rst_n(rn_h), .cfg_c, .cfg_k, .x_valid, .x_ready, .x_bank, .x_row, .x_addr, .x_data, .x_busy,
        .job_valid, .job_ready, .job_att, .job_bank, .job_tok, .job_tag, .job_addr, .job_beats, .job_outs, .job_psum,
        .blk_valid, .blk_ready, .blk_addr, .blk_len, .blk_last, .kr_valid, .kr_ready, .kr_addr, .kr_tag, .kd_valid, .kd_tag, .kd_data,
        .p_valid, .p_ready, .p_data, .y_valid, .y_ready, .y_tag, .y_out, .y_row, .y_last, .y_data,
        .o_valid, .o_ready, .o_tag, .o_row, .o_word, .o_last, .o_data,
        .num(num_x[0]), .cfg_c_o(cc_x[0]), .cfg_k_o(ck_x[0]), .beat, .v(v_x[0]), .b(b_x[0]), .w(w_x[0]),
        .ld_v(ld_v_x[0]), .ld_bank(ld_bank_x[0]), .ld_row(ld_row_x[0]), .ld_addr(ld_addr_x[0]), .ld_data(ld_data_x[0]),
        .dr_v(dr_v_x[0]), .dr_bank(dr_bank_x[0]), .dr_row(dr_row_x[0]), .dr_addr(dr_addr_x[0]), .da_v(da_v_x[0]), .da(da_x[0]), .g_v(y_v), .g_y(y_y));

    // ----------------------------------------------------- columns: turn, first group, second group
    for (genvar c = 0; c < NC; c++) begin : col
        logic [1:0] ck_u, rn_u, ck_l, rn_l;
        attn_spine u_spine (.clk(ck_c[c]), .rst_n(rn_c[c]), .ck_u, .rn_u, .ck_l, .rn_l);
        attn_turn `ATTN_P((.R_W(R_W), .G_W(G_W))) u_turn (
            .num_i(num_x[2*c]), .num_o(num_e[2*c]), .cfg_c_i(cc_x[2*c]), .cfg_c_o(cc_e[2*c]), .cfg_k_i(ck_x[2*c]), .cfg_k_o(ck_e[2*c]),
            .v_i(v_x[2*c]), .v_o(v_e[2*c]), .b_i(b_x[2*c]), .b_o(b_e[2*c]), .w_i(w_x[2*c]), .w_o(w_e[2*c]),
            .ld_v_i(ld_v_x[2*c]), .ld_v_o(ld_v_e[2*c]), .ld_bank_i(ld_bank_x[2*c]), .ld_bank_o(ld_bank_e[2*c]), .ld_row_i(ld_row_x[2*c]), .ld_row_o(ld_row_e[2*c]),
            .ld_addr_i(ld_addr_x[2*c]), .ld_addr_o(ld_addr_e[2*c]), .ld_data_i(ld_data_x[2*c]), .ld_data_o(ld_data_e[2*c]),
            .dr_v_i(dr_v_x[2*c]), .dr_v_o(dr_v_e[2*c]), .dr_bank_i(dr_bank_x[2*c]), .dr_bank_o(dr_bank_e[2*c]), .dr_row_i(dr_row_x[2*c]), .dr_row_o(dr_row_e[2*c]),
            .dr_addr_i(dr_addr_x[2*c]), .dr_addr_o(dr_addr_e[2*c]),
            .da_v_i(da_v_e[2*c]), .da_v_o(da_v_x[2*c]), .da_i(da_e[2*c]), .da_o(da_x[2*c]),
            .g_v_i(g_v_e[2*c]), .g_v_o(g_v_x[2*c]), .g_y_i(g_y_e[2*c]), .g_y_o(g_y_x[2*c]), .gt_v(gt_v[c]), .gt_y(gt_y[c]));
        for (genvar g = 2*c; g < 2*c + 2 && g < NGR; g++) begin : grp
            localparam bit UP = c % 2 != 0;                             // this column goes up: its first group is the lower one, both are mirrored
            attn_group `ATTN_P((.N(GN), .BANK_LG(BANK_LG), .R_W(R_W), .NGP(NGP), .G_W(G_W))) u_grp (
                .clk((g % 2 != 0) != UP ? ck_l[UP] : ck_u[UP]), .rst_n((g % 2 != 0) != UP ? rn_l[UP] : rn_u[UP]),
                .num_i(num_e[g]), .num_o(num_x[g+1]), .cfg_c_i(cc_e[g]), .cfg_c_o(cc_x[g+1]), .cfg_k_i(ck_e[g]), .cfg_k_o(ck_x[g+1]),
                .v_i(v_e[g]), .b_i(b_e[g]), .w_i(w_e[g]), .v_o(v_x[g+1]), .b_o(b_x[g+1]), .w_o(w_x[g+1]),
                .ld_v_i(ld_v_e[g]), .ld_bank_i(ld_bank_e[g]), .ld_row_i(ld_row_e[g]), .ld_addr_i(ld_addr_e[g]), .ld_data_i(ld_data_e[g]),
                .ld_v_o(ld_v_x[g+1]), .ld_bank_o(ld_bank_x[g+1]), .ld_row_o(ld_row_x[g+1]), .ld_addr_o(ld_addr_x[g+1]), .ld_data_o(ld_data_x[g+1]),
                .dr_v_i(dr_v_e[g]), .dr_bank_i(dr_bank_e[g]), .dr_row_i(dr_row_e[g]), .dr_addr_i(dr_addr_e[g]),
                .dr_v_o(dr_v_x[g+1]), .dr_bank_o(dr_bank_x[g+1]), .dr_row_o(dr_row_x[g+1]), .dr_addr_o(dr_addr_x[g+1]),
                .da_v_i(da_v_x[g+1]), .da_i(da_x[g+1]), .da_v_o(da_v_e[g]), .da_o(da_e[g]),
                .g_v_i(g_v_x[g+1]), .g_y_i(g_y_x[g+1]), .g_v_o(g_v_e[g]), .g_y_o(g_y_e[g]));
        end
        if (2*c + 1 < NGR) begin : pair                                 // from the first group straight into the second one, and back
            assign {num_e[2*c+1], cc_e[2*c+1], ck_e[2*c+1], v_e[2*c+1], b_e[2*c+1], w_e[2*c+1]} = {num_x[2*c+1], cc_x[2*c+1], ck_x[2*c+1], v_x[2*c+1], b_x[2*c+1], w_x[2*c+1]};
            assign {ld_v_e[2*c+1], ld_bank_e[2*c+1], ld_row_e[2*c+1], ld_addr_e[2*c+1], ld_data_e[2*c+1]} = {ld_v_x[2*c+1], ld_bank_x[2*c+1], ld_row_x[2*c+1], ld_addr_x[2*c+1], ld_data_x[2*c+1]};
            assign {dr_v_e[2*c+1], dr_bank_e[2*c+1], dr_row_e[2*c+1], dr_addr_e[2*c+1]} = {dr_v_x[2*c+1], dr_bank_x[2*c+1], dr_row_x[2*c+1], dr_addr_x[2*c+1]};
            assign {da_v_x[2*c+1], da_x[2*c+1], g_v_x[2*c+1], g_y_x[2*c+1]} = {da_v_e[2*c+1], da_e[2*c+1], g_v_e[2*c+1], g_y_e[2*c+1]};
        end
    end
    // behind the last group; the first line only for the tools, nobody reads it
    assign {da_v_e[NGR], da_e[NGR], g_v_e[NGR], g_y_e[NGR]} = '0;

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    for (genvar g = 0; g < NGR; g++) begin : g_use
        // A row reads its RAM one cycle after the beat came; until then the bank is taken.
        a_use: assert property (@(posedge clk) disable iff (!rst_n) v_e[g] |=> x_busy[$past(b_e[g].bank)]);
    end
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
