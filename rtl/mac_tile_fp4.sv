// mac_tile_fp4: the matrix unit behind one HBF channel for FP4 experts.
//
// Four lanes x ROWS rows x 128 FP4 MACs. Weights arrive in units: one beat of 64
// scales per lane, then the weights they belong to, 128 per beat and lane.
//   cfg_s32 = 0   a scale per 16 inputs, units of 1 + 8 beats, 128 inputs   (MiniMax M4)
//   cfg_s32 = 1   a scale per 32 inputs, units of 1 + 16 beats, 256 inputs  (MXFP4, DeepSeek-V4.1-Flash)
// Scales are E4M3 codes. MXFP4 has powers of two (E8M0): they are recoded when the
// model is written to flash, with one exponent offset per matrix.
// A segment is a run of output groups (8 outputs per lane) of one expert; segments
// of different experts may follow each other without a gap. Row t works t cycles
// after row 0, and its result climbs t rows in two halves to leave the tile: a group for n
// tokens must last at least 2n cycles.
//
// mac_tile_fp4_core has no memory. Row t reads its activation word in the cycle in which a
// beat of weights is t rows away from entering it, and gets it one cycle later. x_gnt = 0
// holds a beat back because the word cannot be read now; that is decided for row 0 alone, the
// other rows repeat its reads one cycle later each. w_valid reaches x_req without a register:
// a tile that has no weights must not keep the other one from a memory they share.
// mac_tile_fp4 is the core with a RAM of its own for every row.
// Reset: rst_n reaches the registers of the 3 mm long tile up to three cycles apart. Send nothing
// (seg_valid, w_valid) in the first eight cycles after it.
`default_nettype none
module mac_tile_fp4_core #(
    parameter int ROWS  = 64,
    parameter int XA_W  = 11,                   // activation words (16 numbers and their scale) per row
    parameter int ACC_W = 58,
    parameter int TAG_W = 8
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 cfg_s32,        // static
    // segment
    input  wire                 seg_valid,
    output logic                seg_ready,
    input  wire  [TAG_W-1:0]    seg_tag,
    input  wire  [5:0]          seg_first,      // index of its first group
    input  wire  [5:0]          seg_groups,     // >= 1
    input  wire  [6:0]          seg_units,      // inputs / 128, with cfg_s32 inputs / 256
    input  wire  [XA_W-1:0]     seg_x,          // activation address of input 0
    input  wire  [6:0]          seg_tok,        // tokens, 1..ROWS
    // activations, {scale, 16 x E2M1}
    output logic                x_req,          // the next beat needs the word at x_raddr[0]
    input  wire                 x_gnt,
    output logic [ROWS-1:0]     x_re,
    output logic [ROWS-1:0][XA_W-1:0] x_raddr,
    input  wire  [ROWS-1:0][71:0] x_rdata,
    // weights: 4 lanes x 64 bytes
    input  wire                 w_valid,
    output logic                w_ready,
    input  wire  [3:0][511:0]   w_data,
    // results: a token every other cycle, 4 lanes x 8 outputs, fixed point with 20 fraction bits
    output logic                y_valid,
    output logic [TAG_W-1:0]    y_tag,
    output logic [5:0]          y_grp,
    output logic [6:0]          y_row,
    output logic [3:0][7:0][ACC_W-1:0] y_data
);
    // ---------------------------------------------------------------- sequencer
    logic             act;
    logic [TAG_W-1:0] tag;
    logic [5:0]       grp, grp_left;
    logic [6:0]       units, unit, tok;
    logic [4:0]       beat, beats;              // 0: scales, then 8 or 16 of weights
    logic [XA_W-1:0]  x_base, xa;
    logic             take, data, grp_end, seg_end, ginf_full;
    assign w_ready   = act && !ginf_full && (beat == 5'd0 || x_gnt);
    assign x_req     = act && !ginf_full && beat != 5'd0 && w_valid;
    assign take      = w_valid && w_ready;
    assign data      = take && beat != 5'd0;
    assign beats     = cfg_s32 ? 5'd16 : 5'd8;
    assign grp_end   = take && beat == beats && unit == units - 1'b1;
    assign seg_end   = grp_end && grp_left == 6'd1;
    assign seg_ready = !act || seg_end;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            act  <= 1'b0;
            beat <= '0;
            unit <= '0;
        end else begin
            if (seg_ready) act <= seg_valid;
            if (take) begin
                beat <= beat == beats ? '0 : beat + 1'b1;
                if (beat == beats) unit <= grp_end ? '0 : unit + 1'b1;
            end
        end
    always_ff @(posedge clk)
        if (seg_ready && seg_valid) begin
            tag      <= seg_tag;
            grp      <= seg_first;
            grp_left <= seg_groups;
            units    <= seg_units;
            tok      <= seg_tok;
            x_base   <= seg_x;
            xa       <= seg_x;
        end else if (grp_end) begin
            grp      <= grp + 1'b1;
            grp_left <= grp_left - 1'b1;
            xa       <= x_base;                 // same tokens, next outputs
        end else if (data) xa <= xa + 1'b1;

    logic [3:0][511:0] scales;
    logic [2:0]        sel;                     // which scales of the unit go with this beat
    logic [4:0]        wbeat;
    assign wbeat = beat - 5'd1;
    assign sel   = cfg_s32 ? wbeat[3:1] : wbeat[2:0];
    always_ff @(posedge clk) if (take && beat == '0) scales <= w_data;

    // --------------------------------------------------------------------- rows
    // The address runs one cycle ahead of the weights: the RAM output and the
    // weights reach a row together and are registered there.
    logic [ROWS-1:0]           ev;                      // early valid at row t
    logic [ROWS-1:0][XA_W-1:0] ea;                      // activation address at row t
    logic [ROWS-1:0][6:0]      et;
    logic [ROWS-1:1]           ev_q;
    logic [ROWS-1:1][XA_W-1:0] ea_q;
    logic [ROWS-1:1][6:0]      et_q;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) ev_q <= '0;
        else for (int t = 1; t < ROWS; t++) ev_q[t] <= ev[t-1] && et[t-1] > 7'd1;
    always_ff @(posedge clk)
        for (int t = 1; t < ROWS; t++)
            if (ev[t-1]) begin
                ea_q[t] <= ea[t-1];
                et_q[t] <= et[t-1] - 1'b1;
            end
    assign ev = {ev_q, data};
    assign ea = {ea_q, xa};
    assign et = {et_q, tok};
    assign x_re    = ev;
    assign x_raddr = ea;

    // Eight rows of all lanes are one block of the layout.
    localparam int GN = ROWS < 8 ? ROWS : 8;    // ROWS: a multiple of 8, or less than 8
    localparam int NG = ROWS / GN;
    logic [NG:0][3:0]        cv, cf, cl;                // into group g from above
    logic [NG:0][3:0][511:0] cw;
    logic [NG:0][3:0][63:0]  cs;
    logic [NG:0][3:0][6:0]   ct;
    logic [NG:0][3:0]        g_v;                       // out of group g, upwards
    logic [NG:0][3:0][3:0][ACC_W-1:0] g_y;              // outputs 0 to 3 of a token, then 4 to 7
    logic                    t_v, t_up;
    logic [3:0][7:0][ACC_W-1:0] t_y;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) cv[0] <= '0;
        else        cv[0] <= {4{data}};
    always_ff @(posedge clk)
        if (data) begin
            cw[0] <= w_data;
            for (int p = 0; p < 4; p++) cs[0][p] <= scales[p][{sel, 6'd0} +: 64];
            cf[0] <= {4{beat == 5'd1 && unit == '0}};
            cl[0] <= {4{grp_end}};
            ct[0] <= {4{tok}};
        end
    assign g_v[NG] = '0;
    assign g_y[NG] = '0;
    for (genvar g = 0; g < NG; g++) begin : grp8
        logic [GN-1:0][63:0] x;
        logic [GN-1:0][7:0]  sx;
        for (genvar t = 0; t < GN; t++) begin : row
            assign {sx[t], x[t]} = x_rdata[g*GN+t];
        end
        pe_group_fp4 #(.N(GN), .ACC_W(ACC_W)) u_grp (
            .clk, .rst_n,
            .v_i(cv[g]), .first_i(cf[g]), .last_i(cl[g]), .tok_i(ct[g]), .w_i(cw[g]), .sw_i(cs[g]),
            .v_o(cv[g+1]), .first_o(cf[g+1]), .last_o(cl[g+1]), .tok_o(ct[g+1]), .w_o(cw[g+1]), .sw_o(cs[g+1]),
            .x_i(x), .sx_i(sx), .yv_i(g_v[g+1]), .y_i(g_y[g+1]), .y_v(g_v[g]), .y(g_y[g]));
    end

    // the top row hands over the results of all rows
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {t_v, t_up} <= '0;
        else        {t_v, t_up} <= {g_v[0][0] && t_up, g_v[0][0] ^ t_up};
    always_ff @(posedge clk)
        if (g_v[0][0])
            for (int p = 0; p < 4; p++)
                if (t_up) t_y[p][7:4] <= g_y[0][p];
                else      t_y[p][3:0] <= g_y[0][p];

    // Results leave in the order the groups entered: a short queue names them.
    localparam int QW = TAG_W + 6 + 7;
    logic [3:0][QW-1:0] ginf;
    logic [1:0]         gi_wp, gi_rp;
    logic [2:0]         gi_n;
    logic [6:0]         rowcnt, gi_tok;
    logic               gi_pop;
    assign ginf_full = gi_n[2];
    assign {y_tag, y_grp, gi_tok} = ginf[gi_rp];
    assign y_valid = t_v;
    assign y_data  = t_y;
    assign y_row   = rowcnt;
    assign gi_pop  = t_v && rowcnt == gi_tok - 1'b1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            gi_wp  <= '0;
            gi_rp  <= '0;
            gi_n   <= '0;
            rowcnt <= '0;
        end else begin
            if (grp_end) gi_wp <= gi_wp + 1'b1;
            if (gi_pop)  gi_rp <= gi_rp + 1'b1;
            gi_n <= gi_n + 3'(grp_end) - 3'(gi_pop);
            if (t_v) rowcnt <= gi_pop ? '0 : rowcnt + 1'b1;
        end
    always_ff @(posedge clk) if (grp_end) ginf[gi_wp] <= {tag, grp, tok};
`ifndef SYNTHESIS
    // That no two results meet on their way up is checked in pe_row_fp4.
    /* verilator lint_off SYNCASYNCNET */
    a_named:   assert property (@(posedge clk) disable iff (!rst_n) !(t_v && gi_n == 0));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule

