// m4_slice: one HBF channel, its share of HBM and the two FP4 tiles they feed.
//
// The host announces parts (half experts) in flash order. Their pages are read at
// once; the tokens may come later (tk_*). A part whose tokens are late passes
// through HBM instead of stopping the flash stream. An expert with more tokens than
// a tile has rows gets them in lots, and experts may stay in HBM for good (rj_*),
// see weight_stage.
`default_nettype none
module m4_slice #(
    parameter int BANK_LG = 5,                  // NAND planes per lane, 5 -> 128 per channel
    parameter int SLOT_LG = 6,                  // 4 x 64 x 4 KiB = 1 MiB in flight per channel
    parameter int WIN     = 8,
    parameter int ROWS    = 32,                 // tokens per tile
    parameter int XA_W    = 11,
    parameter int PART_LG = 7,
    parameter int HA_W    = 20,
    parameter int FIFO_LG = 9,
    parameter int HM_W    = HA_W,               // HBM address; more than the ring when experts stay there
    parameter int TAG_W   = PART_LG + 2         // name of a lot of tokens
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 cfg_stage,
    input  wire  [HA_W:0]       cfg_ring,       // how full the ring may get, in words; all 2**HA_W words belong to it
    input  wire                 cfg_s32,        // a scale per 32 weights (MXFP4) instead of 16
    input  wire  [1:0][5:0]     cfg_grps,
    input  wire  [1:0][6:0]     cfg_units,
    input  wire  [1:0][5:0]     cfg_pad,
    input  wire  [1:0][15:0]    cfg_pages,      // flash pages per lane of a part

    input  wire                 pt_valid,
    output logic                pt_ready,
    input  wire                 pt_kind,
    input  wire  [1:0]          pt_layer,
    input  wire  [21:0]         pt_page,
    output logic [PART_LG-1:0]  pt_slot,
    input  wire                 tk_valid,
    output logic                tk_ready,
    input  wire  [PART_LG-1:0]  tk_slot,
    input  wire  [TAG_W-1:0]    tk_tag,         // comes back with the results
    input  wire  [6:0]          tk_tok,
    input  wire  [XA_W-1:0]     tk_x,
    input  wire                 tk_last,
    output logic                nx_valid,       // this slot can take its next lot
    output logic [PART_LG-1:0]  nx_slot,
    input  wire                 rj_valid,       // a part that stays in HBM, its tokens are there
    output logic                rj_ready,
    input  wire  [TAG_W-1:0]    rj_tag,
    input  wire                 rj_kind,
    input  wire  [1:0]          rj_layer,
    input  wire  [HM_W-1:0]     rj_addr,
    input  wire  [6:0]          rj_tok,
    input  wire  [XA_W-1:0]     rj_x,

    // activations, one word per bank and cycle: bank b holds the words whose address is b modulo 4
    input  wire  [3:0]          x_we,
    input  wire  [3:0][$clog2(ROWS)-1:0] x_row,
    input  wire  [3:0][XA_W-3:0] x_addr,        // word address / 4
    input  wire  [3:0][71:0]    x_data,

    // HBF, four AXI read ports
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

    // HBM, 256-byte words
    output logic                hw_valid,
    input  wire                 hw_ready,
    output logic [HM_W-1:0]     hw_addr,
    output logic [2047:0]       hw_data,
    output logic                hr_valid,
    input  wire                 hr_ready,
    output logic [HM_W-1:0]     hr_addr,
    input  wire                 hd_valid,
    input  wire  [2047:0]       hd_data,

    // results have no ready: a group starts only with y_room, and yg_* says how many rows it will send
    input  wire  [1:0]          y_room,
    output logic [1:0]          yg_valid,
    output logic [1:0][6:0]     yg_tok,
    output logic [1:0]          y_valid,        // [0] tile A, live; [1] tile B, by way of HBM
    output logic [1:0][TAG_W:0] y_tag,          // {0, tk_tag} or {1, rj_tag}
    output logic [1:0][5:0]     y_grp,
    output logic [1:0][6:0]     y_row,
    output logic [1:0][3:0][7:0][57:0] y_data,
    output logic [3:0]          ev_fatal,
    output logic [3:0]          ev_refresh,
    output logic                ev_part,        // a part has come from flash completely
    output logic [1:0]          ev_tile         // a tile takes 256 bytes this cycle
);
    logic [3:0]        lane_rdy, l_v;
    logic [3:0][511:0] l_d;
    logic              st_rdy, pt_go, l_go, i_ready;
    assign pt_ready = st_rdy && (&lane_rdy);
    assign pt_go    = pt_valid && pt_ready;
    assign l_go     = (&l_v) && i_ready;        // the four lanes move in lockstep

    for (genvar p = 0; p < 4; p++) begin : lane
        logic                bwe, bre;
        logic [SLOT_LG+5:0]  bwa, bra;
        logic [511:0]        bwd, brd;
        hbf_rd_lane #(.BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .WIN(WIN)) u_rd (
            .clk, .rst_n, .lane_id(2'(p)), .cfg_burst(1'b1),
            .cmd_valid(pt_go), .cmd_ready(lane_rdy[p]),
            .cmd_page(pt_page), .cmd_groups(cfg_pages[pt_kind]), .cmd_grp_pages((SLOT_LG+1)'(1)), .cmd_replay(8'd1),
            .ar_valid(ar_valid[p]), .ar_ready(ar_ready[p]), .ar_id(ar_id[p]), .ar_addr(ar_addr[p]),
            .ar_len(ar_len[p]), .ar_user(ar_user[p]),
            .r_valid(r_valid[p]), .r_ready(r_ready[p]), .r_id(r_id[p]), .r_data(r_data[p]), .r_user(r_user[p]),
            .buf_we(bwe), .buf_waddr(bwa), .buf_wdata(bwd), .buf_re(bre), .buf_raddr(bra), .buf_rdata(brd),
            .w_valid(l_v[p]), .w_ready(l_go), .w_data(l_d[p]),
            .ev_fatal(ev_fatal[p]), .ev_refresh(ev_refresh[p]), .ev_code(), .ev_page());
        ram_1r1w #(.AW(SLOT_LG+6), .DW(512)) u_buf (
            .clk, .we(bwe), .waddr(bwa), .wdata(bwd), .re(bre), .raddr(bra), .rdata(brd));
    end

    logic [1:0]              sg_v, sg_r, w_v, w_r;
    logic [1:0][TAG_W:0]     sg_tag;
    logic [1:0][5:0]         sg_grp;
    logic [1:0][6:0]         sg_units, sg_tok;
    logic [1:0][XA_W-1:0]    sg_x;
    logic [1:0][2047:0]      w_d;
    logic                    fb_we, fb_re;
    logic [FIFO_LG-1:0]      fb_wa, fb_ra;
    assign ev_tile = w_v & w_r;

    weight_stage #(.PART_LG(PART_LG), .HA_W(HA_W), .FIFO_LG(FIFO_LG), .XA_W(XA_W), .HM_W(HM_W), .TAG_W(TAG_W)) u_stage (
        .clk, .rst_n, .cfg_stage, .cfg_ring, .cfg_s32, .cfg_grps, .cfg_units, .cfg_pad,
        .pt_valid(pt_go), .pt_ready(st_rdy), .pt_kind, .pt_layer, .pt_slot, .tk_valid, .tk_ready, .tk_slot, .tk_tag, .tk_tok, .tk_x, .tk_last,
        .nx_valid, .nx_slot, .rj_valid, .rj_ready, .rj_tag, .rj_kind, .rj_layer, .rj_addr, .rj_tok, .rj_x,
        .i_valid(&l_v), .i_ready, .i_data(l_d), .ev_part,
        .hw_valid, .hw_ready, .hw_addr, .hw_data, .hr_valid, .hr_ready, .hr_addr, .hd_valid,
        .fb_we, .fb_waddr(fb_wa), .fb_re, .fb_raddr(fb_ra),
        .sg_valid(sg_v), .sg_ready(sg_r), .sg_tag, .sg_grp, .sg_units, .sg_x, .sg_tok,
        .w_valid(w_v), .w_ready(w_r), .w_data(w_d[0]), .y_room);
    assign yg_valid = sg_v & sg_r;
    assign yg_tok   = sg_tok;
    for (genvar p = 0; p < 4; p++) begin : back
        ram_1r1w #(.AW(FIFO_LG), .DW(512)) u_fifo (
            .clk, .we(fb_we), .waddr(fb_wa), .wdata(hd_data[p*512 +: 512]), .re(fb_re), .raddr(fb_ra), .rdata(w_d[1][p*512 +: 512]));
    end

    // Which tile works on a group is decided when its weights arrive, so both must reach the
    // activations of every part. One copy is enough: a tile reads a word per beat, and each row
    // has four banks. If both want the same bank, tile A waits, because the link leaves it one
    // cycle in four anyway. Row t repeats what row 0 did t cycles before: one comparison will do.
    logic [1:0]                       x_req;
    logic [1:0][ROWS-1:0]             x_re;
    logic [1:0][ROWS-1:0][XA_W-1:0]   x_ra;
    logic [1:0][ROWS-1:0][71:0]       x_rd;
    logic                             x_clash;
    assign x_clash = x_req[1] && x_ra[1][0][1:0] == x_ra[0][0][1:0];
    for (genvar r = 0; r < ROWS; r++) begin : act
        logic [1:0][1:0]  sel;
        logic [3:0][71:0] q;
        always_ff @(posedge clk) for (int t = 0; t < 2; t++) if (x_re[t][r]) sel[t] <= x_ra[t][r][1:0];
        for (genvar b = 0; b < 4; b++) begin : bank
            logic hit_a, hit_b;
            assign hit_a = x_re[0][r] && x_ra[0][r][1:0] == 2'(b);
            assign hit_b = x_re[1][r] && x_ra[1][r][1:0] == 2'(b);
            ram_1r1w #(.AW(XA_W-2), .DW(72)) u_ram (
                .clk, .we(x_we[b] && x_row[b] == ($clog2(ROWS))'(r)), .waddr(x_addr[b]), .wdata(x_data[b]),
                .re(hit_a || hit_b), .raddr(hit_b ? x_ra[1][r][XA_W-1:2] : x_ra[0][r][XA_W-1:2]), .rdata(q[b]));
`ifndef SYNTHESIS
            /* verilator lint_off SYNCASYNCNET */
            a_bank: assert property (@(posedge clk) disable iff (!rst_n) !(hit_a && hit_b));
            /* verilator lint_on SYNCASYNCNET */
`endif
        end
        assign x_rd[0][r] = q[sel[0]];
        assign x_rd[1][r] = q[sel[1]];
    end
    for (genvar t = 0; t < 2; t++) begin : tile
        mac_tile_fp4_core #(.ROWS(ROWS), .XA_W(XA_W), .TAG_W(TAG_W+1)) u_mac (
            .clk, .rst_n, .cfg_s32, .seg_valid(sg_v[t]), .seg_ready(sg_r[t]), .seg_tag(sg_tag[t]), .seg_first(sg_grp[t]), .seg_groups(6'd1),
            .seg_units(sg_units[t]), .seg_x(sg_x[t]), .seg_tok(sg_tok[t]),
            .x_req(x_req[t]), .x_gnt(t == 1 || !x_clash), .x_re(x_re[t]), .x_raddr(x_ra[t]), .x_rdata(x_rd[t]),
            .w_valid(w_v[t]), .w_ready(w_r[t]), .w_data(w_d[t]),
            .y_valid(y_valid[t]), .y_tag(y_tag[t]), .y_grp(y_grp[t]), .y_row(y_row[t]), .y_data(y_data[t]));
    end
endmodule
`default_nettype wire
