// tile_ctl: control of an attention tile. Records come in over the second plane; out of them it makes the jobs, the loads and the memory requests of attn_tile.
//
//   so --> counters, request table, 4 records --> share of this tile (section 7 of docs/design/soc.md, step by step with one multiplier) --+--> operand rows, list --> requests --+--> si
//   attn_tile --> kr (blocks wanted) -------------------------------------------------------------------------------------> requests ------+                                       |
//                                                                                              ADD, ACK of a record, answers of registers ------------------------------------+
//   mo --> words of blocks --> kd of attn_tile (blocks of a group: place in the buffer from the block map)
//      --> operands --> FIFO of 128 words outside --> x of attn_tile          --> chosen units --> list buffer outside --> blk of attn_tile
//
// Order. Records start in order, each when its counter has come up. Loading of a record begins as soon as its bank is free, while the job on the other bank runs. All tiles ask for the parts
// of a group in the same order; together with one place of the six at every port that only the oldest record may use this keeps groups from waiting for each other in a circle.
// Nothing is asked for before its place is certain: operand words have a place in the FIFO, blocks one in the buffer of attn_tile, lists a buffer of their own.
// A record gives its place in the queue back when it and all records before it have ended: the group numbers carry only two bits of its tag.
`default_nettype none
`define TM(f) r[R_TILE_MAT_``f``_LSB +: R_TILE_MAT_``f``_W]
`define TA(f) r[R_TILE_ATT_``f``_LSB +: R_TILE_ATT_``f``_W]
module tile_ctl import soc_rec_pkg::*, tile_pkg::*; #(
    parameter int DIE_LG  = 1,                  // bits of a token number below its set: {die, vector tile, half, low 2}
    parameter int VT_LG   = 3,
    parameter int HALF_LG = 1,
    parameter int COL_LG  = 3,                  // tiles in a row of tiles, log2
    parameter int ROW_LG  = 2,                  // rows of tiles in a half, log2
    parameter int TILE_Y0 = 1,                  // first of them in half 0 and 1
    parameter int TILE_Y1 = 8,
    parameter int PORT_LG = 4,                  // ports of a half, log2
    parameter int NEAR0   = 5,                  // rows of the ports: near and far row of half 0, of half 1
    parameter int FAR0    = 0,
    parameter int NEAR1   = 7,
    parameter int FAR1    = 12,
    parameter int CTL_Y   = 6,                  // the controller stands at (0, CTL_Y)
    parameter int REQ_LG  = 6,                  // requests of a half, log2
    parameter int SLOT_LG = 5,                  // blocks in the buffer of attn_tile, log2
    parameter int FIFO_LG = 7,                  // operand words that may be on their way, log2
    parameter int WAIT_X  = 16,                 // cycles that a field waits for others to the same row of ports: operands and weights
    parameter int WAIT_E  = 512,                // .. entries of a list
    localparam int HA_W   = B_W + 2,            // block address at attn_tile: {last of its job, no block at all, block}
    localparam int R_W    = DIE_LG + VT_LG + HALF_LG + 2,
    localparam int LI_W   = 32 * F_LIST_ITEM_UNIT_W
) (
    input  wire                             clk,
    input  wire                             rst_n,
    input  wire  [3:0]                      x,          // this node, static
    input  wire  [4:0]                      y,
    input  wire                             die,
    output logic                            half,       // the same for tile_out
    output logic [5:0]                      tile,       // 32 half + 8 (row in the half) + x - 1
    // socket: mo memory plane {header 68, data 2,048}, si and so second plane {header 58, extra 64, data 512}
    input  wire                             mo_valid,
    input  wire  [2115:0]                   mo_d,
    output logic                            si_valid,
    input  wire                             si_ready,
    output logic [633:0]                    si_d,
    input  wire                             so_valid,
    input  wire  [633:0]                    so_d,
    // attn_tile
    output logic [15:0]                     cfg_c,
    output logic [5:0]                      cfg_k,
    output logic                            x_valid,
    input  wire                             x_ready,
    output logic                            x_bank,
    output logic [R_W-1:0]                  x_row,
    output logic [6:0]                      x_addr,
    output logic [511:0]                    x_data,
    input  wire  [1:0]                      x_busy,
    output logic                            job_valid,
    input  wire                             job_ready,
    output logic                            job_att,
    output logic                            job_bank,
    output logic [7:0]                      job_tok,
    output logic [7:0]                      job_tag,    // number of the record in the queue
    output logic [HA_W-1:0]                 job_addr,
    output logic [7:0]                      job_beats,
    output logic [15:0]                     job_outs,
    output logic                            blk_valid,
    input  wire                             blk_ready,
    output logic [HA_W-1:0]                 blk_addr,
    output logic [4:0]                      blk_len,
    output logic                            blk_last,
    input  wire                             kr_valid,
    output logic                            kr_ready,
    input  wire  [HA_W-1:0]                 kr_addr,
    input  wire  [SLOT_LG-1:0]              kr_tag,
    output logic                            kd_valid,
    output logic [SLOT_LG-1:0]              kd_tag,
    output logic [2047:0]                   kd_data,
    input  wire                             att_done,   // the last result of an attention has left attn_tile
    input  wire                             beat,
    // tile_out
    output logic                            ctx_valid,
    output logic [QN_LG-1:0]                ctx_slot,
    output ctx_t                            ctx,
    output logic                            go_valid,
    output logic [QN_LG-1:0]                go_slot,
    output logic                            ack_own,
    output logic [4:0]                      ack_port,
    output logic                            ack_far,
    output logic [1:0]                      ack_i,
    input  wire                             end_valid,
    input  wire  [QN_LG-1:0]                end_slot,
    input  wire                             bad_ack,
    input  wire                             out_word,   // a word of results has left; one finds no place: for counters
    input  wire                             out_wait,
    // RAMs, one cycle: operand FIFO, request table (four words per request), lists (two of eight words)
    output logic                            f_we,
    output logic [FIFO_LG-1:0]              f_wa,
    output logic [F_W-1:0]                  f_wd,       // {last beat of the word, its address, data}
    output logic                            f_re,
    output logic [FIFO_LG-1:0]              f_ra,
    input  wire  [F_W-1:0]                  f_rd,
    output logic [3:0]                      t_we,
    output logic [REQ_LG-1:0]               t_wa,
    output logic [31:0]                     t_wd,
    output logic                            t_re,
    output logic [REQ_LG-1:0]               t_ra,
    input  wire  [3:0][31:0]                t_rd,
    output logic                            l_we,
    output logic [3:0]                      l_wa,
    output logic [LI_W-1:0]                 l_wd,
    output logic                            l_re,
    output logic [3:0]                      l_ra,
    input  wire  [31:0][F_LIST_ITEM_UNIT_W-1:0] l_rd,
    output logic                            err         // an error bit is set
);
    localparam int NQ     = 1 << QN_LG;
    localparam int ROWS   = 1 << R_W;
    localparam int LN_LG  = R_W - HALF_LG;              // lines of a set in a half, log2
    localparam int NC     = 1 << COL_LG;                // ports side by side = fields of a request packet
    localparam int FAR_LG = PORT_LG > COL_LG ? 1 : 0;   // is there a second row of ports?
    localparam int NX     = 1 << (HALF_LG + FAR_LG);    // rows of ports of this die
    localparam int NK     = 1 << FAR_LG;                // .. of this half
    localparam int NB     = NX + NK;                    // request packets under construction: operands, then blocks and lists
    localparam int BI_W   = $clog2(NB);
    localparam logic [31:0] ID = 32'h5449_0001;         // "TI", version

    if (COL_LG > 3 || ROW_LG > 2 || R_W > 7 || LN_LG > 6 || HALF_LG > 1 || DIE_LG > 1 || PORT_LG > COL_LG + 1 || SLOT_LG > 5 || REQ_LG > 6) begin : g_size
        $error("size not supported");
    end

    // where this tile stands
    logic [2:0] c;
    logic [1:0] pr;
    logic       h, up, dq;                              // half, die
    assign up   = HALF_LG != 0 && int'(y) >= TILE_Y1;
    always_ff @(posedge clk) begin                      // static, but far away
        h  <= up;
        dq <= DIE_LG != 0 && die;
        c  <= 3'(x - 4'd1) & 3'(NC - 1);
        pr <= 2'(y - (up ? 5'(TILE_Y1) : 5'(TILE_Y0)));
    end
    assign half = h;
    assign tile = {h, pr, c};
    function automatic logic [4:0] port_row(input logic hf, input logic fr);
        return hf ? (fr ? 5'(FAR1) : 5'(NEAR1)) : (fr ? 5'(FAR0) : 5'(NEAR0));
    endfunction

    typedef struct packed {                             // who gets an answer
        logic [6:0]  members;                           // 0: a request of its own
        logic [16:0] ym;
        logic [9:0]  xm;
    } to_t;
    to_t to_me;
    assign to_me = '{members: '0, ym: 17'd1 << y, xm: 10'd1 << x};

    // ------------------------------------------------------------ packets of the second plane
    logic          i_v;
    logic [57:0]   i_h;
    logic [63:0]   i_e;
    logic [511:0]  i_w;
    logic [3:0]    i_k;
    logic [24:0]   i_a;
    logic          is_add, is_ack, is_rec, is_reg, reg_w, reg_r, reg_t;
    logic [17:0]   off;                                 // of a register, in words of 32 bits
    logic [1:0]    op;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) i_v <= 1'b0;
        else        i_v <= so_valid;
    always_ff @(posedge clk) {i_h, i_e, i_w} <= so_d;
    assign i_k    = i_h[HDR_KIND_LSB +: HDR_KIND_W];
    assign i_a    = i_h[HDR_ADDR_LSB +: HDR_ADDR_W];
    assign is_add = i_v && i_k == 4'(KIND_ADD);
    assign is_ack = i_v && i_k == 4'(KIND_ACK);
    assign is_rec = i_v && i_k == 4'(KIND_REC);
    assign is_reg = i_v && i_k == 4'(KIND_REG);
    assign off    = i_a[A_REG_OFFSET_LSB +: A_REG_OFFSET_W];
    assign op     = i_a[A_REG_OP_LSB +: A_REG_OP_W];
    assign reg_w  = is_reg && op == 2'd1 && i_e[X_REG_STROBE_LSB +: X_REG_STROBE_W] == '1;
    assign reg_r  = is_reg && op == 2'd0;
    assign reg_t  = reg_w && off[17:8] == (h ? 10'd2 : 10'd1);              // request table of this half

    // counters: number 0 is always 0
    logic [63:0][15:0] cnt;
    logic [63:1]       ca_v, cw_v;                      // add to it, write it
    logic [15:0]       ca_d, cw_d, ca_s;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ca_v <= '0;
            cw_v <= '0;
        end else
            for (int i = 1; i < 64; i++) begin
                ca_v[i] <= is_add && i_a[A_ADD_COUNTER_LSB +: A_ADD_COUNTER_W] == 6'(i);
                cw_v[i] <= reg_w && off == 18'(i);
            end
    always_ff @(posedge clk) begin
        ca_d <= 16'(i_a[A_ADD_VALUE_LSB +: A_ADD_VALUE_W]);
        cw_d <= i_w[15:0];
    end
    always_comb begin
        ca_s = '0;
        for (int i = 1; i < 64; i++) ca_s |= ca_v[i] ? cnt[i] : '0;
        ca_s += ca_d;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) cnt <= '0;
        else
            for (int i = 1; i < 64; i++)
                if (cw_v[i])      cnt[i] <= cw_d;
                else if (ca_v[i]) cnt[i] <= ca_s;

    // request table: which entries live stands here, the rest in a RAM
    logic [(1<<REQ_LG)-1:0] live;
    logic                   t_hit;
    assign t_hit = reg_t && (off[7:2] >> REQ_LG) == '0;
    assign t_wa  = off[2 +: REQ_LG];
    assign t_wd  = i_w[31:0];
    always_comb begin
        t_we = '0;
        t_we[off[1:0]] = t_hit;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                           live <= '0;
        else if (t_hit && off[1:0] == 2'd1)   live[t_wa] <= i_w[31];

    // places that a port gives back
    logic [4:0] ak_y;
    logic [3:0] ak_x;
    logic [1:0] ak_what;
    assign ak_y     = i_a[A_ACK_Y_LSB +: A_ACK_Y_W];
    assign ak_x     = i_a[A_ACK_X_LSB +: A_ACK_X_W];
    assign ak_what  = i_a[A_ACK_WHAT_LSB +: A_ACK_WHAT_W];
    assign ack_own  = is_ack && ak_what == 2'd0;
    assign ack_far  = is_ack && ak_what == 2'd1;
    assign ack_i    = i_a[A_ACK_PLACE_LSB +: 2];
    function automatic logic [4:0] port_no(input logic [3:0] px, input logic [4:0] py);     // node of a port -> {half, port}
        logic hf, fr;
        hf = HALF_LG != 0 && (py == 5'(NEAR1) || (FAR_LG != 0 && py == 5'(FAR1)));
        fr = FAR_LG != 0 && (py == 5'(FAR0) || (HALF_LG != 0 && py == 5'(FAR1)));
        return {hf, 4'(px - 4'd1) & 4'(NC - 1)} | (fr ? 5'(NC) : 5'd0);
    endfunction
    assign ack_port = port_no(ak_x, ak_y);

    // ------------------------------------------------------------ records
    logic [NQ-1:0][511:0]  rec;
    logic [QN_LG:0]        wp, sp, rp;                  // next to be written, to be started, to be given back
    logic [NQ-1:0]         ended;                       // everything is stored, or there was nothing to do
    logic [NQ-1:0]         add_n, add_f;                // its ADD for this die, for the other die is still to be sent
    logic                  hold, full;
    assign full = (wp - rp) == (QN_LG+1)'(NQ);
    always_ff @(posedge clk) if (is_rec && !full) rec[wp[QN_LG-1:0]] <= i_w;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) wp <= '0;
        else        wp <= wp + (QN_LG+1)'(is_rec && !full);

    // what the rest of the tile must know of a record that has started, by its number in the queue
    typedef struct packed {
        logic             att;
        logic             bank;
        logic [7:0]       tok;                          // rows at work
        logic [7:0]       beats;
        logic [15:0]      outs;
        logic [15:0]      c;
        logic [5:0]       k;
        logic [1:0]       tag;
        logic [4:0]       mi;                           // place of the tile in its rectangle
        logic [B_W-1:0]   base;                         // first block: of the weights; of the entries of its request
        logic [17:0]      nblk;                         // blocks of weights
        logic [3:0]       lastw;                        // words of the last one, less 1
        to_t              wto;                          // who gets the weights
        to_t              oto;                          // who gets the operands
        logic [12:0]      top;                          // items of the list
        logic [1:0]       loff;                         // the list begins with this unit of its first word
        logic [21:0]      vis;                          // entries that the token may see
    } desc_t;
    desc_t [NQ-1:0]        de;
    desc_t                 dn;                          // the one under construction
    logic  [NQ-1:0]        asked;                       // all operands (and the list) are asked for
    logic  [NQ-1:0]        none;                        // no job: idle or a form that this tile does not know

    // ------------------------------------------------------------ share of this tile, step by step
    typedef enum logic [3:0] {S_IDLE, S_CNT, S_WAIT, S_FORM, S_DIV, S_MAT, S_ATT, S_BANK, S_ROWS, S_DRAIN, S_PUT, S_SKIP} state_t;
    state_t                st;
    logic [4:0]            sc;                          // step
    logic [511:0]          r;                           // the record at work
    logic [QN_LG-1:0]      s;                           // its number
    logic [15:0]           diff;
    logic                  is_mat, is_att, form_mat, form_att, bank, keep;
    logic [20:0]           ma;                          // the multiplier: factors, then product
    logic [15:0]           mb;
    logic [28:0]           mp_l, mp_h;                  // with the low and the high half of the second factor
    logic [36:0]           mp;
    logic                  m_en;
    assign s      = sp[QN_LG-1:0];
    assign is_mat = `TM(OP) == 2'd0;
    assign is_att = `TM(OP) == 2'd1;
    assign bank   = `TM(BANK);
    assign keep   = `TM(KEEP);

    // rectangles of 2**gx x 2**gy tiles: number of this one, place in it
    logic [1:0]            gx, gy;
    logic [2:0]            nlg;                         // tiles of a rectangle, log2
    logic [4:0]            mi, gn, rc1;                 // rc1: rectangles of a half, less 1
    logic                  big;
    assign gx  = `TM(GX);
    assign gy  = `TM(GY);
    assign nlg = 3'(gx) + 3'(gy);
    assign big = int'(gx) > COL_LG || int'(gy) > ROW_LG;
    assign mi  = 5'(c & 3'((1 << gx) - 1)) | (5'(pr & 2'((1 << gy) - 1)) << gx);
    assign gn  = 5'(c >> gx) | (5'(pr >> gy) << (3'(COL_LG) - 3'(gx)));
    assign rc1 = 5'((1 << (COL_LG + ROW_LG)) - 1) >> nlg;

    // matrix: set of this tile, rectangles at work, share of the outputs, words of a line
    logic signed [9:0]     sfirst, slow, slast, ss, g_lo, g_hi;
    logic                  m_idle, own;
    logic [1:0]            dh;                          // {die, half} as far as the share depends on them
    logic [6:0]            fs;
    logic [9:0]            v0;                          // line of row 0
    logic [10:0]           un;                          // units per row
    logic [1:0]            shr;
    logic [NW_W-1:0]       m_words;
    logic                  outs_ok, x_ok, y_ok;
    logic [7:0]            beats;
    logic [1:0]            lay;
    assign sfirst  = 10'(signed'(`TM(SFIRST)));
    assign slow    = signed'({6'd0, r[R_TILE_MAT_SLOW_LSB +: R_TILE_MAT_SLOW_W]});
    assign slast   = signed'({6'd0, `TM(SLAST)});
    assign ss      = sfirst + signed'({5'd0, gn});
    assign m_idle  = ss < slow || ss > slast;
    assign g_lo    = slow > sfirst ? slow - sfirst : '0;
    assign g_hi    = slast - sfirst < signed'({5'd0, rc1}) ? slast - sfirst : signed'({5'd0, rc1});
    assign own     = `TM(OWN);
    assign dh      = HALF_LG != 0 ? {dq && !own, h} : {1'b0, dq && !own};
    assign fs      = (7'(dh) << nlg) | 7'(mi);
    assign v0      = own && DIE_LG != 0 ? 10'(ss[2:0]) << (LN_LG + 1) : 10'(ss[3:0]) << LN_LG;
    assign un      = `TM(E4) ? 11'(`TM(OUTS) >> 6) : 11'(`TM(OUTS) >> 5);
    assign outs_ok = (`TM(E4) ? r[R_TILE_MAT_OUTS_LSB +: 6] == '0 : r[R_TILE_MAT_OUTS_LSB +: 5] == '0) && (un == 11'd1 || un == 11'd2 || (un[1:0] == '0 && un != '0));
    assign shr     = un == 11'd1 ? 2'd2 : un == 11'd2 ? 2'd1 : 2'd0;
    assign m_words = ((shr != '0 ? NW_W'(1) : NW_W'(un[10:2])) << (3'(R_W) - 3'(shr))) << (`TM(BOTH) && DIE_LG != 0);
    assign beats   = 8'(`TM(BEATS1)) + 1'b1;

    // attention: which token and which list
    logic [4:0]            dk;                          // k div Tg, k mod Tg; N div Tg
    logic [5:0]            rk, rn, dn_s;
    logic [4:0]            tg, q;
    logic signed [17:0]    n;                           // number of the list among all lists of the half
    logic [6:0]            g;
    logic [17:0]           rho;
    logic [10:0]           u;                           // place of the token among those of the half
    logic [9:0]            v;                           // its line
    logic [13:0]           ghg;                         // first head of the list's group
    logic [24:0]           tb_base;
    logic [20:0]           tb_len;
    logic [10:0]           tb_cap;
    logic                  tb_live;
    logic [A_W-1:0]        xc, lc, dc;                  // address of row 0: operands; list; results
    logic [23:0]           nu;                          // units of weights
    assign tg  = 5'(`TA(TG1)) + 1'b1;
    assign q   = 5'(`TA(Q1)) + 1'b1;
    assign g   = 7'(n) & 7'((1 << `TA(GLG)) - 1);
    assign rho = 18'(n) >> `TA(GLG);
    always_comb begin
        v = 10'(u);
        if (DIE_LG != 0) v = (10'(u >> (VT_LG + 2)) << (LN_LG)) | (10'(dq) << (VT_LG + 2)) | (10'(u) & 10'((1 << (VT_LG + 2)) - 1));
    end

    // forms that this tile knows
    assign x_ok     = r[R_TILE_MAT_XBASE_LSB +: 2] == '0 && r[R_TILE_MAT_XSHARE_LSB +: 2] == '0 && (lay != 2'd2 || r[R_TILE_MAT_XSTEP_LSB +: 2] == '0);     // a row begins with a word
    assign y_ok     = r[R_TILE_MAT_DEST_LSB +: 2] == '0 && r[R_TILE_MAT_LSTEP_LSB +: 2] == '0 && (shr != '0 ? `TM(TSTEP) == 16'(un) : r[R_TILE_MAT_TSTEP_LSB +: 2] == '0);
    assign form_mat = is_mat && !big && `TM(WCONV) == '0 && outs_ok && x_ok && y_ok;
    assign form_att = is_att && !big && `TA(CHOSEN) && `TA(SRCA) && !`TA(SRCB) && `TA(CHAINS) == '0 && !`TA(SINK) && !`TA(BIAS) && !`TA(SHARED) && !`TA(CHUNK) && !`TA(POOL) &&
                      `TA(P1) == '0 && `TA(KCONV) == '0 && `TA(KEVERY) == '0 && `TA(KESIZE) == 8'd4 && `TA(BEATS1) == 7'd3 && `TA(VOFF) == 8'd1 && `TA(OUTS) == 11'd192 &&
                      `TA(UNIT) == 3'd4 && `TA(TOP) != '0 && `TA(TOP) <= 13'd128 && int'(`TA(HG1)) < ROWS;

    // ------------------------------------------------------------ operand rows and the list -> runs of words -> fields
    localparam int GO_W = R_W + 1;
    typedef struct packed {
        logic             lst;                          // the list, not a row
        logic [R_W-1:0]   row;
    } gen_t;
    logic                  g0_v, g1_v, g2_v, g3_v, g4_v, adv; // row number; factors; two products; their sum; address
    gen_t                  g0, g1, g2, g3, g4;
    logic [A_W-1:0]        a4;
    logic [GO_W-1:0]       gq, gq_n;                    // rows done, rows to do
    logic                  g_lst;                       // the list comes first
    logic [7:0]            rw;                          // words per run
    logic                  run_v, run_step, run_fin;
    gen_t                  run;
    logic [A_W-3:0]        run_a;                       // word of 256 bytes
    logic [7:0]            run_n, run_c;                // words still to ask for; words in this block
    logic [1:0]            run_k;                       // part of the run
    logic [7:0]            run_w;                       // words asked for
    assign lay  = is_att ? 2'd2 : beats == 8'd1 && `TM(XSTEP) == 16'd1 ? 2'd0 : beats == 8'd2 && `TM(XSTEP) == 16'd2 ? 2'd1 : 2'd2;       // four, two rows in a word, or one
    assign rw   = is_att ? 8'(`TA(HG1)) + 1'b1 : (beats + 8'd3) >> 2;           // attention: one word per row, side by side, so all rows are one run
    // neighbours in time lie far apart in memory: half first, then the highest bits of the row
    function automatic logic [R_W-1:0] mixed(input logic [R_W-1:0] k);
        int j;
        j = 0;
        mixed = '0;
        if (HALF_LG != 0) begin
            mixed[2] = k[0];
            j = 1;
        end
        for (int i = R_W - 1; i >= 0; i--)
            if (HALF_LG == 0 || i != 2) begin
                mixed[i] = k[j];
                j = j + 1;
            end
    endfunction
    function automatic logic [R_W:0] line_of(input logic [R_W-1:0] w);      // place of a row among the lines of its set (own: of two sets)
        logic [R_W:0] l;
        l = (R_W+1)'({w >> (HALF_LG + 2), w[1:0]});
        if (own && DIE_LG != 0) begin
            l = (R_W+1)'({w[R_W-2:0] >> (HALF_LG + 2), w[1:0]});
            l[LN_LG-1] = dq;
            l[LN_LG]   = w[R_W-1];
        end
        return l;
    endfunction
    assign g0_v     = st == S_ROWS && (g_lst || gq != gq_n);
    assign g0       = '{lst: g_lst, row: is_att ? '0 : mixed(gq[R_W-1:0])};
    assign run_c    = run_n < 8'd16 - 8'(run_a[3:0]) ? run_n : 8'd16 - 8'(run_a[3:0]);
    assign run_fin  = run_step && run_c == run_n;
    assign adv      = !run_v || run_fin;
    assign m_en     = st != S_ROWS && st != S_DRAIN || adv;

    // a field: 256-byte words side by side in one block
    typedef struct packed {
        logic [14:0]      gidx;
        logic [16:0]      place;                        // address of the first answer
        logic [3:0]       words;                        // less 1
        logic [24:0]      word;                         // in the port
    } fld_t;
    typedef struct packed {
        logic             opr;                          // operands, else blocks or a list
        logic             hf;                           // half and port
        logic [3:0]       prt;
        logic [QN_LG-1:0] slot;                         // record
        fld_t             f;
    } ask_t;
    logic                  e_v, e_free, e_ins;
    ask_t                  e, e_n;
    logic                  run_hf;
    logic [6:0]            run_code;                    // row code of the answer: {half, line}; attention: the row
    logic [3:0]            run_set;
    logic [B_W-1:0]        run_b;
    assign run_step = run_v && e_free;
    assign run_b    = run_a[A_W-3:4];
    assign run_hf   = HALF_LG != 0 && (is_att ? h : run.row[2]);
    always_comb begin
        run_code = is_att ? run_w[6:0] : 7'(run.row);
        if (!is_att && HALF_LG != 0) run_code = (7'(run.row[2]) << LN_LG) | 7'({run.row >> 3, run.row[1:0]});
        run_set  = own && DIE_LG != 0 ? {ss[2:0], run.row[R_W-1]} : ss[3:0];
        e_n          = '0;
        e_n.opr      = !run.lst;
        e_n.hf       = run_hf;
        e_n.prt      = port_of(run_b, PORT_LG);
        e_n.slot     = s;
        e_n.f.word   = {21'(run_b >> PORT_LG), run_a[3:0]};
        e_n.f.words  = 4'(run_c - 1'b1);
        if (run.lst) begin
            e_n.f.place[A_BLK_WORD_LSB +: A_BLK_WORD_W] = run_w[3:0];
            e_n.f.place[A_BLK_SEQ_LSB +: A_BLK_SEQ_W]   = 7'(bank);
            e_n.f.place[A_BLK_CHM_LSB +: A_BLK_CHM_W]   = 2'd1;
            e_n.f.place[A_BLK_LST_LSB]                  = 1'b1;
        end else begin
            e_n.f.place[A_OPR_WORD_LSB +: A_OPR_WORD_W] = is_att ? '0 : {run_w[4:0], 2'b00};
            e_n.f.place[A_OPR_ROW_LSB +: A_OPR_ROW_W]   = run_code;
            e_n.f.place[A_OPR_BANK_LSB]                 = bank;
            e_n.f.place[A_OPR_LAY_LSB +: A_OPR_LAY_W]   = lay;
            e_n.f.gidx = is_att || `TM(XSHARE) != '0 ? '0 : {1'b1, run_k + 2'd1, r[R_TILE_MAT_TAG_LSB +: 2], run_set, 6'(run_code & 7'((1 << LN_LG) - 1))};       // weights have 00 behind the first bit
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            g1_v  <= 1'b0;
            g2_v  <= 1'b0;
            g3_v  <= 1'b0;
            g4_v  <= 1'b0;
            run_v <= 1'b0;
            e_v   <= 1'b0;
        end else begin
            if (adv) begin
                g1_v  <= g0_v;
                g2_v  <= g1_v;
                g3_v  <= g2_v;
                g4_v  <= g3_v;
                run_v <= g4_v;
            end
            if (e_free) e_v <= run_v;
        end
    always_ff @(posedge clk) begin
        if (adv) begin
            g1    <= g0;
            g2    <= g1;
            g3    <= g2;
            g4    <= g3;
            a4    <= (g3.lst ? lc : xc) + A_W'(mp);
            run   <= g4;
            run_a <= a4[A_W-1:2];
            run_n <= g4.lst ? 8'((13'(a4[1:0]) + ((`TA(TOP) + 13'd7) >> 3) + 13'd3) >> 2) : rw;
            run_k <= '0;
            run_w <= '0;
        end else if (run_step) begin
            run_a <= run_a + (A_W-2)'(run_c);
            run_n <= run_n - run_c;
            run_k <= run_k + 1'b1;
            run_w <= run_w + run_c;
        end
        if (e_free) e <= e_n;
    end

    // ------------------------------------------------------------ the steps themselves
    logic                  bank_ok;
    logic [1:0][2:0]       use_n;                       // records that have started with this bank and whose job is not taken yet
    logic [1:0]            lb_busy;                     // list buffer is in use
    logic                  job_go, lr_end;
    assign bank_ok = (keep || (use_n[bank] == '0 && !x_busy[bank])) && !(is_att && lb_busy[bank]);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st   <= S_IDLE;
            sp   <= '0;
            sc   <= '0;
            gq   <= '0;
            g_lst <= 1'b0;
        end else begin
            unique case (st)
                S_IDLE: if (sp != wp && !hold) st <= S_CNT;
                S_CNT:  st <= S_WAIT;
                S_WAIT: if (!diff[15]) st <= S_FORM;
                S_FORM: begin
                    sc <= '0;
                    st <= form_mat ? (m_idle ? S_SKIP : S_MAT) : form_att ? S_DIV : S_SKIP;
                end
                S_DIV:  if (rk < 6'(tg) && rn < 6'(tg)) st <= S_ATT;
                S_MAT: begin
                    sc <= sc + 1'b1;
                    if (sc == 5'd8) st <= S_BANK;
                end
                S_ATT: begin
                    sc <= sc + 1'b1;
                    if (sc == 5'd4 && (n < 0 || {1'b0, dk} >= dn_s || (rho >> REQ_LG) != '0 || rk >= 6'(q))) st <= S_SKIP;
                    if (sc == 5'd5 && !tb_live) st <= S_SKIP;
                    if (sc == 5'd18) st <= S_BANK;
                end
                S_BANK: if (bank_ok) begin
                    st    <= S_ROWS;
                    g_lst <= is_att;
                    gq    <= '0;
                end
                S_ROWS: if (adv) begin
                    if (g_lst) g_lst <= 1'b0;
                    else if (gq != gq_n) gq <= gq + 1'b1;
                    else st <= S_DRAIN;
                end
                S_DRAIN: if (!(g1_v || g2_v || g3_v || g4_v || run_v || e_v)) st <= S_PUT;
                default: begin                          // S_PUT, S_SKIP
                    st <= S_IDLE;
                    sp <= sp + 1'b1;
                end
            endcase
        end
    always_ff @(posedge clk) begin
        if (st == S_IDLE) r <= rec[s];
        diff <= cnt[`TM(WAIT_CNT)] - `TM(WAIT_VAL);
        if (m_en) begin
            mp_l <= ma * mb[7:0];
            mp_h <= ma * mb[15:8];
            mp   <= {mp_h, 8'd0} + 37'(mp_l);
        end
        // the divider: how often Tg goes into k and into N
        if (st == S_FORM) begin
            rk   <= 6'(mi);
            rn   <= 6'd1 << nlg;
            dk   <= '0;
            dn_s <= '0;
            gq_n <= keep ? '0 : is_att ? GO_W'(1) : GO_W'(ROWS) >> (2'd2 - lay);
        end
        if (st == S_DIV) begin
            if (rk >= 6'(tg)) begin
                rk <= rk - 6'(tg);
                dk <= dk + 1'b1;
            end
            if (rn >= 6'(tg)) begin
                rn   <= rn - 6'(tg);
                dn_s <= dn_s + 1'b1;
            end
        end
        // factors set in step n give their product in step n + 3
        if (st == S_MAT) begin
            unique case (sc)
                5'd0:    begin ma <= 21'(mi);         mb <= `TM(BSTEP);  end
                5'd1:    begin ma <= 21'(fs);         mb <= `TM(XSHARE); end
                5'd2:    begin ma <= 21'(fs);         mb <= `TM(LSTEP);  end
                5'd3:    begin ma <= 21'(`TM(OUTS));  mb <= 16'(beats);  dn.base <= r[R_TILE_MAT_BASE_LSB + 6 +: B_W] + B_W'(mp); end
                5'd4:    begin ma <= 21'(v0);         mb <= `TM(XSTEP);  xc <= `TM(XBASE) + A_W'(mp); end
                5'd5:    begin ma <= 21'(v0);         mb <= `TM(TSTEP);  dc <= `TM(DEST) + A_W'(mp); end
                5'd6:    nu <= 24'(mp);
                5'd7:    xc <= xc + A_W'(mp);
                5'd8:    dc <= dc + A_W'(mp);
                default: ;
            endcase
        end
        if (st == S_ATT) begin
            unique case (sc)
                5'd0:    begin ma <= 21'(gn);         mb <= 16'(dn_s); n <= 18'(signed'(`TA(NFIRST))) + signed'({13'd0, dk}); end
                5'd3:    n <= n + signed'(18'(mp));
                5'd4:    begin ma <= 21'(rho[5:0]);   mb <= 16'(q); end
                5'd5:    begin ma <= 21'(g);          mb <= 16'(`TA(HG1)) + 1'b1; {tb_base, tb_len, tb_cap} <= {t_rd[0][24:0], t_rd[1][20:0], t_rd[3][10:0]}; end
                5'd7:    u <= 11'(mp) + 11'(rk);
                5'd8:    begin ma <= 21'(v);          mb <= `TA(QSTEP); ghg <= 14'(mp); end
                5'd9:    begin ma <= 21'(v);          mb <= `TA(LISTEP); end
                5'd10:   begin ma <= 21'(v);          mb <= `TA(TSTEP);  xc <= `TA(QBASE) + A_W'({ghg, 2'b00}); end
                5'd11:   begin ma <= 21'(g);          mb <= 16'(`TA(LGSTEP)); xc <= xc + A_W'(mp); dc <= `TA(DEST) + (`TA(E4) ? A_W'({ghg, 2'b00}) : A_W'({ghg, 3'b000})); end
                5'd12:   begin ma <= 21'(g);          mb <= 16'(`TA(KSTEP)); lc <= `TA(LIST) + A_W'(mp); end
                5'd13:   dc <= dc + A_W'(mp);
                5'd14:   lc <= lc + A_W'({mp[28:0], 2'b00});
                5'd15:   begin ma <= 21'(`TA(KOFF)) + 21'(mp); mb <= 16'(tb_cap); end
                5'd18:   dn.base <= tb_base + B_W'(mp);
                default: ;
            endcase
        end
        if (st == S_ROWS && adv) begin                  // from here on the multiplier works for the rows
            ma <= is_att ? '0 : 21'(line_of(g0.row));
            mb <= `TM(XSTEP);
        end
        if (st == S_BANK) begin
            dn.att   <= is_att;
            dn.bank  <= bank;
            dn.tok   <= is_att ? 8'(`TA(HG1)) + 1'b1 : 8'(ROWS);
            dn.beats <= beats;
            dn.outs  <= is_att ? 16'(`TA(OUTS)) : `TM(OUTS);
            dn.c     <= `TA(C);
            dn.k     <= `TA(K);
            dn.tag   <= r[R_TILE_MAT_TAG_LSB +: 2];
            dn.mi    <= mi;
            dn.nblk  <= 18'((nu + 24'd63) >> 6);
            dn.lastw <= 4'((nu - 24'd1) >> 2);
            dn.top   <= `TA(TOP);
            dn.loff  <= lc[1:0];
            dn.vis   <= 22'(tb_len) + (`TA(CAUSAL) ? 22'(rk) + 22'd1 : 22'(q));
            dn.wto   <= to_me;
            dn.oto   <= to_me;
            if (is_mat) begin                           // groups: weights for one place in every rectangle, operands for one rectangle in every half
                dn.wto <= '0;
                dn.wto.members <= 7'(g_hi - g_lo) + 7'd1;
                for (int i = 0; i < NC; i++)            dn.wto.xm[i + 1] <= (3'(i) & 3'((1 << gx) - 1)) == (3'(mi) & 3'((1 << gx) - 1));
                for (int i = 0; i < 1 << ROW_LG; i++)   dn.wto.ym[(h ? TILE_Y1 : TILE_Y0) + i] <= (5'(i) & 5'((1 << gy) - 1)) == (mi >> gx);
                if (`TM(XSHARE) == '0) begin
                    dn.oto <= '0;
                    dn.oto.members <= 7'd1 << (nlg + 3'(HALF_LG));
                    for (int i = 0; i < NC; i++)        dn.oto.xm[i + 1] <= (3'(i) >> gx) == (c >> gx);
                    for (int i = 0; i < 1 << ROW_LG; i++) begin
                        dn.oto.ym[TILE_Y0 + i] <= (2'(i) >> gy) == (pr >> gy);
                        if (HALF_LG != 0) dn.oto.ym[TILE_Y1 + i] <= (2'(i) >> gy) == (pr >> gy);
                    end
                end
            end
        end
        if (st == S_ROWS) de[s] <= dn;
    end
    assign tb_live = live[rho[REQ_LG-1:0]];
    assign t_re    = st == S_ATT && sc == 5'd4;
    assign t_ra    = rho[REQ_LG-1:0];

    // tile_out hears of it before the job is given
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) ctx_valid <= 1'b0;
        else        ctx_valid <= st == S_BANK && bank_ok;
    always_ff @(posedge clk) begin
        ctx_slot <= s;
        ctx <= '{att: is_att, e4: `TM(E4), both: `TM(BOTH), own: is_mat && own, rexp: is_att ? `TA(REXP) : `TM(REXP), shr: is_att ? 2'd0 : shr, row1: 7'(`TA(HG1)),
                 step: is_att ? (`TA(E4) ? 16'd4 : 16'd8) : `TM(TSTEP), dest: dc,
                 words: is_att ? ((NW_W'(`TA(HG1)) + 1'b1) << !`TA(E4)) << (`TA(BOTH) && DIE_LG != 0) : m_words};
    end

    // ------------------------------------------------------------ jobs: in the order of the records, each when its operands are in the tile
    logic [QN_LG:0]        gp;                          // next record to be given
    logic [QN_LG-1:0]      gs;
    logic [1:0][13:0]      left;                        // operand words of a bank that are asked for and not in the tile yet
    logic [2:0]            att_in;                      // attentions inside attn_tile
    logic                  job_ok;
    assign gs      = gp[QN_LG-1:0];
    assign job_ok  = gp != sp && !none[gs] && asked[gs] && left[de[gs].bank] == '0 && (!de[gs].att || att_in == '0 || (de[gs].c == cfg_c && de[gs].k == cfg_k));
    assign job_go  = job_valid && job_ready;
    assign go_valid = job_go;
    assign go_slot  = gs;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            gp        <= '0;
            job_valid <= 1'b0;
            att_in    <= '0;
            asked     <= '0;
            use_n     <= '0;
        end else begin
            if (job_go || (gp != sp && none[gs])) gp <= gp + 1'b1;
            if (job_valid) job_valid <= !job_ready;
            else           job_valid <= job_ok;
            att_in <= att_in + 3'(job_go && job_att) - 3'(att_done);
            if (st == S_PUT)  asked[s] <= 1'b1;
            if (st == S_BANK) asked[s] <= 1'b0;
            for (int i = 0; i < 2; i++)
                use_n[i] <= use_n[i] + 3'(st == S_BANK && bank_ok && bank == 1'(i)) - 3'(job_go && job_bank == 1'(i));
        end
    always_ff @(posedge clk) if (!job_valid) begin
        job_att   <= de[gs].att;
        job_bank  <= de[gs].bank;
        job_tok   <= de[gs].tok;
        job_tag   <= 8'(gs);
        job_addr  <= HA_W'(de[gs].base);
        job_beats <= de[gs].beats;
        job_outs  <= de[gs].outs;
        if (job_ok && de[gs].att) {cfg_c, cfg_k} <= {de[gs].c, de[gs].k};
    end

    // ------------------------------------------------------------ blocks that attn_tile wants -> fields; the block map
    // Weights come as answers to a group. They carry two bits of the record's tag and five of the block's number; the map says which place of the buffer this is. Words that this tile did not
    // ask for (it is idle in that record) find no entry and are dropped. Entries of a list are asked for alone and carry the place itself.
    logic [NQ-1:0][QN_LG-1:0] kq;                       // jobs in the order of their fetches
    logic [QN_LG:0]        kw, kp;
    logic [QN_LG-1:0]      ks;
    desc_t                 kd;
    logic [17:0]           kn;                          // number of the block in its job
    logic                  k_last, k1_v, k1_last, k1_none, k1_free, k2_v, k2_last, k2_free, k_ins, k_close;
    logic [B_W-1:0]        k1_b;
    logic [SLOT_LG-1:0]    k1_t;
    logic [4:0]            k1_n;
    logic [QN_LG-1:0]      k1_s;
    ask_t                  k2, k2_n;
    logic                  fl_push;                     // words that nobody sends: a block without entries, the end of a short one
    assign ks       = kq[kp[QN_LG-1:0]];
    assign kd       = de[ks];
    assign k_last   = kd.att ? kr_addr[HA_W-1] : kn == kd.nblk - 1'b1;
    assign k2_free  = !k2_v || k_ins;
    assign k1_free  = !k1_v || (k1_none ? !fl_push : k2_free);
    assign kr_ready = k1_free;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            kw   <= '0;
            kp   <= '0;
            kn   <= '0;
            k1_v <= 1'b0;
            k2_v <= 1'b0;
        end else begin
            kw <= kw + (QN_LG+1)'(job_go);
            if (kr_valid && kr_ready) begin
                kn <= k_last ? '0 : kn + 1'b1;
                kp <= kp + (QN_LG+1)'(k_last);
            end
            if (k1_free) k1_v <= kr_valid;
            if (k2_free) k2_v <= k1_v && !k1_none;
        end
    always_comb begin
        k2_n         = '0;
        k2_n.hf      = h;
        k2_n.prt     = port_of(k1_b, PORT_LG);
        k2_n.slot    = k1_s;
        k2_n.f.word  = {21'(k1_b >> PORT_LG), 4'd0};
        k2_n.f.words = !de[k1_s].att && k1_last ? de[k1_s].lastw : 4'd15;
        k2_n.f.place[A_BLK_CHM_LSB +: A_BLK_CHM_W] = 2'd1;
        if (de[k1_s].att) k2_n.f.place[A_BLK_SEQ_LSB +: A_BLK_SEQ_W] = 7'(k1_t);
        else begin
            k2_n.f.place[A_BLK_SEQ_LSB +: A_BLK_SEQ_W] = {de[k1_s].tag, k1_n};
            k2_n.f.place[A_BLK_G_LSB]                  = 1'b1;
            k2_n.f.gidx = {2'b10, 1'b0, de[k1_s].mi, de[k1_s].tag, k1_n};
        end
    end
    always_ff @(posedge clk) begin
        if (job_go) kq[kw[QN_LG-1:0]] <= gs;
        if (k1_free) begin
            k1_b    <= kr_addr[B_W-1:0];
            k1_none <= kd.att && kr_addr[HA_W-2];
            k1_last <= k_last;
            k1_t    <= kr_tag;
            k1_n    <= kn[4:0];
            k1_s    <= ks;
        end
        if (k2_free) begin
            k2      <= k2_n;
            k2_last <= k1_last;
        end
    end

    // ------------------------------------------------------------ request packets under construction: fields for the same row of ports, askers and record
    fld_t [NB-1:0][NC-1:0]   bf;
    logic [NB-1:0][NC-1:0]   bh;                        // field is there
    logic [NB-1:0][QN_LG-1:0] bs;                       // record
    logic [NB-1:0]           bc;                        // send it without waiting any longer
    logic [NB-1:0][9:0]      bt;                        // its age
    logic [NX-1:0][NC-1:0][2:0] open;                   // fields at every port of this die without an answer
    logic [NB-1:0]           cand;
    logic                    pk_v, pk_ok, pk_send;      // the next one to be sent: chosen, then closed and looked at once more
    logic [BI_W-1:0]         pk;
    logic [BI_W-1:0]         e_b, k_b;                  // where a field belongs
    logic [2:0]              e_c, k_c;
    logic                    e_fit, k_fit;
    logic [FIFO_LG:0]        room;                      // free places in the operand FIFO, less those that are asked for
    function automatic logic [BI_W-1:0] place_of(input logic opr, input logic hf, input logic [3:0] prt);
        int k;
        k = FAR_LG != 0 && (prt >> COL_LG) != '0 ? 1 : 0;
        if (opr) k += hf ? NK : 0;
        else     k += NX;
        return BI_W'(k);
    endfunction
    assign e_b   = place_of(e.opr, e.hf, e.prt);
    assign k_b   = place_of(1'b0, h, k2.prt);
    assign e_c   = 3'(e.prt) & 3'(NC - 1);
    assign k_c   = 3'(k2.prt) & 3'(NC - 1);
    assign e_fit = !(pk_v && pk == e_b) && (bh[e_b] == '0 || (bs[e_b] == e.slot && !bh[e_b][COL_LG'(e_c)] && !bc[e_b])) && (!e.opr || room >= (FIFO_LG+1)'(e.f.words) + 1'b1);
    assign k_fit = !(pk_v && pk == k_b) && (bh[k_b] == '0 || (bs[k_b] == k2.slot && !bh[k_b][COL_LG'(k_c)] && !bc[k_b])) && !(e_v && e_b == k_b);
    assign e_ins = e_v && e_fit;
    assign k_ins = k2_v && k_fit;
    assign e_free = !e_v || e_ins;
    always_comb begin
        for (int b = 0; b < NB; b++) begin
            logic [2:0] lim;
            int         x_row_no;
            x_row_no = b < NX ? b : (HALF_LG != 0 && h ? NK : 0) + b - NX;                      // row of ports
            lim      = bs[b] == rp[QN_LG-1:0] ? 3'd6 : 3'd5;                                    // one place of the six is for the oldest record
            cand[b]  = bh[b] != '0 && (bc[b] || &bh[b] || int'(bt[b]) >= (b >= NX && de[bs[b]].att ? WAIT_E : WAIT_X));
            for (int i = 0; i < NC; i++) if (bh[b][i] && open[x_row_no][i] >= lim) cand[b] = 1'b0;
        end
    end
    logic [BI_W-1:0] pk_n;
    always_comb begin                                   // the next one behind the last one that was sent
        pk_n = pk;
        for (int i = NB; i > 0; i--) if (cand[BI_W'((int'(pk) + i) % NB)]) pk_n = BI_W'((int'(pk) + i) % NB);
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            pk_v    <= 1'b0;
            pk_ok   <= 1'b0;
            pk      <= '0;
            bh      <= '0;
            bc      <= '0;
            k_close <= 1'b0;
        end else begin
            // One packet in three cycles at most: the books of the ports are right again when the next one is looked for, and a field that slipped in while it was chosen is counted, too.
            if (!pk_v) begin
                pk_v  <= cand != '0;
                pk    <= pk_n;
                pk_ok <= 1'b0;
            end else if (!pk_ok) begin
                pk_v  <= cand[pk];
                pk_ok <= cand[pk];
            end else if (pk_send) begin
                pk_v  <= 1'b0;
                pk_ok <= 1'b0;
            end
            k_close <= k_ins && k2_last;                // no more blocks of this record
            for (int b = 0; b < NB; b++) begin
                if (e_v && !e_fit && e_b == BI_W'(b) && !(e.opr && room < (FIFO_LG+1)'(e.f.words) + 1'b1 && bs[b] == e.slot && !bh[b][COL_LG'(e_c)])) bc[b] <= bh[b] != '0;
                if (k2_v && !k_fit && k_b == BI_W'(b)) bc[b] <= bh[b] != '0;
                if (b >= NX && k_close)                bc[b] <= bh[b] != '0;
                if (st == S_PUT && !(b >= NX && !is_att)) bc[b] <= bh[b] != '0;
                if (e.opr && e_v && room < (FIFO_LG+1)'(16) && b < NX) bc[b] <= bh[b] != '0;    // no field may wait for words that wait for this packet
                if (pk_send && pk == BI_W'(b)) begin
                    bh[b] <= '0;
                    bc[b] <= 1'b0;
                end
            end
            if (e_ins) bh[e_b][COL_LG'(e_c)] <= 1'b1;
            if (k_ins) bh[k_b][COL_LG'(k_c)] <= 1'b1;
        end
    always_ff @(posedge clk) begin
        for (int b = 0; b < NB; b++) bt[b] <= bh[b] == '0 ? '0 : bt[b] + 10'(bt[b] != '1);
        if (e_ins) begin
            bf[e_b][COL_LG'(e_c)] <= e.f;
            bs[e_b]               <= e.slot;
        end
        if (k_ins) begin
            bf[k_b][COL_LG'(k_c)] <= k2.f;
            bs[k_b]               <= k2.slot;
        end
    end

    // ------------------------------------------------------------ memory plane in
    logic [67:0]            o_h;
    logic [24:0]            o_a;
    logic [9:0]             o_p;
    logic                   d_blk, d_opr, d_hit, d_own, d_lst, d_end;
    logic [6:0]             d_seq;
    logic [127:0]           map_v;
    logic [127:0][SLOT_LG-1:0] map_t;                   // place in the buffer
    logic [127:0][3:0]      map_n;                      // words, less 1
    logic                   q_opr, q_lst, q_kd, q_first;
    logic [4:0]             q_port;
    logic [16:0]            q_a;
    logic [SLOT_LG-1:0]     q_tag;
    logic [2047:0]          q_d;
    logic [7:0][SLOT_LG+3:0] fq;                        // {place in the buffer, words that are missing, less 1}
    logic [3:0]             fq_w, fq_r;
    logic [3:0]             fq_n;
    logic                   fl_v, fl_take;
    logic [SLOT_LG+3:0]     fl_d;                       // end of a short block, on its way into fq
    assign o_h   = mo_d[2115:2048];
    assign o_a   = o_h[HDR_ADDR_LSB +: HDR_ADDR_W];
    assign o_p   = o_h[HDR_PLACE_LSB +: HDR_PLACE_W];
    assign d_blk = mo_valid && o_h[HDR_KIND_LSB +: HDR_KIND_W] == 4'(KIND_BLK);
    assign d_opr = mo_valid && o_h[HDR_KIND_LSB +: HDR_KIND_W] == 4'(KIND_OPR);
    assign d_seq = o_a[A_BLK_SEQ_LSB +: A_BLK_SEQ_W];
    assign d_hit = d_blk && o_a[A_BLK_G_LSB] && map_v[d_seq];
    assign d_lst = d_blk && !o_a[A_BLK_G_LSB] && o_a[A_BLK_LST_LSB];
    assign d_own = d_blk && !o_a[A_BLK_G_LSB] && !o_a[A_BLK_LST_LSB];
    assign d_end = d_hit && o_a[A_BLK_WORD_LSB +: A_BLK_WORD_W] == map_n[d_seq];
    assign fl_v    = fq_w != fq_r;
    assign fl_take = fl_v && !mo_valid;                 // a word without contents in a cycle without a packet
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            map_v <= '0;
            q_opr <= 1'b0;
            q_lst <= 1'b0;
            q_kd  <= 1'b0;
            q_first <= 1'b0;
            fq_w  <= '0;
            fq_r  <= '0;
            fq_n  <= '0;
            fl_push <= 1'b0;
        end else begin
            fl_push <= d_end && map_n[d_seq] != 4'd15;  // goes before a block without entries
            if (d_end) map_v[d_seq] <= 1'b0;
            if (k1_v && k2_free && !k1_none && !de[k1_s].att) map_v[{de[k1_s].tag, k1_n}] <= 1'b1;
            q_opr   <= d_opr;
            q_lst   <= d_lst;
            q_kd    <= d_hit || d_own || fl_take;
            q_first <= (d_opr || d_lst || d_hit || d_own) && o_p[PL_FIRST];
            fq_w    <= fq_w + 4'(fl_push || (k1_v && k1_none));
            if (fl_take) begin
                fq_n <= fq_n == fq[fq_r[2:0]][3:0] ? '0 : fq_n + 1'b1;
                fq_r <= fq_r + 4'(fq_n == fq[fq_r[2:0]][3:0]);
            end
        end
    always_ff @(posedge clk) begin
        if (k1_v && k2_free && !k1_none && !de[k1_s].att) begin
            map_t[{de[k1_s].tag, k1_n}] <= k1_t;
            map_n[{de[k1_s].tag, k1_n}] <= k2_n.f.words;
        end
        fl_d <= {map_t[d_seq], 4'd14 - map_n[d_seq]};
        if (fl_push)               fq[fq_w[2:0]] <= fl_d;
        else if (k1_v && k1_none)  fq[fq_w[2:0]] <= {k1_t, 4'd15};
        q_a    <= o_a[16:0];
        q_port <= port_no(o_p[PL_X_LSB +: 4], o_p[PL_Y_LSB +: 5]);
        q_tag  <= d_hit ? map_t[d_seq] : d_own ? d_seq[SLOT_LG-1:0] : fq[fq_r[2:0]][4 +: SLOT_LG];
        if (mo_valid || fl_v) q_d <= mo_valid ? mo_d[2047:0] : '0;
    end
    assign kd_valid = q_kd;
    assign kd_tag   = q_tag;
    assign kd_data  = q_d;

    // ------------------------------------------------------------ operands: FIFO outside, four beats per word
    logic [FIFO_LG:0]  fw, fr;
    logic              c_v, c_pop, c_end, cp_v, cp_b;
    logic [1:0]        cs, w_last;                      // beat of the word; the last one, found when it is written
    logic              li_v, li_b;                      // words that were asked for in the cycle before
    logic [4:0]        li_n;
    logic [16:0]       ca;
    logic [1:0]        c_lay;
    logic [6:0]        c_row, c_word;
    logic [1:0]        bk_att;                          // what the bank is loaded for
    logic [1:0][7:0]   bk_beats;
    assign f_we   = q_opr;
    assign f_wa   = fw[FIFO_LG-1:0];
    assign w_last = q_a[A_OPR_LAY_LSB +: A_OPR_LAY_W] == 2'd2 && !bk_att[q_a[A_OPR_BANK_LSB]] && q_a[A_OPR_WORD_LSB + 2 +: 5] == 5'((bk_beats[q_a[A_OPR_BANK_LSB]] - 8'd1) >> 2) ?
                    2'(bk_beats[q_a[A_OPR_BANK_LSB]] - 8'd1) : 2'd3;                    // nothing behind the last beat of a row
    assign f_wd   = {w_last, q_a, q_d};
    assign f_re   = fw != fr && (!c_v || c_pop);
    assign f_ra   = fr[FIFO_LG-1:0];
    assign ca     = f_rd[2064:2048];
    assign c_lay  = ca[A_OPR_LAY_LSB +: A_OPR_LAY_W];
    assign c_row  = ca[A_OPR_ROW_LSB +: A_OPR_ROW_W] | (c_lay == 2'd0 ? 7'(cs) : c_lay == 2'd1 ? 7'(cs[1]) : 7'd0);
    assign x_bank = ca[A_OPR_BANK_LSB];
    // matrix: row code {half, line}. Attention: a run goes over the rows, one word for each; the port counts the words up, so the row is the first one + the number of the word
    assign c_word = ca[A_OPR_WORD_LSB +: A_OPR_WORD_W];
    assign x_row  = bk_att[x_bank] ? c_row[R_W-1:0] + R_W'(c_word >> 2) : HALF_LG == 0 ? c_row[R_W-1:0] : R_W'({c_row[LN_LG-1:0] >> 2, c_row[LN_LG], c_row[1:0]});
    assign x_addr = bk_att[x_bank] ? 7'(cs) : c_lay == 2'd0 ? 7'd0 : c_lay == 2'd1 ? 7'(cs[0]) : c_word | 7'(cs);
    assign x_data = f_rd[{1'b0, cs, 9'd0} +: 512];
    assign x_valid = c_v;
    assign c_end  = cs == f_rd[F_W-1 -: 2];
    assign c_pop  = c_v && x_ready && c_end;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            fw   <= '0;
            fr   <= '0;
            c_v  <= 1'b0;
            cs   <= '0;
            left <= '0;
            room <= (FIFO_LG+1)'(1 << FIFO_LG);
            cp_v <= 1'b0;
            li_v <= 1'b0;
        end else begin
            cp_v <= c_pop;
            li_v <= e_ins && e.opr;
            fw <= fw + (FIFO_LG+1)'(f_we);
            fr <= fr + (FIFO_LG+1)'(f_re);
            if (f_re)       c_v <= 1'b1;
            else if (c_pop) c_v <= 1'b0;
            if (c_v && x_ready) cs <= c_end ? '0 : cs + 1'b1;
            room <= room + (FIFO_LG+1)'(cp_v) - (e_ins && e.opr ? (FIFO_LG+1)'(e.f.words) + 1'b1 : '0);
            for (int i = 0; i < 2; i++)
                left[i] <= left[i] + (li_v && li_b == 1'(i) ? 14'(li_n) : '0) - 14'(cp_v && cp_b == 1'(i));
        end
    always_ff @(posedge clk) begin
        cp_b <= x_bank;
        li_b <= bank;
        li_n <= 5'(e.f.words) + 1'b1;
    end
    always_ff @(posedge clk) if (st == S_BANK && bank_ok && !keep) begin
        bk_att[bank]   <= is_att;
        bk_beats[bank] <= beats;
    end

    // ------------------------------------------------------------ list of chosen units -> blocks. Units behind the token's own entry are left out; a list without any other gives a block without entries
    logic [1:0][7:0]   lw_v;                            // words of a list that have come
    logic              lr_on, lr_rd, lr_v, i1_v, i1_end, i2_v, i2_end, h_v, lr_en, i2_see;
    logic [QN_LG-1:0]  lr_s;
    logic              lr_b;
    logic [2:0]        lr_w;                            // word
    logic [4:0]        lr_i;                            // item in it
    logic [12:0]       lr_n;                            // items still to come
    logic [20:0]       i1_u;
    logic signed [25:0] i2_d;
    logic [B_W-1:0]    i2_b, h_b;
    logic [4:0]        h_l;
    logic              flush;                           // the last one leaves
    assign l_we  = q_lst;
    assign l_wa  = {q_a[A_BLK_SEQ_LSB], q_a[A_BLK_WORD_LSB +: 3]};
    always_comb for (int i = 0; i < 32; i++) l_wd[F_LIST_ITEM_UNIT_W * i +: F_LIST_ITEM_UNIT_W] = q_d[64 * i + F_LIST_ITEM_UNIT_LSB +: F_LIST_ITEM_UNIT_W];
    assign lr_en  = !blk_valid || blk_ready;
    assign lr_rd  = lr_on && !lr_v && lw_v[lr_b][lr_w];
    assign l_re   = lr_rd;
    assign l_ra   = {lr_b, lr_w};
    assign i2_see = i2_d > 0;
    assign lr_end = lr_en && flush;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            lw_v      <= '0;
            lb_busy   <= '0;
            lr_on     <= 1'b0;
            lr_v      <= 1'b0;
            i1_v      <= 1'b0;
            i2_v      <= 1'b0;
            h_v       <= 1'b0;
            flush     <= 1'b0;
            blk_valid <= 1'b0;
        end else begin
            if (q_lst) lw_v[l_wa[3]][l_wa[2:0]] <= 1'b1;
            if (st == S_BANK && bank_ok && is_att) begin
                lb_busy[bank] <= 1'b1;
                lw_v[bank]    <= '0;
            end
            if (lr_end) lb_busy[lr_b] <= 1'b0;
            if (job_go && job_att) lr_on <= 1'b1;
            if (lr_rd) lr_v <= 1'b1;
            if (lr_en) begin
                if (lr_v && (lr_i == 5'd31 || lr_n == 13'd1)) lr_v  <= 1'b0;
                if (lr_v && lr_n == 13'd1)                    lr_on <= 1'b0;
                i1_v      <= lr_v;
                i2_v      <= i1_v;
                flush     <= i2_v && i2_end;
                h_v       <= flush ? 1'b0 : h_v || (i2_v && i2_see);
                blk_valid <= (i2_v && i2_see && h_v) || flush;
            end
        end
    always_ff @(posedge clk) begin
        if (job_go && job_att) begin
            lr_s <= gs;
            lr_b <= job_bank;
            lr_w <= '0;
            lr_i <= {de[gs].loff, 3'd0};
            lr_n <= de[gs].top;
        end else if (lr_en && lr_v) begin
            lr_i <= lr_i + 1'b1;
            lr_n <= lr_n - 1'b1;
            if (lr_i == 5'd31) lr_w <= lr_w + 1'b1;
        end
        if (lr_en) begin
            i1_u   <= l_rd[lr_i];
            i1_end <= lr_n == 13'd1;
            i2_d   <= signed'({4'd0, de[lr_s].vis}) - signed'({1'b0, i1_u, 4'd0});
            i2_b   <= de[lr_s].base + B_W'(i1_u);
            i2_end <= i1_end;
            if (i2_v && i2_see) begin
                h_b <= i2_b;
                h_l <= i2_d > 26'sd15 ? 5'd16 : i2_d[4:0];
            end
            blk_addr <= {flush, flush && !h_v, h_b};
            blk_len  <= h_v ? h_l : '0;
            blk_last <= flush;
        end
    end

    // ------------------------------------------------------------ end of a record
    logic                  ret_ok;
    logic [QN_LG-1:0]      rs, as;                      // record to be given back; one whose ADD is due
    logic                  as_far, add_go, ret_go;
    assign rs     = rp[QN_LG-1:0];
    assign ret_ok = ended[rs] && !add_n[rs] && !add_f[rs];
    always_comb begin
        as = '0;
        for (int i = NQ - 1; i >= 0; i--) if (add_n[i] || add_f[i]) as = QN_LG'(i);
        as_far = !add_n[as];
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            rp    <= '0;
            ended <= '0;
            add_n <= '0;
            add_f <= '0;
            none  <= '0;
        end else begin
            rp <= rp + (QN_LG+1)'(ret_go);
            if (ret_go) ended[rs] <= 1'b0;
            if (add_go && !as_far) add_n[as] <= 1'b0;
            if (add_go && as_far)  add_f[as] <= 1'b0;
            if (st == S_SKIP) begin
                ended[s] <= 1'b1;
                none[s]  <= 1'b1;
                add_n[s] <= `TM(ADD_VAL) != '0 && `TM(ADD_FAR) != 2'd1;
                add_f[s] <= `TM(ADD_VAL) != '0 && `TM(ADD_FAR) != 2'd0;
            end
            if (st == S_BANK) none[s] <= 1'b0;
            if (end_valid) begin
                ended[end_slot] <= 1'b1;
                add_n[end_slot] <= rec[end_slot][R_TILE_MAT_ADD_VAL_LSB +: R_TILE_MAT_ADD_VAL_W] != '0 && rec[end_slot][R_TILE_MAT_ADD_FAR_LSB +: R_TILE_MAT_ADD_FAR_W] != 2'd1;
                add_f[end_slot] <= rec[end_slot][R_TILE_MAT_ADD_VAL_LSB +: R_TILE_MAT_ADD_VAL_W] != '0 && rec[end_slot][R_TILE_MAT_ADD_FAR_LSB +: R_TILE_MAT_ADD_FAR_W] != 2'd0;
            end
        end

    // ------------------------------------------------------------ errors, speed counters, reading of registers
    localparam int NE = 7;
    localparam int NS = 8;
    logic [NE-1:0]         er, er_set;                  // 0 form, 1 record without a place, 2 kind on the second plane, 3 kind on the memory plane, 4 register, 5 ACK, 6 second read
    logic [14:0]           er_to;                       // on an error ADD 1 to {y, x, counter}
    logic                  er_v, er_go;
    logic [NS-1:0][31:0]   sp_n;
    logic [NS-1:0]         sp_inc;                      // in the cycle before
    logic [3:0]            sp_fields, sp_f;
    logic                  rg_v, rg_go;                 // a register is to be read
    logic [17:0]           rg_off;
    logic [4:0]            rg_tag, rg_y;
    logic [3:0]            rg_x;
    logic                  rg_far;
    logic [31:0]           rg_d;
    assign er_set = {reg_r && rg_v, bad_ack, is_reg && !reg_w && !reg_r, mo_valid && !d_blk && !d_opr, i_v && !(is_add || is_ack || is_rec || is_reg), is_rec && full,
                     st == S_FORM && !form_mat && !form_att};
    assign err    = er != '0;
    always_comb begin
        sp_fields = '0;
        for (int i = 0; i < NC; i++) sp_fields += 4'(bh[pk][i]);
    end
    always_ff @(posedge clk) sp_f <= sp_fields;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            er    <= '0;
            er_to <= '0;
            er_v  <= 1'b0;
            hold  <= 1'b0;
            sp_n  <= '0;
            sp_inc <= '0;
            rg_v  <= 1'b0;
        end else begin
            er   <= (er & ~(reg_w && off == 18'h41 ? i_w[NE-1:0] : '0)) | er_set;
            er_v <= er_v ? !er_go : (er_set & ~er) != '0 && er_to[5:0] != '0;
            if (reg_w && off == 18'h42) hold  <= i_w[0];
            if (reg_w && off == 18'h43) er_to <= {i_w[16:12], i_w[11:8], i_w[5:0]};
            sp_inc <= {ret_go, out_wait, out_word, pk_send, pk_send, st == S_WAIT && diff[15], rp != wp && !beat, beat};
            for (int i = 0; i < NS; i++) sp_n[i] <= sp_n[i] + (i == 4 ? (sp_inc[4] ? 32'(sp_f) : '0) : 32'(sp_inc[i]));
            if (reg_r)      rg_v <= 1'b1;
            else if (rg_go) rg_v <= 1'b0;
        end
    always_ff @(posedge clk) if (reg_r && !rg_v) begin
        rg_off <= off;
        rg_tag <= i_a[A_REG_TAG_LSB +: A_REG_TAG_W];
        rg_x   <= i_e[X_REG_X_LSB +: X_REG_X_W];
        rg_y   <= i_e[X_REG_Y_LSB +: X_REG_Y_W];
        rg_far <= i_e[X_REG_FAR_LSB];
    end
    always_comb begin
        rg_d = '0;
        if (rg_off[17:6] == '0)            rg_d = 32'(cnt[rg_off[5:0]]);
        else if (rg_off == 18'h40)         rg_d = ID;
        else if (rg_off == 18'h41)         rg_d = 32'(er);
        else if (rg_off == 18'h42)         rg_d = 32'(hold);
        else if (rg_off == 18'h43)         rg_d = {15'd0, er_to[14:6], 2'd0, er_to[5:0]};
        else if (rg_off[17:2] == 16'h11)   rg_d = sp_n[{1'b0, rg_off[1:0]}];                   // +0x110 .. +0x12C
        else if (rg_off[17:2] == 16'h12)   rg_d = sp_n[{1'b1, rg_off[1:0]}];
    end

    // ------------------------------------------------------------ second plane out: first what others wait for, then requests
    logic                  o_free, o_v;
    logic [57:0]           o_hd;
    logic [63:0]           o_ex;
    logic [511:0]          o_dt;
    to_t                   o_to;
    logic                  pk_far, pk_hf;
    function automatic logic [57:0] header(input logic [9:0] xm, input logic [16:0] ym, input logic oth, input logic [24:0] addr, input int kind);
        return {4'(kind), addr, 1'b0, oth, ym, xm};
    endfunction
    assign o_free = !si_valid || si_ready;
    always_comb begin
        {add_go, ret_go, rg_go, er_go, pk_send} = '0;
        o_v    = 1'b0;
        o_hd   = '0;
        o_ex   = '0;
        o_dt   = '0;
        o_to   = int'(pk) < NX ? de[bs[pk]].oto : de[bs[pk]].wto;
        pk_hf  = int'(pk) < NX ? int'(pk) >= NK && HALF_LG != 0 : h;
        pk_far = FAR_LG != 0 && (int'(pk) < NX ? pk[0] : int'(pk) == NX + 1);
        if (o_free) begin
            if (add_n != '0 || add_f != '0) begin
                {o_v, add_go} = 2'b11;
                o_hd = header(rec[as][R_TILE_MAT_ADD_XM_LSB +: R_TILE_MAT_ADD_XM_W], rec[as][R_TILE_MAT_ADD_YM_LSB +: R_TILE_MAT_ADD_YM_W], as_far,
                              25'({rec[as][R_TILE_MAT_ADD_CNT_LSB +: R_TILE_MAT_ADD_CNT_W], rec[as][R_TILE_MAT_ADD_VAL_LSB +: R_TILE_MAT_ADD_VAL_W]}), KIND_ADD);
            end else if (ret_ok) begin
                {o_v, ret_go} = 2'b11;
                o_hd = header(10'd1, 17'd1 << CTL_Y, 1'b0, {3'd0, 3'd0, x, y, 2'd2, 8'd0}, KIND_ACK);
            end else if (er_v) begin
                {o_v, er_go} = 2'b11;
                o_hd = header(10'd1 << er_to[9:6], 17'd1 << er_to[14:10], 1'b0, 25'({er_to[5:0], 8'd1}), KIND_ADD);
            end else if (rg_v) begin
                {o_v, rg_go} = 2'b11;
                o_hd = header(10'd1 << rg_x, 17'd1 << rg_y, rg_far, {rg_tag, 2'd2, rg_off}, KIND_REG);
                o_dt = 512'(rg_d);
            end else if (pk_ok) begin
                {o_v, pk_send} = 2'b11;
                o_hd = header(10'(bh[pk]) << 1, 17'd1 << port_row(pk_hf, pk_far), 1'b0, '0, KIND_REQ);
                o_ex[X_REQ_RXM_LSB +: X_REQ_RXM_W]         = o_to.xm;
                o_ex[X_REQ_RYM_LSB +: X_REQ_RYM_W]         = o_to.ym;
                o_ex[X_REQ_RKIND_LSB +: X_REQ_RKIND_W]     = int'(pk) < NX ? 2'(KIND_OPR) : 2'(KIND_BLK);
                o_ex[X_REQ_MEMBERS_LSB +: X_REQ_MEMBERS_W] = o_to.members;
                for (int i = 0; i < NC; i++)
                    if (bh[pk][i]) begin
                        o_dt[64*i + F_REQ_FIELD_WORD_LSB +: F_REQ_FIELD_WORD_W]   = bf[pk][i].word;
                        o_dt[64*i + F_REQ_FIELD_WORDS_LSB +: F_REQ_FIELD_WORDS_W] = bf[pk][i].words;
                        o_dt[64*i + F_REQ_FIELD_PLACE_LSB +: F_REQ_FIELD_PLACE_W] = bf[pk][i].place;
                        o_dt[64*i + F_REQ_FIELD_GIDX_LSB +: F_REQ_FIELD_GIDX_W]   = bf[pk][i].gidx;
                        o_dt[64*i + F_REQ_FIELD_VALID_LSB]                        = 1'b1;
                    end
            end
        end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)      si_valid <= 1'b0;
        else if (o_free) si_valid <= o_v;
    always_ff @(posedge clk) if (o_free && o_v) si_d <= {o_hd, o_ex, o_dt};

    // fields without an answer: one more with a packet, one less with the first word of an answer
    logic [NX-1:0]         sent_x;                      // row of ports of the packet
    always_comb begin
        sent_x = '0;
        if (pk_send) sent_x[int'(pk) < NX ? int'(pk) : (HALF_LG != 0 && h ? NK : 0) + int'(pk) - NX] = 1'b1;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) open <= '0;
        else
            for (int a = 0; a < NX; a++)
                for (int i = 0; i < NC; i++)
                    open[a][i] <= open[a][i] + 3'(sent_x[a] && bh[pk][i]) - 3'(q_first && int'(q_port[COL_LG-1:0]) == i && a == (HALF_LG != 0 && q_port[4] ? NK : 0) + (FAR_LG != 0 && q_port[COL_LG] ? 1 : 0));

`ifndef SYNTHESIS
    logic armed;                                        // assertions count from the first reset on, not on the random values before it
    /* verilator lint_off SYNCASYNCNET */               // assertions read the reset
    initial armed = 1'b0;
    always @(negedge rst_n) armed <= 1'b1;
    a_si:   assert property (@(posedge clk) disable iff (!rst_n || !armed) si_valid && !si_ready |=> si_valid && $stable(si_d));
    a_job:  assert property (@(posedge clk) disable iff (!rst_n || !armed) job_valid && !job_ready |=> job_valid && $stable({job_att, job_bank, job_tok, job_tag, job_addr, job_beats, job_outs}));
    a_blk:  assert property (@(posedge clk) disable iff (!rst_n || !armed) blk_valid && !blk_ready |=> blk_valid && $stable({blk_addr, blk_len, blk_last}));
    a_free: assert property (@(posedge clk) disable iff (!rst_n || !armed) x_valid |-> !x_busy[x_bank]);                    // never into a bank at work
    a_fifo: assert property (@(posedge clk) disable iff (!rst_n || !armed) f_we |-> (fw - fr) != (FIFO_LG+1)'(1 << FIFO_LG));
    a_fill: assert property (@(posedge clk) disable iff (!rst_n || !armed) (fq_w - fq_r) <= 4'd8);
    a_open: assert property (@(posedge clk) disable iff (!rst_n || !armed) q_first |-> open[(HALF_LG != 0 && q_port[4] ? NK : 0) + (FAR_LG != 0 && q_port[COL_LG] ? 1 : 0)][q_port[COL_LG-1:0]] != '0);
    a_part: assert property (@(posedge clk) disable iff (!rst_n || !armed) run_v && !run.lst && !is_att && `TM(XSHARE) == '0 |-> run_k != 2'd3);        // part 3 would meet the numbers of the weights
    a_map:  assert property (@(posedge clk) disable iff (!rst_n || !armed) k1_v && k2_free && !k1_none && !de[k1_s].att |-> !map_v[{de[k1_s].tag, k1_n}]);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`undef TM
`undef TA
`default_nettype wire
