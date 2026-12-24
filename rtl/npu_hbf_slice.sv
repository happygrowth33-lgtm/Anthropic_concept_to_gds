// npu_hbf_slice: one HBF channel and the NPU tile it feeds (1/16 of a stack).
`default_nettype none
module npu_hbf_slice #(
    parameter int BANK_LG = 4,                  // banks per lane, 4 -> 64 per channel
    parameter int SLOT_LG = 6,                  // 4 x 64 x 4 KiB = 1 MiB weight buffer
    parameter int WIN     = 8,
    parameter int ROWS    = 64,
    parameter int XA_W    = 10
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 cfg_burst,
    input  wire                 cfg_int4,
    input  wire  [9:0]          cfg_din_blk,
    input  wire  [3:0]          cfg_unit_grps,
    input  wire  [7:0]          cfg_replay,
    input  wire  [6:0]          cfg_tok,

    input  wire                 cmd_valid,
    output logic                cmd_ready,
    input  wire  [21:0]         cmd_page,
    input  wire  [15:0]         cmd_groups,
    input  wire  [SLOT_LG:0]    cmd_grp_pages,

    input  wire                 x_we,
    input  wire  [$clog2(ROWS)-1:0] x_row,
    input  wire  [XA_W-1:0]     x_addr,
    input  wire  [127:0]        x_data,

    output logic [3:0]          ar_valid,
    input  wire  [3:0]          ar_ready,
    output logic [3:0][13:0]    ar_id,
    output logic [3:0][35:0]    ar_addr,
    output logic [3:0][7:0]     ar_len,
    output logic [3:0][8:0]     ar_user,
    input  wire  [3:0]          r_valid,
    output logic [3:0]          r_ready,
    input  wire  [3:0][13:0]    r_id,
    input  wire  [3:0][511:0]   r_data,
    input  wire  [3:0][8:0]     r_user,

    output logic                y_valid,
    output logic [3:0][7:0][31:0] y_data,
    output logic [3:0]          ev_fatal,
    output logic [3:0]          ev_refresh,
    output logic                w_beat          // one 256-byte weight block consumed
);
    logic [3:0]        lane_rdy, w_v;
    logic [3:0][511:0] w_d;
    logic              go;
    assign cmd_ready = &lane_rdy;
    assign go        = &w_v;                    // the four lanes move in lockstep
    assign w_beat    = go;

    for (genvar p = 0; p < 4; p++) begin : lane
        logic                bwe, bre;
        logic [SLOT_LG+5:0]  bwa, bra;
        logic [511:0]        bwd, brd;
        hbf_rd_lane #(.BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .WIN(WIN)) u_rd (
            .clk, .rst_n, .lane_id(2'(p)), .cfg_burst,
            .cmd_valid(cmd_valid && cmd_ready), .cmd_ready(lane_rdy[p]),
            .cmd_page, .cmd_groups, .cmd_grp_pages, .cmd_replay(cfg_replay),
            .ar_valid(ar_valid[p]), .ar_ready(ar_ready[p]), .ar_id(ar_id[p]), .ar_addr(ar_addr[p]),
            .ar_len(ar_len[p]), .ar_user(ar_user[p]),
            .r_valid(r_valid[p]), .r_ready(r_ready[p]), .r_id(r_id[p]), .r_data(r_data[p]), .r_user(r_user[p]),
            .buf_we(bwe), .buf_waddr(bwa), .buf_wdata(bwd), .buf_re(bre), .buf_raddr(bra), .buf_rdata(brd),
            .w_valid(w_v[p]), .w_ready(go), .w_data(w_d[p]),
            .ev_fatal(ev_fatal[p]), .ev_refresh(ev_refresh[p]), .ev_code(), .ev_page());
        ram_1r1w #(.AW(SLOT_LG+6), .DW(512)) u_buf (
            .clk, .we(bwe), .waddr(bwa), .wdata(bwd), .re(bre), .raddr(bra), .rdata(brd));
    end

    mac_tile #(.ROWS(ROWS), .XA_W(XA_W)) u_mac (
        .clk, .rst_n, .cfg_int4, .cfg_din_blk, .cfg_unit_grps, .cfg_replay, .cfg_tok,
        .x_we, .x_row, .x_addr, .x_data, .w_valid(go), .w_data(w_d), .y_valid, .y_data);
endmodule
`default_nettype wire
