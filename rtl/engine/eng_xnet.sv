// eng_xnet: one channel's station on the chain that connects all channels with the dispatcher.
//
//   away from it   four lanes of activation words {row, address, word} and a lane of commands. Every
//                  channel takes a copy of everything; nothing ever waits.
//   towards it     four lanes with inputs of down parts. A channel puts a word into the first empty place of its
//                  lane; the dispatcher sends it out to all channels. Events are joined on their way.
//   and back       the event "all channels have this part from flash" turns around in the first station and tells every
//                  channel how far the slowest one is.
//
// There is one register per station and direction, so the channels may lie as far apart as a signal gets in
// a cycle, about 1 mm: 16 channels are 16 stages out and 16 back.
`default_nettype none
module eng_xnet import eng_pkg::*; #(parameter int PART_LG = 7) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 last,           // constant: the far end of the chain
    input  wire                 first,          // constant: the end at the dispatcher
    // from the side of the dispatcher, and on
    input  wire  [3:0]          dn_v_i,
    input  wire  [3:0][ROW_W-1:0] dn_row_i,
    input  wire  [3:0][XB_W-1:0] dn_addr_i,
    input  wire  [3:0][71:0]    dn_data_i,
    input  wire                 cm_v_i,
    input  wire  [1:0]          cm_op_i,        // op_t; a macro has no types
    input  wire  [CM_W-1:0]     cm_d_i,
    output logic [3:0]          dn_v_o,
    output logic [3:0][ROW_W-1:0] dn_row_o,
    output logic [3:0][XB_W-1:0] dn_addr_o,
    output logic [3:0][71:0]    dn_data_o,
    output logic                cm_v_o,
    output logic [1:0]          cm_op_o,
    output logic [CM_W-1:0]     cm_d_o,
    // from the far side, and on
    input  wire  [3:0]          up_v_i,
    input  wire  [3:0][Q_W-1:0] up_q_i,
    input  wire  [3:0][ROW_W-1:0] up_row_i,
    input  wire  [3:0][XB_W-1:0] up_addr_i,
    input  wire  [3:0][71:0]    up_data_i,
    input  wire  [EV_W-1:0]     ev_i,
    output logic [3:0]          up_v_o,
    output logic [3:0][Q_W-1:0] up_q_o,
    output logic [3:0][ROW_W-1:0] up_row_o,
    output logic [3:0][XB_W-1:0] up_addr_o,
    output logic [3:0][71:0]    up_data_o,
    output logic [EV_W-1:0]     ev_o,
    input  wire                 gn_i,           // a part has come from flash in all channels; away from the dispatcher
    output logic                gn_o,
    // this channel: words for all channels
    input  wire                 g_valid,
    output logic                g_ready,
    input  wire  [1:0]          g_lane,
    input  wire  [Q_W-1:0]      g_q,
    input  wire  [ROW_W-1:0]    g_row,
    input  wire  [XB_W-1:0]     g_addr,
    input  wire  [71:0]         g_data,
    // commands and events
    output logic                pt_valid,
    input  wire                 pt_ready,
    output pt_t                 pt,
    output logic                tk_valid,
    input  wire                 tk_ready,
    output tk_t                 tk,
    output logic                rj_valid,
    input  wire                 rj_ready,
    output rj_t                 rj,
    output logic                rd_valid,
    input  wire                 rd_ready,
    output rd_t                 rd,
    input  wire                 ev_part,
    input  wire  [NQ-1:0]       ev_down
);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            dn_v_o <= '0;
            cm_v_o <= 1'b0;
            gn_o   <= 1'b0;
        end else begin
            dn_v_o <= dn_v_i;
            cm_v_o <= cm_v_i;
            gn_o   <= first ? ev_o[EV_PART] : gn_i;
        end
    always_ff @(posedge clk) begin
        for (int l = 0; l < 4; l++) if (dn_v_i[l]) begin
            dn_row_o[l]  <= dn_row_i[l];
            dn_addr_o[l] <= dn_addr_i[l];
            dn_data_o[l] <= dn_data_i[l];
        end
        if (cm_v_i) begin
            cm_op_o <= cm_op_i;
            cm_d_o  <= cm_d_i;
        end
    end

    // ------------------------------------------------- commands to this channel
    logic [3:0] room;                           // the dispatcher counts places: always there
    eng_fifo #(.W($bits(pt_t)), .LG(PT_LG)) u_pt (.clk, .rst_n, .i_valid(cm_v_o && cm_op_o == PT), .i_ready(room[0]), .i_data(cm_d_o[$bits(pt_t)-1:0]),
        .o_valid(pt_valid), .o_ready(pt_ready), .o_data(pt));
    eng_fifo #(.W($bits(tk_t)), .LG(TK_LG)) u_tk (.clk, .rst_n, .i_valid(cm_v_o && cm_op_o == TK), .i_ready(room[1]), .i_data(cm_d_o[$bits(tk_t)-1:0]),
        .o_valid(tk_valid), .o_ready(tk_ready), .o_data(tk));
    eng_fifo #(.W($bits(rj_t)), .LG(Q_W)) u_rj (.clk, .rst_n, .i_valid(cm_v_o && cm_op_o == RJ), .i_ready(room[2]), .i_data(cm_d_o),
        .o_valid(rj_valid), .o_ready(rj_ready), .o_data(rj));
    eng_fifo #(.W($bits(rd_t)), .LG(RD_LG)) u_rd (.clk, .rst_n, .i_valid(cm_v_o && cm_op_o == RD), .i_ready(room[3]), .i_data(cm_d_o[$bits(rd_t)-1:0]),
        .o_valid(rd_valid), .o_ready(rd_ready), .o_data(rd));

    // ------------------------------------------------- words towards the dispatcher
    // Two places, so that the neighbour's signals end here.
    typedef struct packed {
        logic [1:0]       lane;
        logic [Q_W-1:0]   q;
        logic [ROW_W-1:0] row;
        logic [XB_W-1:0]  addr;
        logic [71:0]      data;
    } word_t;
    word_t g, h;
    logic  h_v;
    assign g = '{lane: g_lane, q: g_q, row: g_row, addr: g_addr, data: g_data};
    eng_fifo #(.W($bits(word_t)), .LG(1)) u_g (.clk, .rst_n, .i_valid(g_valid), .i_ready(g_ready), .i_data(g), .o_valid(h_v), .o_ready(!up_v_i[h.lane]), .o_data(h));
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) up_v_o <= '0;
        else for (int l = 0; l < 4; l++) up_v_o[l] <= up_v_i[l] || (h_v && h.lane == 2'(l));
    always_ff @(posedge clk)
        for (int l = 0; l < 4; l++)
            if (up_v_i[l])                       {up_q_o[l], up_row_o[l], up_addr_o[l], up_data_o[l]} <= {up_q_i[l], up_row_i[l], up_addr_i[l], up_data_i[l]};
            else if (h_v && h.lane == 2'(l))     {up_q_o[l], up_row_o[l], up_addr_o[l], up_data_o[l]} <= {h.q, h.row, h.addr, h.data};

    // ------------------------------------------------- events
    // How far two channels can be apart: as many commands as their queues hold, or as many parts as a channel knows.
    eng_join #(.W(PT_LG+2))   u_e0 (.clk, .rst_n, .last, .me(pt_valid && pt_ready), .up(ev_i[EV_PT]),   .dn(ev_o[EV_PT]));
    eng_join #(.W(TK_LG+2))   u_e1 (.clk, .rst_n, .last, .me(tk_valid && tk_ready), .up(ev_i[EV_TK]),   .dn(ev_o[EV_TK]));
    eng_join #(.W(RD_LG+2))   u_e2 (.clk, .rst_n, .last, .me(rd_valid && rd_ready), .up(ev_i[EV_RD]),   .dn(ev_o[EV_RD]));
    eng_join #(.W(PART_LG+3)) u_e3 (.clk, .rst_n, .last, .me(ev_part),              .up(ev_i[EV_PART]), .dn(ev_o[EV_PART]));
    for (genvar i = 0; i < NQ; i++) begin : lot
        eng_join #(.W(3)) u_e (.clk, .rst_n, .last, .me(ev_down[i]), .up(ev_i[EV_DOWN+i]), .dn(ev_o[EV_DOWN+i]));
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_room: assert property (@(posedge clk) disable iff (!rst_n) cm_v_o |-> room[cm_op_o]);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
