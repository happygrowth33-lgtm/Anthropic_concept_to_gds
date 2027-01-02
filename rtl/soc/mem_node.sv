// mem_node: a memory port, the half that sits in the network (soc.md, 6). It takes requests and writes out of the two planes and sends answers and ACKs.
//
//   second plane -> request queue (512 fields) -> groups: count the members -> a free read place -> the end asks HBM
//   words of a block -> read buffer (32 blocks) -> block complete -> its words, one per cycle, some as E4M3 -> memory plane, or second plane (HRD)
//   whole words -> 128 write places \
//   quarters    -> 70 collector words -> to the end in four beats -> stored -> ACK
//
// Nothing that comes in can be stopped: whoever sends has counted the places (soc.md, 5.5). What breaks a rule sets a bit in `err` and the node goes on.
//
// Order (soc.md, R23): the ACK of a word leaves after the end has said that hbm_ctrl has it. Every field has a read of its own, which goes to HBM after the
// field has arrived (a group: after its last member). So nobody ever gets an answer from a read that is older than the ACK he has seen.
//
// A single quarter (HWQ, single = 1) changes 64 bytes of a word, but HBM writes 256: the node locks the word, waits until all words that it sent before
// are stored, reads the word, puts the quarter in and sends it. Other writes to this word wait meanwhile, all others go on. One at a time.
`default_nettype none
module mem_node import mesh_pkg::*, soc_rec_pkg::*, mem_pkg::*, hbm_pkg::hbm_cfg_t; #(
    parameter int MD    = 2048,                 // 256 for small benches: a quarter is then 64 bits, and there is no conversion
    parameter int GI_W  = 15,                   // 2^GI_W group counters
    parameter int RQ_LG = 9,                    // request queue
    parameter int Y_MID = Y_MID_DEF,            // row of the vector tiles and of the bridge
    parameter int X_BR  = 9,
    parameter bit WHOLE = 1'b1,                 // hbm_ctrl reads whole blocks: only for the count of what was read
    localparam int QW   = MD / 4,
    localparam int BA_N = A_W - BLK_LG,
    localparam int MW   = HDR_MEM + MD,
    localparam int SW   = HDR_SEC + EXTRA_W + 512
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  [3:0]              x,
    input  wire  [4:0]              y,
    input  wire                     die,
    input  wire hbm_cfg_t           cfg_def,    // what the registers +0x200 hold after the reset
    input  wire  [1:0][N_PORT-1:0][31:0] cnt_sent,      // of the mesh_node, for the registers +0x180
    input  wire  [1:0][N_PORT-1:0][31:0] cnt_blocked,
    output wire                     err,
    // network, as the socket of mesh_node
    output logic                    mi_valid,
    input  wire                     mi_ready,
    output logic [MW-1:0]           mi_d,
    input  wire                     mo_valid,
    input  wire  [MW-1:0]           mo_d,
    output logic                    si_valid,
    input  wire                     si_ready,
    output logic [SW-1:0]           si_d,
    input  wire                     so_valid,
    input  wire  [SW-1:0]           so_d,
    // end of the port
    output logic                    up_valid,
    input  wire                     up_ready,
    output logic [UP_W-1:0]         up_d,
    input  wire                     up_ok,      // hbm_ctrl has the next word
    output logic                    kq_valid,
    input  wire                     kq_ready,
    output logic [BA_N-1:0]         kq_block,
    output logic [TAG_W-1:0]        kq_tag,
    output logic [15:0]             kq_mask,
    input  wire                     dn_valid,
    input  wire  [TAG_W-1:0]        dn_tag,
    input  wire  [3:0]              dn_word,
    input  wire                     dn_last,
    input  wire  [MD-1:0]           dn_d,
    // RAMs, one cycle from re to data, which stay until the next re
    output wire                     rq_we,      // request queue 512 x 100
    output wire  [RQ_LG-1:0]        rq_waddr,
    output wire  [FIELD_W-1:0]      rq_wdata,
    output wire                     rq_re,
    output wire  [RQ_LG-1:0]        rq_raddr,
    input  wire  [FIELD_W-1:0]      rq_rdata,
    output wire                     gc_we,      // group counters 32,768 x 7
    output wire  [GI_W-1:0]         gc_waddr,
    output wire  [6:0]              gc_wdata,
    output wire                     gc_re,
    output wire  [GI_W-1:0]         gc_raddr,
    input  wire  [6:0]              gc_rdata,
    output wire                     rb_we,      // read buffer 512 x 2,048
    output wire  [TAG_W+3:0]        rb_waddr,
    output wire  [MD-1:0]           rb_wdata,
    output wire                     rb_re,
    output wire  [TAG_W+3:0]        rb_raddr,
    input  wire  [MD-1:0]           rb_rdata,
    output wire                     wp_we,      // write places 128 x 2,048, read by quarters
    output wire  [WP_LG-1:0]        wp_waddr,
    output wire  [MD-1:0]           wp_wdata,
    output wire  [3:0]              wp_re,
    output wire  [WP_LG-1:0]        wp_raddr,
    input  wire  [3:0][QW-1:0]      wp_rdata,
    output wire                     wq_we,      // order of the whole words 128 x 32
    output wire  [WP_LG-1:0]        wq_waddr,
    output wire  [WP_LG+A_W-1:0]    wq_wdata,
    output wire                     wq_re,
    output wire  [WP_LG-1:0]        wq_raddr,
    input  wire  [WP_LG+A_W-1:0]    wq_rdata,
    output logic [3:0]              cw_we,      // collectors 4 x 70 x 512
    output logic [3:0][CW_LG-1:0]   cw_waddr,
    output logic [3:0][QW-1:0]      cw_wdata,
    output wire  [3:0]              cw_re,
    output wire  [CW_LG-1:0]        cw_raddr,
    input  wire  [3:0][QW-1:0]      cw_rdata,
    output wire  [1:0]              cq_we,      // order of the collected words 70 x 48: [0] complete ones, [1] single quarters
    output wire  [1:0][CW_LG-1:0]   cq_waddr,
    output wire  [47:0]             cq_wdata,
    output wire  [1:0]              cq_re,
    output wire  [1:0][CW_LG-1:0]   cq_raddr,
    input  wire  [1:0][47:0]        cq_rdata
);
    localparam int NTAG = 1 << TAG_W;

    // ------------------------------------------------------------ registers of the node, see the end of the file
    logic [1:0]             hold;               // [0] requests, [1] writes
    logic [6:0]             err_new;

    // ------------------------------------------------------------ second plane comes in
    logic                   s1_v;
    logic [SW-1:0]          s1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) s1_v <= 1'b0;
        else        s1_v <= so_valid;
    always_ff @(posedge clk) if (so_valid) s1 <= so_d;
    wire  [511:0]           s1_d    = s1[511:0];
    wire  [63:0]            s1_ex   = s1[512 +: EXTRA_W];
    wire  [24:0]            s1_a    = s1[512 + EXTRA_W + HDR_ADDR_LSB +: HDR_ADDR_W];
    wire  [3:0]             s1_kind = s1[512 + EXTRA_W + HDR_KIND_LSB +: HDR_KIND_W];
    wire                    s1_req  = s1_v && s1_kind == 4'(KIND_REQ);
    wire                    s1_hwq  = s1_v && s1_kind == 4'(KIND_HWQ);
    wire  [1:0]             s1_op   = s1_a[A_REG_OP_LSB +: A_REG_OP_W];
    wire                    s1_reg  = s1_v && s1_kind == 4'(KIND_REG) && !s1_op[1];     // 0 read, 1 write
    assign err_new[1] = s1_v && !(s1_req || s1_hwq || s1_reg);

    // ------------------------------------------------------------ request queue: the field of our column
    wire  [2:0]             col  = 3'(x - 4'd1);
    wire  [63:0]            s1_f = s1_d[64*col +: 64];
    wire                    rq_full, rq_v, g0_go;
    assign rq_we      = s1_req && s1_f[F_REQ_FIELD_VALID_LSB] && !rq_full;
    assign rq_wdata   = to_field(s1_f, s1_ex);
    assign err_new[5] = s1_req && s1_f[F_REQ_FIELD_VALID_LSB] && rq_full;
    mem_fifo_ptr #(.LG(RQ_LG)) u_rq (.clk, .rst_n, .put(rq_we), .waddr(rq_waddr), .full(rq_full), .re(rq_re), .raddr(rq_raddr), .valid(rq_v), .get(g0_go));

    // ------------------------------------------------------------ groups: only the last member goes on
    field_t                 g0, g1;
    logic                   g1_v, g1_fw;        // the count that the RAM shows is old: the member before has just changed it
    logic [6:0]             g1_cnt;
    logic [GI_W:0]          swept;              // counters that are zero since the reset
    assign g0 = rq_rdata;
    wire                    g0_grp  = g0.members != '0;
    wire                    g1_grp  = g1.members != '0;
    wire                    g0_zero = swept[GI_W] || g0.gidx[GI_W-1:0] < swept[GI_W-1:0];
    wire  [6:0]             cnt     = (g1_fw ? g1_cnt : gc_rdata) + 7'd1;
    wire                    g1_all  = !g1_grp || cnt >= g1.members;
    wire                    is_ready;           // the next stage takes a field
    wire                    g1_go   = g1_v && (!g1_all || is_ready);
    wire                    gc_put  = g1_go && g1_grp;
    assign g0_go    = rq_v && !hold[0] && (!g0_grp || g0_zero) && (!g1_v || g1_go);
    assign gc_re    = g0_go && g0_grp;
    assign gc_raddr = g0.gidx[GI_W-1:0];
    assign gc_we    = gc_put || !swept[GI_W];
    assign gc_waddr = gc_put ? g1.gidx[GI_W-1:0] : swept[GI_W-1:0];
    assign gc_wdata = gc_put && !g1_all ? cnt : '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            g1_v  <= 1'b0;
            swept <= '0;
        end else begin
            g1_v <= g0_go || (g1_v && !g1_go);
            if (!swept[GI_W] && !gc_put) swept <= swept + 1'b1;
        end
    always_ff @(posedge clk) if (g0_go) begin
        g1     <= g0;
        g1_fw  <= gc_put && g1.gidx[GI_W-1:0] == g0.gidx[GI_W-1:0];
        g1_cnt <= gc_wdata;
    end

    // ------------------------------------------------------------ a free read place, and the request goes to the end
    typedef struct packed {
        logic        rmw;                       // for a single quarter: goes into the collector
        logic        rfar;
        logic [1:0]  conv;
        logic [1:0]  rkind;
        logic [16:0] ym;
        logic [9:0]  xm;
        logic [16:0] place;
        logic [3:0]  more;
        logic [3:0]  word;
    } slot_t;
    slot_t                  slot [NTAG];
    logic [NTAG-1:0]        tag_free, tag_open; // not in use; the end still has to bring words
    logic                   ft_v, mr_v;         // a tag stands ready; the word of a single quarter has to be read
    logic [TAG_W-1:0]       ft, ft_n, cu_tag;
    logic [A_W-1:0]         lk_a;
    wire                    cu_end;             // the last word of place cu_tag leaves the read buffer
    wire                    is_room = ft_v && (!kq_valid || kq_ready);
    wire                    is_go   = is_room && (mr_v || (g1_v && g1_all));
    wire                    mr_go   = is_room && mr_v;
    assign is_ready = is_room && !mr_v;
    wire  [1:0]             g1_conv = MD == 2048 && g1.rkind != 2'd3 ? g1.conv : 2'd0;
    wire  [4:0]             g1_top  = {1'b0, g1.word[3:0]} + {1'b0, g1.more};
    wire                    g1_bad  = g1_conv != g1.conv || g1.conv == 2'd3 || g1.more[3] || g1.word[3:0] < {2'd0, g1.conv[0], g1.conv[1]};     // of a conversion
    assign err_new[4] = is_go && !mr_v && (g1_top[4] || g1.members > 7'd64 || (g1.conv != '0 && g1_bad));
    always_comb begin
        ft_n = '0;
        for (int i = NTAG - 1; i >= 0; i--) if (tag_free[i]) ft_n = TAG_W'(i);
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            tag_free <= '1;
            tag_open <= '0;
            ft_v     <= 1'b0;
            kq_valid <= 1'b0;
        end else begin
            if (!ft_v || is_go) begin
                ft_v           <= tag_free != '0;
                tag_free[ft_n] <= 1'b0;
            end
            if (cu_end) tag_free[cu_tag] <= 1'b1;
            if (dn_valid && dn_last) tag_open[dn_tag] <= 1'b0;
            if (is_go)               tag_open[ft]     <= 1'b1;
            if (!kq_valid || kq_ready) kq_valid <= is_go;
        end
    always_ff @(posedge clk) begin
        if (!ft_v || is_go) ft <= ft_n;
        if (is_go) begin
            kq_tag   <= ft;
            kq_block <= mr_v ? lk_a[A_W-1:BLK_LG] : g1.word[A_W-1:BLK_LG];
            kq_mask  <= mr_v ? 16'd1 << lk_a[3:0] : need(g1_conv, g1.word[3:0], g1.more);
            slot[ft] <= mr_v ? '{rmw: 1'b1, word: lk_a[3:0], default: '0}
                             : '{rmw: 1'b0, rfar: g1.rfar, conv: g1_conv, rkind: g1.rkind, ym: g1.ym, xm: g1.xm, place: g1.place, more: g1.more,
                                 word: g1.word[3:0]};
        end
    end

    // ------------------------------------------------------------ read buffer: a block is sent when it is complete
    assign rb_we      = dn_valid;
    assign rb_waddr   = {dn_tag, dn_word};
    assign rb_wdata   = dn_d;
    assign err_new[6] = dn_valid && !tag_open[dn_tag];
    wire                    rd_v, rd_get;
    wire  [TAG_W-1:0]       rd_tag;
    mem_fifo #(.W(TAG_W), .LG(TAG_W)) u_rd (.clk, .rst_n, .put(dn_valid && dn_last), .d(dn_tag), .full(), .valid(rd_v), .get(rd_get), .q(rd_tag));

    // next and current field; what a step reads
    slot_t                  nx, cu;
    logic                   nx_v, cu_v, cu_ph;  // cu_ph: the scales are read, now the codes
    logic                   cu_1, b_1, c_1;     // first word of the field
    logic [TAG_W-1:0]       nx_tag;
    logic [3:0]             cu_w, cu_n;         // word, words after it
    logic [16:0]            cu_a;               // addr of its answer
    typedef enum logic [2:0] {OP_WORD, OP_SCALE, OP_CODE, OP_HRD, OP_RMW} op_e;
    op_e                    a_op, b_op, c_op;
    logic                   b_v, c_v;
    wire                    b_go, c_done;
    wire                    a_go    = cu_v && (!b_v || b_go);
    wire                    a_conv  = cu.conv != '0;
    wire  [3:0]             a_no    = code_no(cu.conv, cu_w);
    wire                    a_step  = !a_conv || cu_ph;
    wire                    nx_take = nx_v && (!cu_v || cu_end);
    assign cu_end   = a_go && a_step && cu_n == '0;
    assign rd_get   = rd_v && (!nx_v || nx_take);
    assign rb_re    = a_go;
    assign rb_raddr = {cu_tag, a_step ? cu_w : {3'd0, scale_word(cu.conv, a_no)}};
    assign a_op     = cu.rmw ? OP_RMW : cu.rkind == 2'd3 ? OP_HRD : !a_conv ? OP_WORD : cu_ph ? OP_CODE : OP_SCALE;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {nx_v, cu_v} <= 2'b00;
        else begin
            if (!nx_v || nx_take) nx_v <= rd_v;
            if (!cu_v || cu_end)  cu_v <= nx_v;
        end
    always_ff @(posedge clk) begin
        if (rd_get) begin
            nx     <= slot[rd_tag];
            nx_tag <= rd_tag;
        end
        if (nx_take) begin
            cu     <= nx;
            cu_tag <= nx_tag;
            cu_w   <= nx.word;
            cu_n   <= nx.more;
            cu_a   <= nx.place;
            cu_ph  <= 1'b0;
            cu_1   <= 1'b1;
        end else if (a_go) begin
            cu_ph  <= !a_step;
            if (a_step) begin
                cu_1 <= 1'b0;
                cu_w <= cu_w + 1'b1;
                cu_n <= cu_n - 1'b1;
                cu_a <= step(cu.rkind, cu_a, a_conv);
            end
        end
    end

    // b: the RAM shows the word. c: word and, for codes, their scales in registers. Then the register at the network.
    logic                   b_far, c_far;
    logic [1:0]             b_rk, c_rk;
    logic [16:0]            b_ym, c_ym, b_a, c_a;
    logic [9:0]             b_xm, c_xm;
    logic                   b_two, c_two;       // conv 2
    logic [3:0]             b_no;
    logic [1:0]             c_k;                // half of a code word, quarter of a read answer
    logic [MD-1:0]          c_d;
    wire                    c_free = !c_v || c_done;
    wire                    c_load = b_v && b_op != OP_SCALE && c_free;
    wire                    d_free = !mi_valid || mi_ready;
    wire                    c_mem  = c_v && (c_op == OP_WORD || c_op == OP_CODE);
    wire                    hr_go, rm_done;     // a quarter goes into the second plane; the old quarters are in the collector
    assign b_go   = b_v && (b_op == OP_SCALE || c_free);
    assign c_done = c_op == OP_WORD ? d_free : c_op == OP_CODE ? d_free && c_k[0] : c_op == OP_HRD ? hr_go && c_k == 2'd3 : rm_done;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {b_v, c_v, c_k, mi_valid} <= '0;
        else begin
            b_v <= a_go || (b_v && !b_go);
            c_v <= c_load || (c_v && !c_done);
            if (c_free)                                     c_k <= '0;
            else if (hr_go || (c_op == OP_CODE && d_free))  c_k <= c_k + 1'b1;
            if (d_free) mi_valid <= c_mem;
        end
    always_ff @(posedge clk) begin
        if (a_go) begin
            {b_op, b_1, b_far, b_rk, b_ym, b_xm, b_a} <= {a_op, cu_1, cu.rfar, cu.rkind, cu.ym, cu.xm, cu_a};
            {b_two, b_no} <= {cu.conv[1], a_no};
        end
        if (c_load) begin
            {c_op, c_1, c_far, c_rk, c_ym, c_xm, c_a} <= {b_op, b_1, b_far, b_rk, b_ym, b_xm, b_a};
            c_two <= b_two;
            c_d   <= rb_rdata;
        end
    end
    wire  [MD-1:0]          c_out;
    if (MD == 2048) begin : g_conv
        logic [255:0]   b_s, c_s;               // the 32 (conv 2: 16) scales of a code word
        wire  [2:0]     b_at = b_two ? b_no[3:1] : b_no[2:0];
        wire  [255:0]   b_t  = rb_rdata[256*b_at +: 256];
        wire  [2047:0]  num;
        always_ff @(posedge clk) begin
            if (b_v && b_op == OP_SCALE) b_s <= b_two && b_no[0] ? {128'd0, b_t[255:128]} : b_t;
            if (c_load) c_s <= b_s;
        end
        mem_conv u_conv (.two(c_two), .s(c_two ? {64'd0, c_s[64*c_k[0] +: 64]} : c_s[128*c_k[0] +: 128]), .c(c_d[1024*c_k[0] +: 1024]), .d(num));
        assign c_out = c_op == OP_CODE ? num : c_d;
    end else begin : g_plain
        assign c_out = c_d;
    end
    wire  [16:0]            c_a2 = c_k[0] ? step(c_rk, c_a, 1'b0) : c_a;
    // the place in the header of an answer: first word of its field, and the port that it comes from (soc.md, 5.5)
    always_ff @(posedge clk) if (d_free && c_mem)
        mi_d <= {c_1 && !c_k[0], y, x, c_rk == 2'd2 ? 4'(KIND_VEC) : {2'd0, c_rk}, 8'd0, c_a2, 1'b0, c_far, c_ym, c_xm, c_out};

    // ------------------------------------------------------------ writes come in: whole words
    localparam int BW = A_W + CW_LG + 4 + 4 + 5 + 1 + 2;                                // 48
    wire  [HDR_MEM-1:0]     mo_h  = mo_d[MW-1 -: HDR_MEM];
    wire                    mo_w  = mo_h[HDR_KIND_LSB +: HDR_KIND_W] == 4'(KIND_HWR) && mo_h[HDR_PLACE_LSB+WP_LG +: HDR_PLACE_W-WP_LG] == '0;
    logic [(1<<WP_LG)-1:0]  wp_busy;
    assign wp_we      = mo_valid && mo_w;
    assign wp_waddr   = mo_h[HDR_PLACE_LSB +: WP_LG];
    assign wp_wdata   = mo_d[MD-1:0];
    assign err_new[0] = mo_valid && !mo_w;
    assign err_new[2] = wp_we && wp_busy[wp_waddr];
    wire                    w_v, w_get;
    wire  [A_W-1:0]         w_a = wq_rdata[A_W-1:0];
    assign wq_we      = wp_we && !wp_busy[wp_waddr];
    assign wq_wdata   = {wp_waddr, mo_h[HDR_ADDR_LSB +: A_W]};
    mem_fifo_ptr #(.LG(WP_LG)) u_wq (.clk, .rst_n, .put(wq_we), .waddr(wq_waddr), .full(), .re(wq_re), .raddr(wq_raddr), .valid(w_v), .get(w_get));

    // quarters
    wire  [1:0]             q_q   = s1_ex[X_HWQ_QUARTER_LSB +: X_HWQ_QUARTER_W];
    wire  [2:0]             q_c   = s1_ex[X_HWQ_COLL_LSB +: X_HWQ_COLL_W];
    wire  [3:0]             q_n   = s1_ex[X_HWQ_CPLACE_LSB +: X_HWQ_CPLACE_W];
    wire                    q_one = s1_ex[X_HWQ_SINGLE_LSB];
    wire  [CW_LG-1:0]       q_i   = coll_word(q_c, q_n);
    logic [3:0]             part [1 << CW_LG];                                          // quarters that are there
    logic [(1<<CW_LG)-1:0]  cw_busy;                                                    // complete, no ACK yet
    wire                    q_ok  = s1_hwq && coll_ok(q_c, q_n) && !cw_busy[q_i] && !part[q_i][q_q];
    wire                    q_end = q_ok && (q_one || (part[q_i] | 4'd1 << q_q) == 4'hF);
    assign err_new[3] = s1_hwq && !q_ok;
    wire  [1:0]             cq_v, cq_get;
    wire                    m_get, cm_get;
    wire                    cm_v  = cq_v[0], m_v = cq_v[1];
    assign cq_get     = {m_get, cm_get};
    assign cq_we      = {q_end && q_one, q_end && !q_one};
    assign cq_wdata   = {q_q, s1_ex[X_HWQ_FAR_LSB], s1_ex[X_HWQ_Y_LSB +: X_HWQ_Y_W], s1_ex[X_HWQ_X_LSB +: X_HWQ_X_W], q_n, q_i, s1_a};
    for (genvar i = 0; i < 2; i++) begin : g_cq
        mem_fifo_ptr #(.LG(CW_LG)) u_p (.clk, .rst_n, .put(cq_we[i]), .waddr(cq_waddr[i]), .full(), .re(cq_re[i]), .raddr(cq_raddr[i]),
            .valid(cq_v[i]), .get(cq_get[i]));
    end

    // ------------------------------------------------------------ a single quarter: lock, wait, read, put together, send
    typedef enum logic [2:0] {M_IDLE, M_LOCK, M_WAIT, M_ASK, M_READ, M_SEND} rmw_e;
    rmw_e                   ms;
    logic [WO_LG:0]         wo_n, rest;         // words on their way that are not stored yet; those that were sent before the lock
    logic [BW-1:0]          lk;                 // the entry of the queue: {quarter, far, y, x, word of the collector, index, addr}
    logic [3:0]             old;                // quarters of the old word that still have to go into the collector
    wire                    m_picked;
    wire                    lk_v = ms != M_IDLE;
    wire  [CW_LG-1:0]       lk_i = lk[A_W +: CW_LG];
    assign lk_a    = lk[A_W-1:0];
    assign mr_v    = ms == M_ASK;
    assign m_get   = m_v && ms == M_IDLE && !hold[1];
    wire  [3:0]             put_q = {4{q_ok}} & (4'd1 << q_q);                          // a quarter that arrives goes first, on its own bank only
    wire  [3:0]             put_o = {4{c_v && c_op == OP_RMW}} & old & ~put_q;
    assign rm_done = c_v && c_op == OP_RMW && (old & ~put_o) == '0;
    always_comb for (int b = 0; b < 4; b++) begin
        cw_we[b]    = put_q[b] || put_o[b];
        cw_waddr[b] = put_q[b] ? q_i : lk_i;
        cw_wdata[b] = put_q[b] ? s1_d[QW-1:0] : c_d[b*QW +: QW];
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ms   <= M_IDLE;
            rest <= '0;
        end else case (ms)
            M_IDLE:  if (m_get) ms <= M_LOCK;
            M_LOCK:  begin                      // from here on no other word goes to this address; what was picked before is counted
                         rest <= wo_n - (WO_LG+1)'(up_ok);
                         ms   <= M_WAIT;
                     end
            M_WAIT:  if (rest == '0) ms <= M_ASK;
                     else rest <= rest - (WO_LG+1)'(up_ok);
            M_ASK:   if (mr_go) ms <= M_READ;
            M_READ:  if (rm_done) ms <= M_SEND;
            default: if (m_picked) ms <= M_IDLE;
        endcase
    always_ff @(posedge clk) begin
        if (m_get) lk <= cq_rdata[1];
        if (c_load) old <= ~(4'd1 << lk[BW-1 -: 2]);
        else        old <= old & ~put_o;
    end

    // ------------------------------------------------------------ the next word for the end
    localparam int AQ_LG = WO_LG + 1;
    localparam int AQ_W  = 2 + CW_LG + 4 + 4 + 5 + 1;
    typedef enum logic [1:0] {W_WHOLE, W_COLL, W_CFG} src_e;
    logic                   n_v, turn, cf_v;    // turn: a collected word goes first the next time; cf_v: the settings wait
    src_e                   n_src, u_src, t_src, pick;
    logic [CW_LG-1:0]       n_i, u_i;
    logic [UP_AW-1:0]       n_a, u_a;
    wire                    aq_full, aq_v, aq_get;
    wire  [AQ_W-1:0]        aq;
    wire  [A_W-1:0]         cm_a   = cq_rdata[0][A_W-1:0];
    wire                    w_can  = w_v && !hold[1] && !(lk_v && w_a == lk_a);
    wire                    cm_can = cm_v && !hold[1] && !(lk_v && cm_a == lk_a);
    wire                    m_can  = ms == M_SEND;
    wire                    p_go   = !n_v && !wo_n[WO_LG] && !aq_full && (m_can || cf_v || w_can || cm_can);
    wire                    p_cfg  = !m_can && cf_v;
    wire                    p_coll = !m_can && !cf_v && cm_can && (turn || !w_can);
    wire                    p_all  = !m_can && !cf_v && !p_coll;
    assign pick     = p_cfg ? W_CFG : p_all ? W_WHOLE : W_COLL;
    assign m_picked = p_go && m_can;
    assign cm_get   = p_go && p_coll;
    assign w_get    = p_go && p_all;
    wire  [BW-3:0]          p_info = m_can ? lk[BW-3:0] : cq_rdata[0][BW-3:0];          // without the quarter
    mem_fifo #(.W(AQ_W), .LG(AQ_LG)) u_aq (.clk, .rst_n, .put(p_go), .full(aq_full), .valid(aq_v), .get(aq_get), .q(aq),
        .d({pick, p_all ? wq_rdata[A_W +: WP_LG] : p_info[A_W +: CW_LG], p_info[A_W+CW_LG +: 14]}));

    // four beats: u reads a quarter, t has it at the output of the RAM, then the register at the link
    logic                   u_v, t_v;
    logic [1:0]             u_b, t_b;
    logic [6:0]             t_a;
    wire                    t_go   = t_v && (!up_valid || up_ready);
    wire                    u_go   = u_v && (!t_v || t_go);
    wire                    u_end  = u_go && u_b == 2'd3;
    wire                    n_go   = n_v && (!u_v || u_end);
    wire  [255:0]           cfg_w;                                                      // settings, 64 bits per beat
    logic [511:0]           t_d;
    assign wp_re    = {4{u_go && u_src == W_WHOLE}} & (4'd1 << u_b);
    assign cw_re    = {4{u_go && u_src == W_COLL}} & (4'd1 << u_b);
    assign wp_raddr = u_i;
    assign cw_raddr = u_i;
    always_comb case (t_src)
        W_WHOLE: t_d = 512'(wp_rdata[t_b]);
        W_COLL:  t_d = 512'(cw_rdata[t_b]);
        default: t_d = 512'(cfg_w[64*t_b +: 64]);
    endcase
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {n_v, u_v, t_v, up_valid, turn} <= '0;
            u_b  <= '0;
            wo_n <= '0;
        end else begin
            n_v  <= p_go || (n_v && !n_go);
            u_v  <= n_go || (u_v && !u_end);
            t_v  <= u_go || (t_v && !t_go);
            u_b  <= u_b + 2'(u_go);
            wo_n <= wo_n + (WO_LG+1)'(p_go) - (WO_LG+1)'(up_ok);
            if (!up_valid || up_ready) up_valid <= t_v;
            if (p_go && (p_coll || p_all)) turn <= p_all;
        end
    always_ff @(posedge clk) begin
        if (p_go) {n_src, n_i, n_a} <= {pick, p_all ? wq_rdata[A_W +: WP_LG] : p_info[A_W +: CW_LG], p_cfg ? UP_CFG : UP_WRITE, p_all ? w_a : p_info[A_W-1:0]};
        if (n_go) {u_src, u_i, u_a} <= {n_src, n_i, n_a};
        if (u_go) {t_src, t_b, t_a} <= {u_src, u_b, u_a[7*u_b +: 7]};
        if (t_go) up_d <= {t_a, t_d};
    end

    // ------------------------------------------------------------ second plane goes out: register answers, ACKs, an ADD on an error, read answers
    logic [AQ_LG:0]         ok_n;               // words that are stored and have no ACK yet
    logic                   ra_v, ea_v;
    logic [31:0]            ra_d;
    logic [24:0]            ra_a;
    logic                   ra_far;
    logic [4:0]             ra_y, ea_y;
    logic [3:0]             ra_x, ea_x;
    logic [5:0]             ea_c;
    wire  [1:0]             aq_src;
    wire  [CW_LG-1:0]       aq_i;
    wire                    aq_far;
    wire  [4:0]             aq_y;
    wire  [3:0]             aq_x, aq_n;
    assign {aq_src, aq_i, aq_far, aq_y, aq_x, aq_n} = aq;
    wire  [8:0]             own    = owner(aq_i, 5'(Y_MID), 4'(X_BR));
    wire                    si_free = !si_valid || si_ready;
    wire                    ak_ok  = aq_v && ok_n != '0;
    wire                    ak_v   = ak_ok && aq_src != W_CFG;
    wire                    ra_go  = si_free && ra_v;
    wire                    ak_go  = si_free && !ra_v && ak_v;
    wire                    ea_go  = si_free && !ra_v && !ak_v && ea_v;
    assign hr_go  = si_free && !ra_v && !ak_v && !ea_v && c_v && c_op == OP_HRD;
    assign aq_get = ak_go || (ak_ok && aq_src == W_CFG);
    logic [57:0]            si_h;
    wire                    aq_host = aq_i[CW_LG-1] && aq_i[2];                         // collector 6: host and controller share one node
    wire  [24:0]            ak_a = aq_src == W_WHOLE ? {3'd0, 3'd0, x, y, 2'd0, 1'b0, aq_i} : {3'd0, 1'b0, aq_host, aq_far, x, y, 2'd0, 4'd0, aq_n};
    always_comb
        if (ra_v)      si_h = hdr_sec(4'(KIND_REG), ra_a, ra_far, 17'd1 << ra_y, 10'd1 << ra_x);
        else if (ak_v) si_h = aq_src == W_WHOLE ? hdr_sec(4'(KIND_ACK), ak_a, 1'b0, 17'd1 << own[8:4], 10'd1 << own[3:0])
                                                : hdr_sec(4'(KIND_ACK), ak_a, aq_far, 17'd1 << aq_y, 10'd1 << aq_x);
        else if (ea_v) si_h = hdr_sec(4'(KIND_ADD), {11'd0, ea_c, 8'd1}, 1'b0, 17'd1 << ea_y, 10'd1 << ea_x);
        else           si_h = hdr_sec(4'(KIND_HRD), {8'd0, c_a[16:6], c_a[5:0] + {4'd0, c_k}}, c_far, c_ym, c_xm);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            si_valid <= 1'b0;
            ok_n     <= '0;
            wp_busy  <= '0;
            cw_busy  <= '0;
        end else begin
            if (si_free) si_valid <= ra_v || ak_v || ea_v || hr_go;
            ok_n <= ok_n + (AQ_LG+1)'(up_ok) - (AQ_LG+1)'(aq_get);
            if (ak_go && aq_src == W_WHOLE) wp_busy[aq_i]     <= 1'b0;
            if (ak_go && aq_src == W_COLL)  cw_busy[aq_i]     <= 1'b0;
            if (wp_we)                      wp_busy[wp_waddr] <= 1'b1;
            if (q_end)                      cw_busy[q_i]      <= 1'b1;
        end
    always_ff @(posedge clk) begin
        if (si_free) si_d[SW-1:512] <= {si_h, 55'd0, y, x};
        if (si_free && (ra_v || hr_go)) si_d[511:0] <= ra_v ? 512'(ra_d) : 512'(c_d[QW*c_k +: QW]);
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)    for (int i = 0; i < 1 << CW_LG; i++) part[i] <= '0;
        else if (q_ok) part[q_i] <= q_end ? '0 : part[q_i] | 4'd1 << q_q;

    // ------------------------------------------------------------ registers
    // +0x100 kind and version, +0x104 errors (a 1 written clears the bit), +0x108 hold, +0x10C ADD on an error, +0x110 counters, +0x180 those of the
    // routers (10 words sent, 10 blocked from +0x1C0 on), +0x200 six words of settings: hbm_cfg_t, lowest bit first, and in the highest six bits the
    // cycles that a word waits beside a busy ring (0: AGE). The write of +0x200 itself hands all of them to the end. +0x218 (k_share 0+8) and +0x21C (the
    // waiting time 0+6) change one field of the six words and hand them over, too
    localparam int NP = 12;
    localparam logic [31:0] ID = 32'h4D45_4D01;                                         // "MEM", version 1
    logic [6:0]             bad;
    logic [NP-1:0][31:0]    perf;
    logic [5:0][31:0]       set;
    logic                   boot, r1_v, r1_we;
    logic [17:0]            r1_o;
    logic [31:0]            r1_d, r1_m;
    assign err   = bad != '0;
    assign cfg_w = {64'd0, set};
    wire                    r1_low = r1_o[17:8] == '0;                                  // below +0x400
    wire                    w_set  = r1_v && r1_we && r1_low && r1_o[7:3] == 5'(REG_NODE >> 5);
    wire  [31:0]            r1_new = r1_d & r1_m;
    wire                    r1_pl  = r1_o[3:0] >= 4'd5;                                 // counters of a router: plane and port
    wire  [2:0]             r1_pt  = 3'(r1_pl ? r1_o[3:0] - 4'd5 : r1_o[3:0]);
    logic [31:0]            r1_q;
    always_comb begin
        r1_q = '0;
        if (r1_low) case (r1_o[7:0]) inside
            8'(REG_ID >> 2):      r1_q = ID;
            8'(REG_ERRORS >> 2):  r1_q = 32'(bad);
            8'(REG_HOLD >> 2):    r1_q = 32'(hold);
            8'(REG_ERR_ADD >> 2): r1_q = {15'd0, ea_y, ea_x, 2'd0, ea_c};
            [8'(REG_PERF >> 2) : 8'((REG_PERF >> 2) + NP - 1)]:       r1_q = perf[4'(r1_o[7:0] - 8'(REG_PERF >> 2))];
            [8'(REG_ROUTER >> 2) : 8'((REG_ROUTER >> 2) + 9)]:        r1_q = cnt_sent[r1_pl][r1_pt];
            [8'((REG_ROUTER >> 2) + 16) : 8'((REG_ROUTER >> 2) + 25)]: r1_q = cnt_blocked[r1_pl][r1_pt];
            [8'(REG_NODE >> 2) : 8'((REG_NODE >> 2) + 5)]:            r1_q = set[r1_o[2:0]];
            8'((REG_NODE >> 2) + 6): r1_q = 32'(set[0][8:1]);
            8'((REG_NODE >> 2) + 7): r1_q = 32'(set[5][31:26]);
            default: ;
        endcase
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {r1_v, r1_we, ra_v, ea_v, cf_v} <= '0;
            boot <= 1'b1;
            hold <= '0;
            bad  <= '0;
            {ea_y, ea_x, ea_c} <= '0;
        end else begin
            boot  <= 1'b0;
            r1_v  <= s1_reg;
            r1_we <= s1_op[0];
            if (r1_v && !r1_we) ra_v <= 1'b1;   // one read is open at a time (soc.md, 5.5)
            else if (ra_go)     ra_v <= 1'b0;
            bad <= (bad & ~(r1_v && r1_we && r1_o == 18'(REG_ERRORS >> 2) ? r1_new[6:0] : '0)) | err_new;
            if ((err_new & ~bad) != '0 && {ea_y, ea_x, ea_c} != '0) ea_v <= 1'b1;
            else if (ea_go)                                         ea_v <= 1'b0;
            if (r1_v && r1_we && r1_o == 18'(REG_HOLD >> 2))    hold <= r1_new[1:0];
            if (r1_v && r1_we && r1_o == 18'(REG_ERR_ADD >> 2)) {ea_y, ea_x, ea_c} <= {r1_new[16:8], r1_new[5:0]};
            if (w_set && (r1_o[2:0] == 3'd0 || r1_o[2:1] == 2'd3)) cf_v <= 1'b1;
            else if (p_go && p_cfg)       cf_v <= 1'b0;
        end
    always_ff @(posedge clk) begin
        r1_o <= s1_a[A_REG_OFFSET_LSB +: A_REG_OFFSET_W];
        r1_d <= s1_d[31:0];
        for (int i = 0; i < 4; i++) r1_m[8*i +: 8] <= {8{s1_ex[X_REG_STROBE_LSB + i]}};
        if (s1_reg && !s1_op[0]) begin
            ra_a <= {s1_a[A_REG_TAG_LSB +: A_REG_TAG_W], 2'd2, s1_a[A_REG_OFFSET_LSB +: A_REG_OFFSET_W]};
            {ra_far, ra_y, ra_x} <= {s1_ex[X_REG_FAR_LSB], s1_ex[X_REG_Y_LSB +: X_REG_Y_W], s1_ex[X_REG_X_LSB +: X_REG_X_W]};
        end
        if (r1_v && !r1_we) ra_d <= r1_q;
        if (boot) set <= 192'(cfg_def);
        else if (w_set) case (r1_o[2:0])
            3'd6:    set[0][8:1]   <= r1_new[7:0];                                      // k_share
            3'd7:    set[5][31:26] <= r1_new[5:0];
            default: set[r1_o[2:0]] <= (set[r1_o[2:0]] & ~r1_m) | r1_new;
        endcase
    end

    // speed counters, 32 bits, free running
    logic [NP-1:0][4:0]     more;
    logic [4:0]             k_words;            // words of HBM that the request in kq reads
    always_comb begin
        k_words = '0;
        for (int i = 0; i < 16; i++) k_words += 5'(kq_mask[i]);
        more     = '0;
        more[0]  = 5'd1;                                                                // cycles
        more[1]  = 5'(rq_we);                                                           // fields taken
        more[2]  = 5'(kq_valid && kq_ready);                                            // blocks asked for
        more[3]  = is_go ? mr_v ? 5'd1 : 5'(g1.more) + 5'd1 : 5'd0;                     // words that the fields name
        more[4]  = kq_valid && kq_ready ? (WHOLE ? 5'd16 : k_words) : 5'd0;             // words read from HBM
        more[5]  = 5'(mi_valid && mi_ready);                                            // words sent
        more[6]  = 5'(hr_go);                                                           // quarters sent
        more[7]  = 5'(ak_go);                                                           // words written
        more[8]  = 5'(m_picked);                                                        // of these: single quarters
        more[9]  = 5'(g1_v && g1_all && !is_ready);                                     // cycles: a request waits for a read place or for the way to the end
        more[10] = 5'(mi_valid && !mi_ready);                                           // cycles: a word waits for the network
        more[11] = 5'((w_v || cm_v) && wo_n[WO_LG]);                                    // cycles: a write waits for a place at the end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) perf <= '0;
        else for (int i = 0; i < NP; i++) perf[i] <= perf[i] + 32'(more[i]);
endmodule
`default_nettype wire
