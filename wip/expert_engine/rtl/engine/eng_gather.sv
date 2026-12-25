// eng_gather: takes the rows of results of both tiles and turns gate+up rows into inputs of the down part.
//
// A tile cannot wait: once a group has started, its rows come. So a group starts only if a queue has a place for
// all rows of a full lot (y_room); two groups fit, one that comes and one that leaves. A gate+up row is one
// word of 16 numbers for all channels, block number {group, channel}. Down rows go on to eng_out.
`default_nettype none
module eng_gather import eng_pkg::*; #(
    parameter int NCH   = 16,
    parameter int ROWS  = 32,
    localparam int RQ_LG = $clog2(ROWS) + 1,
    localparam int CH_W = $clog2(NCH),
    localparam int SD_W = 1 + Q_W + 6 + ROW_W
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [CH_W-1:0]     ch,             // constant: number of this channel
    input  wire  signed [5:0]   cfg_exp_i,      // see swiglu_q4
    input  wire  signed [5:0]   cfg_exp_o,
    input  wire  [NQ-1:0][XB_W-1:0] cfg_qa,     // where the inputs of a lot's down part go
    // tiles: a group starts with so many rows; rows, their sums go straight into the RAM
    output logic [1:0]          y_room,
    input  wire  [1:0]          yg_valid,
    input  wire  [1:0][6:0]     yg_tok,
    input  wire  [1:0]          y_valid,
    input  wire  [1:0]          y_kind,
    input  wire  [1:0][Q_W-1:0] y_q,
    input  wire  [1:0][5:0]     y_grp,
    input  wire  [1:0][6:0]     y_row,
    // RAMs, one per tile
    output logic [1:0][RQ_LG-1:0] r_waddr,
    output logic [1:0][SD_W-1:0] r_wside,
    output logic [1:0]          r_re,
    output logic [1:0][RQ_LG-1:0] r_raddr,
    input  wire  [1:0][SD_W-1:0] r_side,
    input  wire  [1:0][3:0][7:0][57:0] r_data,
    // rows of down results
    output logic                d_valid,
    input  wire                 d_ready,
    output logic [Q_W-1:0]      d_q,
    output logic [GD_W-1:0]     d_grp,
    output logic [ROW_W-1:0]    d_row,
    output logic [3:0][7:0][57:0] d_data,
    // words for all channels
    output logic                g_valid,
    input  wire                 g_ready,
    output logic [1:0]          g_lane,
    output logic [Q_W-1:0]      g_q,
    output logic [ROW_W-1:0]    g_row,
    output logic [XB_W-1:0]     g_addr,
    output logic [71:0]         g_data
);
    typedef struct packed {
        logic             kind;
        logic [Q_W-1:0]   q;
        logic [5:0]       grp;
        logic [ROW_W-1:0] row;
    } side_t;
    logic  [1:0]            hv, hr;             // head of a queue
    logic  [1:0][RQ_LG:0]   free;
    side_t [1:0]            h;
    assign h = r_side;
    for (genvar t = 0; t < 2; t++) begin : tile
        assign r_wside[t] = {y_kind[t], y_q[t], y_grp[t], y_row[t][ROW_W-1:0]};
        eng_ramq #(.LG(RQ_LG)) u_q (.clk, .rst_n, .take(yg_valid[t]), .take_n((RQ_LG+1)'(yg_tok[t])), .free(free[t]), .put(y_valid[t]), .waddr(r_waddr[t]),
                                    .re(r_re[t]), .raddr(r_raddr[t]), .valid(hv[t]), .ready(hr[t]));
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) y_room[t] <= 1'b0;
            else        y_room[t] <= free[t] >= (RQ_LG+1)'(ROWS);
    end

    // Two takers, [0] for gate+up rows, [1] for down rows. Tile A first; a row that has been offered stays.
    logic [1:0]       t_v, t_r, held, h_sel, sel;
    logic [1:0][1:0]  fits;
    always_comb
        for (int k = 0; k < 2; k++) begin
            fits[k] = {hv[1] && h[1].kind == 1'(k), hv[0] && h[0].kind == 1'(k)};
            sel[k]  = held[k] ? h_sel[k] : !fits[k][0];
            t_v[k]  = fits[k] != '0;
        end
    always_comb for (int t = 0; t < 2; t++) hr[t] = t_r[h[t].kind] && sel[h[t].kind] == 1'(t);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) held <= '0;
        else        held <= t_v & ~t_r;
    always_ff @(posedge clk) h_sel <= sel;

    assign d_valid = t_v[1];
    assign t_r[1]  = d_ready;
    assign d_q     = h[sel[1]].q;
    assign d_grp   = h[sel[1]].grp[GD_W-1:0];
    assign d_row   = h[sel[1]].row;
    assign d_data  = r_data[sel[1]];

    localparam int XS_W = Q_W + 6 + ROW_W;
    logic [5:0]        x_grp;
    logic [6+CH_W-1:0] blk;
    swiglu_q4 #(.SB_W(XS_W), .Q_LG(5)) u_act (.clk, .rst_n, .cfg_exp_i, .cfg_exp_o, .y_valid(t_v[0]), .y_ready(t_r[0]),
        .y_side({h[sel[0]].q, h[sel[0]].grp, h[sel[0]].row}), .y_data(r_data[sel[0]]),
        .x_valid(g_valid), .x_ready(g_ready), .x_side({g_q, x_grp, g_row}), .x_data(g_data));
    assign blk    = {x_grp, ch};
    assign g_lane = blk[1:0];
    assign g_addr = cfg_qa[g_q] + XB_W'(blk >> 2);
endmodule
`default_nettype wire
