// npu_hbf_join: two users of the four AXI ports of one HBF channel: the weight reader (hbf_rd_lane, one lane per port)
// and the control processor with its copy engine (loading, refresh, ADMIN commands). Meant for the NPU as it is.
//
//   AR   the control processor goes first, but never twice in a row while the reader waits. What has been offered stays
//        until it is taken, as AXI wants it
//   R    goes where the ID says: the reader has {lane, slot, 6'd0}, the control processor 6'h3F in the low bits, for its
//        ADMIN commands as well (ADMID of the channel is all ones)
//   AW, W, B belong to the control processor alone and do not pass through here
// The reader takes its data at any time. If the control processor cannot, it holds up its port: it should ask only
// for what it has room for.
`default_nettype none
module npu_hbf_join (
    input  wire                 clk,
    input  wire                 rst_n,
    // weight reader
    input  wire  [3:0]          rd_ar_valid,
    output logic [3:0]          rd_ar_ready,
    input  wire  [3:0][13:0]    rd_ar_id,
    input  wire  [3:0][35:0]    rd_ar_addr,
    input  wire  [3:0][7:0]     rd_ar_len,
    input  wire  [3:0][8:0]     rd_ar_user,
    output logic [3:0]          rd_r_valid,
    input  wire  [3:0]          rd_r_ready,
    // control processor
    input  wire  [3:0]          cp_ar_valid,
    output logic [3:0]          cp_ar_ready,
    input  wire  [3:0][13:0]    cp_ar_id,
    input  wire  [3:0][35:0]    cp_ar_addr,
    input  wire  [3:0][7:0]     cp_ar_len,
    input  wire  [3:0][8:0]     cp_ar_user,
    output logic [3:0]          cp_r_valid,
    input  wire  [3:0]          cp_r_ready,
    // channel; id, data and user of R go to both users
    output logic [3:0]          ar_valid,
    input  wire  [3:0]          ar_ready,
    output logic [3:0][13:0]    ar_id,
    output logic [3:0][35:0]    ar_addr,
    output logic [3:0][7:0]     ar_len,
    output logic [3:0][8:0]     ar_user,
    input  wire  [3:0]          r_valid,
    output logic [3:0]          r_ready,
    input  wire  [3:0][13:0]    r_id
);
    localparam logic [5:0] CP = 6'h3F;
    logic [3:0] held, held_cp, cp_last, cp, to_cp;
    for (genvar p = 0; p < 4; p++) begin : port
        assign cp[p]          = held[p] ? held_cp[p] : cp_ar_valid[p] && !(rd_ar_valid[p] && cp_last[p]);
        assign ar_valid[p]    = cp[p] ? cp_ar_valid[p] : rd_ar_valid[p];
        assign ar_id[p]       = cp[p] ? cp_ar_id[p]    : rd_ar_id[p];
        assign ar_addr[p]     = cp[p] ? cp_ar_addr[p]  : rd_ar_addr[p];
        assign ar_len[p]      = cp[p] ? cp_ar_len[p]   : rd_ar_len[p];
        assign ar_user[p]     = cp[p] ? cp_ar_user[p]  : rd_ar_user[p];
        assign cp_ar_ready[p] = cp[p]  && ar_ready[p];
        assign rd_ar_ready[p] = !cp[p] && ar_ready[p];
        assign to_cp[p]       = r_id[p][5:0] == CP;
        assign cp_r_valid[p]  = r_valid[p] && to_cp[p];
        assign rd_r_valid[p]  = r_valid[p] && !to_cp[p];
        assign r_ready[p]     = to_cp[p] ? cp_r_ready[p] : rd_r_ready[p];
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {held[p], held_cp[p], cp_last[p]} <= '0;
            else begin
                held[p]    <= ar_valid[p] && !ar_ready[p];
                held_cp[p] <= cp[p];
                if (ar_valid[p] && ar_ready[p]) cp_last[p] <= cp[p];
            end
`ifndef SYNTHESIS
        /* verilator lint_off SYNCASYNCNET */
        // two checks, not one joined with `and`: that one is not switched off by `disable iff` when both halves fail at the first edge (Verilator 5.054)
        a_id_rd: assert property (@(posedge clk) disable iff (!rst_n) rd_ar_valid[p] |-> rd_ar_id[p][5:0] != CP)
            else $error("npu_hbf_join: a reader uses the ID of the control processor");
        a_id_cp: assert property (@(posedge clk) disable iff (!rst_n) cp_ar_valid[p] |-> cp_ar_id[p][5:0] == CP)
            else $error("npu_hbf_join: the control processor uses an ID of the readers");
        a_ar: assert property (@(posedge clk) disable iff (!rst_n)
            ar_valid[p] && !ar_ready[p] |=> ar_valid[p] && $stable({ar_id[p], ar_addr[p], ar_len[p], ar_user[p]}))
            else $error("npu_hbf_join: a command changed before it was taken");
        /* verilator lint_on SYNCASYNCNET */
`endif
    end
endmodule
`default_nettype wire