module mac_tile_fp4 #(
    parameter int ROWS  = 64,
    parameter int XA_W  = 11,
    parameter int ACC_W = 58,
    parameter int TAG_W = 8
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 cfg_s32,
    input  wire                 seg_valid,
    output logic                seg_ready,
    input  wire  [TAG_W-1:0]    seg_tag,
    input  wire  [5:0]          seg_first,
    input  wire  [5:0]          seg_groups,
    input  wire  [6:0]          seg_units,
    input  wire  [XA_W-1:0]     seg_x,
    input  wire  [6:0]          seg_tok,
    input  wire                 x_we,           // activations, one word per cycle
    input  wire  [$clog2(ROWS)-1:0] x_row,
    input  wire  [XA_W-1:0]     x_addr,
    input  wire  [71:0]         x_data,
    input  wire                 w_valid,
    output logic                w_ready,
    input  wire  [3:0][511:0]   w_data,
    output logic                y_valid,
    output logic [TAG_W-1:0]    y_tag,
    output logic [5:0]          y_grp,
    output logic [6:0]          y_row,
    output logic [3:0][7:0][ACC_W-1:0] y_data
);
    logic [ROWS-1:0]           x_re;
    logic [ROWS-1:0][XA_W-1:0] x_raddr;
    logic [ROWS-1:0][71:0]     x_rdata;
    mac_tile_fp4_core #(.ROWS(ROWS), .XA_W(XA_W), .ACC_W(ACC_W), .TAG_W(TAG_W)) u_core (.*, .x_req(), .x_gnt(1'b1));
    for (genvar t = 0; t < ROWS; t++) begin : row
        ram_1r1w #(.AW(XA_W), .DW(72)) u_x (
            .clk, .we(x_we && x_row == ($clog2(ROWS))'(t)), .waddr(x_addr), .wdata(x_data),
            .re(x_re[t]), .raddr(x_raddr[t]), .rdata(x_rdata[t]));
    end
endmodule
`default_nettype wire
