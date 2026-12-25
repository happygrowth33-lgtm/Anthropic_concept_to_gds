// eng_root: the start of the chain to the channels. Copies activations into it and puts what the
// channels give back in the same stream.
//
//   token -> lines of 4 words from the activation store -> a queue per lane --+
//                                   inputs of down parts from the channels --(first)--> lane -> channels
//
// The words of the channels go first: they must not wait, because nothing holds them back on their way. A command
// is sent after everything that was sent before it, so it finds those words in the channels.
`default_nettype none
module eng_root import eng_pkg::*; #(
    parameter int C_LG = 3,                     // lines asked for or waiting; more if the store is far away
    localparam int L_W = Q_W + ROW_W + XB_W + 72
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [LN_W:0]       cfg_lines,      // inputs / 64 of a gate+up part
    input  wire  [NS-1:0][XB_W-1:0] cfg_sa,     // where the spaces for them start
    // tokens to copy, [0] goes first
    input  wire  [1:0]          jb_valid,
    output logic [1:0]          jb_ready,
    input  wire  [1:0][TOK_W-1:0] jb_token,
    input  wire  [1:0][Q_W-1:0] jb_q,
    input  wire  [1:0][S_W-1:0] jb_s,
    input  wire  [1:0][ROW_W-1:0] jb_row,
    // activation store: 4 words of a token per read, in order
    output logic                as_valid,
    input  wire                 as_ready,
    output logic [TOK_W+LN_W-1:0] as_addr,
    input  wire                 ad_valid,
    input  wire  [3:0][71:0]    ad_data,
    // from the channels
    input  wire  [3:0]          up_v,
    input  wire  [3:0][Q_W-1:0] up_q,
    input  wire  [3:0][ROW_W-1:0] up_row,
    input  wire  [3:0][XB_W-1:0] up_addr,
    input  wire  [3:0][71:0]    up_data,
    // to the channels
    output logic [3:0]          dn_v,
    output logic [3:0][Q_W-1:0] dn_q,           // for the counters of the lots, ends here
    output logic [3:0][ROW_W-1:0] dn_row,
    output logic [3:0][XB_W-1:0] dn_addr,
    output logic [3:0][71:0]    dn_data,
    // commands, [0] goes first
    input  wire  [3:0]          c_valid,
    output logic [3:0]          c_ready,
    input  op_t  [3:0]          c_op,
    input  wire  [3:0][CM_W-1:0] c_d,
    output logic                cm_v,
    output op_t                 cm_op,
    output logic [CM_W-1:0]     cm_d
);
    // ------------------------------------------------------------------- copies
    logic                act, next, ask, lane_room;
    logic [TOK_W-1:0]    token;
    logic [Q_W-1:0]      q;
    logic [ROW_W-1:0]    row;
    logic [XB_W-1:0]     addr;
    logic [LN_W-1:0]     line;
    logic [3:0]          room, l_v;
    logic [3:0][L_W-1:0] l_d;
    logic                n_v;                   // where the next line goes
    logic [Q_W+ROW_W+XB_W-1:0] n_d;
    assign lane_room = &room;
    assign as_valid  = act && lane_room;
    assign as_addr   = {token, line};
    assign ask       = as_valid && as_ready;
    assign next      = !act || (ask && line == LN_W'(cfg_lines - 1'b1));
    assign jb_ready  = {next && !jb_valid[0], next};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)    act <= 1'b0;
        else if (next) act <= jb_valid != '0;
    always_ff @(posedge clk)
        if (next) begin
            token <= jb_token[!jb_valid[0]];
            q     <= jb_q[!jb_valid[0]];
            row   <= jb_row[!jb_valid[0]];
            addr  <= cfg_sa[jb_s[!jb_valid[0]]];
            line  <= '0;
        end else if (ask) begin
            addr <= addr + 1'b1;
            line <= line + 1'b1;
        end
    eng_fifo #(.W(Q_W+ROW_W+XB_W), .LG(C_LG)) u_where (.clk, .rst_n, .i_valid(ask), .i_ready(), .i_data({q, row, addr}), .o_valid(n_v), .o_ready(ad_valid), .o_data(n_d));

    // ------------------------------------------------------------------- lanes
    for (genvar l = 0; l < 4; l++) begin : lane
        vec_queue #(.W(L_W), .LG(C_LG)) u_q (.clk, .rst_n, .room(room[l]), .take(ask), .put(ad_valid), .d({n_d, ad_data[l]}),
                                            .valid(l_v[l]), .ready(!up_v[l]), .q(l_d[l]));
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) dn_v <= '0;
        else        dn_v <= up_v | l_v;
    always_ff @(posedge clk)
        for (int l = 0; l < 4; l++)
            {dn_q[l], dn_row[l], dn_addr[l], dn_data[l]} <= up_v[l] ? {up_q[l], up_row[l], up_addr[l], up_data[l]} : l_d[l];

    // ------------------------------------------------------------------- commands
    logic [1:0] sel;
    always_comb begin
        sel = '0;
        for (int i = 3; i >= 0; i--) if (c_valid[i]) sel = 2'(i);
        c_ready      = '0;
        c_ready[sel] = c_valid != '0;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) cm_v <= 1'b0;
        else        cm_v <= c_valid != '0;
    always_ff @(posedge clk) begin
        cm_op <= c_op[sel];
        cm_d  <= c_d[sel];
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_line: assert property (@(posedge clk) disable iff (!rst_n) ad_valid |-> n_v);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
