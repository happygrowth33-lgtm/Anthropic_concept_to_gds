// mem_end: the end of a memory port at the HBM. It stands between hbm_ctrl and its two clients: the memory node (writes, reads of blocks) and the ring
// link of a flash channel (writes and reads of words, port R).
//
// Writes: the ring goes first, a word of the node takes the cycles that the ring leaves free. After `age_max` cycles of waiting it gets one cycle for
// sure; in this cycle the ring may give neither a write nor a read, so none of its reads ever passes a write of its own that waits.
// up_ok goes back when hbm_ctrl has taken a word: from this cycle on every read that hbm_ctrl takes, from whomever, returns it (its ports promise this
// for the writes taken before or together with a read). The ACK in the network waits for up_ok; that is the whole order rule (soc.md, R23).
// Reads: hbm_ctrl reads whole blocks today (WHOLE = 1), the words that were not asked for end here. With a controller that takes the mask (WHOLE = 0)
// nothing is dropped.
// Every word and every request that the node sends has a place here, so neither ever holds up the link: 32 words, 32 requests.
`default_nettype none
module mem_end import mem_pkg::*, hbm_pkg::*; #(
    parameter int MD    = 2048,
    parameter int AGE   = 32,
    parameter bit WHOLE = 1'b1,
    parameter bit NEAR  = 1'b0,                 // 1: the near link writes the word store, and up_valid says that one more word is complete in there
    localparam int BA_N = A_W - BLK_LG,         // number of a block
    localparam int QW   = MD / 4
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire hbm_cfg_t           cfg_def,    // settings until the first ones come from the node
    output hbm_cfg_t                cfg,        // for hbm_ctrl
    // node
    input  wire                     up_valid,
    output wire                     up_ready,
    input  wire  [UP_W-1:0]         up_d,
    output logic                    up_ok,
    input  wire                     kq_valid,
    output wire                     kq_ready,
    input  wire  [BA_N-1:0]         kq_block,
    input  wire  [TAG_W-1:0]        kq_tag,
    input  wire  [15:0]             kq_mask,
    output wire                     dn_valid,
    output wire  [TAG_W-1:0]        dn_tag,
    output wire  [3:0]              dn_word,
    output wire                     dn_last,
    output wire  [MD-1:0]           dn_d,
    // ring link: as port R of hbm_ctrl
    input  wire                     hw_valid,
    output wire                     hw_ready,
    input  wire  [A_W-1:0]          hw_addr,
    input  wire  [MD-1:0]           hw_data,
    input  wire                     hr_valid,
    output wire                     hr_ready,
    // hbm_ctrl; hr_addr, hd_valid and hd_data go straight from the ring link to it and back
    output wire                     m_hw_valid,
    input  wire                     m_hw_ready,
    output wire  [A_W-1:0]          m_hw_addr,
    output wire  [MD-1:0]           m_hw_data,
    output wire                     m_hr_valid,
    input  wire                     m_hr_ready,
    output wire                     m_kr_valid,
    input  wire                     m_kr_ready,
    output wire  [BA_N-1:0]         m_kr_addr,
    output wire  [TAG_W-1:0]        m_kr_tag,
    output wire  [15:0]             m_kr_mask,
    input  wire                     m_kd_valid,
    input  wire                     m_kd_last,
    input  wire  [TAG_W-1:0]        m_kd_tag,
    input  wire  [3:0]              m_kd_word,
    input  wire  [MD-1:0]           m_kd_data,
    // RAM: 32 words that wait for hbm_ctrl, a bank for each quarter with 7 bits of the address
    output wire  [3:0]              ws_we,
    output wire  [WO_LG-1:0]        ws_waddr,
    output wire  [QW+6:0]           ws_wdata,
    output wire                     ws_re,
    output wire  [WO_LG-1:0]        ws_raddr,
    input  wire  [3:0][QW+6:0]      ws_rdata
);
    // ------------------------------------------------------------ words of the node
    logic [1:0]             beat;
    wire                    ws_full, n_any, n_get;
    logic [UP_AW-1:0]       n_a;                // {what, word of the port}
    logic [MD-1:0]          n_d;
    assign up_ready = !ws_full;
    assign ws_we    = NEAR ? 4'd0 : {4{up_valid && up_ready}} & (4'd1 << beat);
    assign ws_wdata = {up_d[UP_W-1 -: 7], up_d[QW-1:0]};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                             beat <= '0;
        else if (up_valid && up_ready && !NEAR) beat <= beat + 1'b1;
    wire                    ws_put  = up_valid && up_ready && (NEAR || beat == 2'd3);
    mem_fifo_ptr #(.LG(WO_LG)) u_ws (.clk, .rst_n, .put(ws_put), .waddr(ws_waddr), .full(ws_full), .re(ws_re), .raddr(ws_raddr), .valid(n_any), .get(n_get));
    always_comb for (int b = 0; b < 4; b++) {n_a[7*b +: 7], n_d[b*QW +: QW]} = ws_rdata[b];
    wire  [2:0]             n_what = n_a[UP_AW-1 -: 3];
    wire                    n_v    = n_any && n_what == UP_WRITE;       // anything else goes no further than here
    wire                    n_cfg  = n_any && n_what != UP_WRITE;

    // ------------------------------------------------------------ who writes
    logic                   mine;               // this cycle belongs to the node
    logic [5:0]             age, age_max;
    wire                    n_sel  = n_v && (mine || !hw_valid);
    wire                    n_took = n_sel && m_hw_ready;
    assign m_hw_valid = n_v || (hw_valid && !mine);
    assign m_hw_addr  = n_sel ? n_a[A_W-1:0] : hw_addr;
    assign m_hw_data  = n_sel ? n_d : hw_data;
    assign hw_ready   = m_hw_ready && !mine;
    assign m_hr_valid = hr_valid && !mine;
    assign hr_ready   = m_hr_ready && !mine;
    assign n_get      = n_took || n_cfg;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            mine  <= 1'b0;
            age   <= '0;
            up_ok <= 1'b0;
        end else begin
            up_ok <= n_get;
            if (!n_v || n_took)     {mine, age} <= '0;
            else if (age == age_max) mine <= 1'b1;
            else                    age  <= age + 1'b1;
        end

    // ------------------------------------------------------------ settings
    localparam int CW = $bits(hbm_cfg_t);
    if (CW > 186) begin : g_cw $error("mem_end: the settings of hbm_ctrl reach into the six bits of age_max"); end
    logic                   cfg_own;
    logic [CW-1:0]          cfg_q;
    logic [255:0]           cfg_w;              // 64 bits in every quarter, whatever its width
    always_comb for (int b = 0; b < 4; b++) cfg_w[64*b +: 64] = n_d[b*QW +: 64];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                           cfg_own <= 1'b0;
        else if (n_cfg && n_what == UP_CFG)   cfg_own <= 1'b1;
    always_ff @(posedge clk) if (n_cfg && n_what == UP_CFG) cfg_q <= cfg_w[CW-1:0];
    assign cfg = cfg_own ? hbm_cfg_t'(cfg_q) : cfg_def;
    always_ff @(posedge clk or negedge rst_n)                               // the highest six bits: cycles of waiting beside the ring, 0: AGE
        if (!rst_n)                         age_max <= 6'(AGE);
        else if (n_cfg && n_what == UP_CFG) age_max <= cfg_w[191:186] == '0 ? 6'(AGE) : cfg_w[191:186];

    // ------------------------------------------------------------ blocks for the node
    wire                    kq_full;
    assign kq_ready = !kq_full;
    mem_fifo #(.W(KQ_W), .LG(TAG_W)) u_kq (.clk, .rst_n, .put(kq_valid && kq_ready), .d({kq_mask, kq_tag, kq_block}), .full(kq_full),
        .valid(m_kr_valid), .get(m_kr_valid && m_kr_ready), .q({m_kr_mask, m_kr_tag, m_kr_addr}));

    if (WHOLE) begin : g_whole                  // a block comes in one piece, words 0 to 15
        logic [15:0]        mask [1 << TAG_W];
        logic [15:0]        left_q;             // what is wanted of the words that still come
        logic [3:0]         word_q;
        logic               first;
        wire  [15:0]        left = first ? mask[m_kd_tag] : left_q;
        wire  [3:0]         word = first ? 4'd0 : word_q;
        always_ff @(posedge clk) if (kq_valid && kq_ready) mask[kq_tag] <= kq_mask;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n)          first <= 1'b1;
            else if (m_kd_valid) first <= m_kd_last;
        always_ff @(posedge clk) if (m_kd_valid) begin
            left_q <= left >> 1;
            word_q <= word + 1'b1;
        end
        assign dn_valid = m_kd_valid && left[0];
        assign dn_word  = word;
        assign dn_last  = left[15:1] == '0;
    end else begin : g_piece
        assign dn_valid = m_kd_valid;
        assign dn_word  = m_kd_word;
        assign dn_last  = m_kd_last;
    end
    assign dn_tag = m_kd_tag;
    assign dn_d   = m_kd_data;

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_room:  assert property (@(posedge clk) disable iff (!rst_n) (up_valid |-> up_ready) and (kq_valid |-> kq_ready)) else $error("mem_end: no room");
    a_pass:  assert property (@(posedge clk) disable iff (!rst_n) hw_valid && !hw_ready |-> !hr_ready) else $error("mem_end: a ring read passes its write");
    a_kpass: assert property (@(posedge clk) disable iff (!rst_n) m_kr_valid && m_kr_ready |-> m_hw_ready) else $error("mem_end: a read passes a write");
    a_mask:  assert property (@(posedge clk) disable iff (!rst_n) kq_valid |-> kq_mask != '0) else $error("mem_end: a request for nothing");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
