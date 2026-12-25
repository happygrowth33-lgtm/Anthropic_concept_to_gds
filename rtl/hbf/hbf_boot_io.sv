// hbf_boot_io: what hbf_boot does with the core dies, one operation at a time, with the error-correcting code.
//
//   words -> pattern -> bch_enc -----> |          | -> bl_d                         messages of 72 bits, see hbf_boot_pkg;
//                                      | one word |                                 hbf_boot_dat at the other end has the wide
//   words <- pattern <- bch_dec_seq <- |          | <- bu_d                         register and the pins of hbf_cmd
//
// `go` starts an operation; the operands stand still until `done`. No operation can hang: a core die that does not
// answer for LIMIT cycles ends it with `late` for its side. For factory marks it is an eighth of that: nothing but a sense goes on
// then, and there may be a silent plane in every pair, 64 x 2 ms.
// While the channel runs (`lend`) the write path has to lend the plane first: lp_req, lp_gnt.
`default_nettype none
module hbf_boot_io
    import hbf_pkg::*, hbf_mgt_pkg::*, hbf_boot_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int LIMIT  = 16_000_000,          // cycles; longer than any erase
    parameter int REST_LG = 10                  // 2**REST_LG cycles before a plane is asked for (again)
) (
    input  wire                             clk,
    input  wire                             rst_n,

    input  wire                             go,
    input  wire  io_op_t                    op,
    input  wire  [1:0]                      side,       // planes {pair, 0}, {pair, 1} that take part; READ and PEEK: one
    input  wire  [PL_LG-2:0]                pair,
    input  wire  [PB_W-1:0]                 blk,
    input  wire  [BLK_LG-1:0]               page,
    input  wire  [2:0]                      lvl,
    input  wire                             lend,       // ERASE, PROG with one side: beside the traffic
    output logic                            done,       // one cycle, with fail, late, denied and mark
    output logic [1:0]                      fail,       // program or erase failed, or late
    output logic [1:0]                      late,
    output logic                            denied,     // the plane was not lent in time, nothing was done
    output logic                            mark,       // PEEK: the block is bad from the factory
    // 64 words of a page to be programmed
    input  wire                             wi_valid,
    output logic                            wi_ready,
    input  wire  [511:0]                    wi_data,
    // 64 words of a page that was read
    output logic                            wo_valid,
    input  wire                             wo_ready,
    output logic [511:0]                    wo_data,
    output logic                            wo_lost,    // not correctable
    output logic                            wo_erased,
    output logic                            calm,       // all planes of the channel are idle

    output logic                            lp_req,
    output logic [PL_LG-1:0]                lp_plane,
    input  wire                             lp_gnt,
    // hbf_boot_dat
    output logic                            bl_v,
    output bl_op_t                          bl_op,
    output logic [PC_W-1:0]                 bl_d,
    input  wire                             bu_ack,
    input  wire  [1:0]                      bu_left,
    input  wire                             bu_v,
    input  wire  [PC_W-1:0]                 bu_d,
    input  wire  [1:0]                      bu_idle,
    input  wire  [1:0]                      bu_data,
    input  wire  [1:0]                      bu_fail,
    input  wire  [1:0]                      bu_rdy,
    input  wire                             bu_calm
);
    localparam int LIM_W = $clog2(LIMIT + 1);
    localparam int GAP_N = 8;                   // cycles from the last data to the program: it may overtake them on the way
    localparam int WAY_N = 63;                  // more than a message and its answer are on the way
    localparam int RST_N = 200;                 // after a RESET nr_ready has gone low by then, if it ever does
    localparam int SUM_N = 8;                   // steps in which the cells of a mark are counted, 8 cells of each word
    localparam int ONES  = 16;                  // a mark is 1,024 zeros; so many of the 128 cells looked at may be wrong

    typedef enum logic [4:0] {
        I_REST, I_LOOK, I_LEND, I_FREE, I_FILL, I_CODE, I_SEND, I_BEAT, I_GAP, I_CMD, I_END, I_LATE,        // command
        I_PAGE, I_ASK, I_ANS, I_PULL, I_GET, I_SUM, I_DEC, I_OUT        // data to us
    } st_t;
    st_t                st;
    logic               ack, p_v;               // bu_*, one cycle later
    logic [PC_W-1:0]    p_d;
    logic [1:0]         left, s_idle, s_data, s_fail, s_rdy;
    logic [1:0]         low, fin;               // plane (dies) seen busy, and ready again after that
    logic [LIM_W-1:0]   wait_n;
    logic               over;                   // a wait has lasted too long
    logic [5:0]         wn;                     // word that comes next, in or out
    logic [5:0]         gap;
    logic [2:0]         pc;                     // piece of a word
    logic [6:0]         ones;
    logic [CW_W-1:0]    sh;                     // cells of a word: they leave at the bottom and come in at the top
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {ack, p_v} <= '0;
        else        {ack, p_v} <= {bu_ack, bu_v};
    always_ff @(posedge clk)
        {p_d, left, s_idle, s_data, s_fail, s_rdy, calm} <= {bu_d, bu_left, bu_idle, bu_data, bu_fail, bu_rdy, bu_calm};

    // ------------------------------------------------------------ coders
    logic               e_v, e_o, d_v, d_o, d_lost, d_erased;
    logic [511:0]       e_d, d_d;
    logic [CW_W-1:0]    e_c;
    assign wi_ready = st == I_FILL;
    assign d_v      = st == I_DEC;
    bch_enc #(.TAG_W(1)) u_enc (
        .clk, .rst_n, .i_valid(e_v), .i_tag(1'b0), .i_data(e_d), .o_valid(e_o), .o_tag(), .o_code(e_c));
    bch_dec_seq #(.TAG_W(1)) u_dec (
        .clk, .rst_n, .i_valid(d_v), .i_tag(1'b0), .i_code(sh),
        .o_valid(d_o), .o_tag(), .o_data(d_d), .o_ncorr(), .o_uecc(d_lost), .o_erased(d_erased));

    wire [511:0]        pat = pattern({10'(page), wn});
    always_ff @(posedge clk) begin
        if (st == I_FILL)               e_d <= wi_data ^ pat;
        if (e_o)                        sh <= e_c;
        else if (st == I_SEND || p_v)   sh <= {p_d, sh[CW_W-1:PC_W]};
        if (st == I_OUT && d_o) begin
            wo_data   <= d_d ^ pat;
            wo_lost   <= d_lost;
            wo_erased <= d_erased;
        end
    end

    // ------------------------------------------------------------ a factory mark: cells of both words that are 1
    logic [7:0]         some;
    logic [3:0]         some_n;
    always_comb begin
        some   = sh[8*pc +: 8];
        some_n = '0;
        for (int i = 0; i < 8; i++) some_n += 4'(some[i]);
    end

    // ------------------------------------------------------------ messages
    bl_msg_t            msg;
    logic [2:0]         cmd;
    logic               say;                    // a message goes out
    always_comb begin
        cmd = op == IO_RESET ? OP_RESET : op == IO_ERASE ? OP_ERASE : op == IO_PROG ? OP_PROG : OP_SENSE;
        msg = '{side: side, pair: 7'(pair), op: cmd, lvl: lvl, blk: blk, page: 10'(page), free: op == IO_PEEK || wn[5:1] == '1,
                beat: wn[5:1], word: wn[0]};
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) bl_v <= 1'b0;
        else        bl_v <= say || st == I_SEND;
    always_ff @(posedge clk) begin
        bl_d  <= st == I_SEND ? sh[PC_W-1:0] : PC_W'(msg);
        bl_op <= st == I_SEND ? (pc == '1 && !wn[0] ? BL_LAST : BL_PUT)     // wn is one ahead: the second word is even
               : st == I_CMD  ? BL_CMD : st == I_ASK ? BL_ASK : st == I_PULL ? BL_GET : BL_LOOK;
    end

    // ------------------------------------------------------------ sequence
    logic [1:0]     up, fin_n;
    assign up    = op == IO_RESET ? s_rdy : s_idle;
    assign fin_n = fin | (low & up);

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st       <= I_REST;
            say      <= 1'b0;
            low      <= '0;
            fin      <= '0;
            e_v      <= 1'b0;
            wo_valid <= 1'b0;
            done     <= 1'b0;
            fail     <= '0;
            late     <= '0;
            denied   <= 1'b0;
            gap      <= '0;
            wait_n   <= '0;
            over     <= 1'b0;
            lp_req   <= 1'b0;
        end else begin
            done     <= 1'b0;
            say      <= 1'b0;
            e_v      <= wi_valid && wi_ready;
            wait_n   <= wait_n + 1'b1;
            over     <= wait_n == (op == IO_SENSE || op == IO_PEEK ? LIM_W'(LIMIT / 8 - 1) : LIM_W'(LIMIT - 1));
            gap      <= gap + 1'b1;
            unique case (st)
                I_REST: begin
                    if (go) begin
                        fail   <= '0;
                        late   <= '0;
                        denied <= 1'b0;
                        low    <= '0;
                        fin    <= ~side;
                        say    <= 1'b1;
                        st     <= I_LOOK;
                    end
                    gap <= '0;
                end
                I_LOOK: begin                   // again if nobody answers: the other side may have come out of its reset later
                    wait_n <= '0;
                    over   <= 1'b0;
                    say    <= gap == 6'(WAY_N);
                    if (ack) begin
                        gap <= '0;
                        st  <= lend ? I_LEND : op == IO_PEEK ? I_PAGE : I_FREE;
                    end
                end
                // ------------------------------------ commands
                I_LEND: begin
                    // the answer to an older request is over, and the write path had time to take that plane back
                    if (lp_gnt) gap <= '0;
                    if (gap[3:0] == '1 && wait_n[LIM_W-1:REST_LG] != '0) lp_req <= 1'b1;
                    if (lp_req && lp_gnt) begin
                        wait_n <= '0;
                        st     <= I_FREE;
                    end else if (over) begin    // not the fault of the plane
                        denied <= 1'b1;
                        done   <= 1'b1;
                        st     <= I_REST;
                    end
                end
                I_FREE: if (op == IO_RESET ? s_rdy == 2'b11 || over : ((s_idle & ~s_data) | ~side) == 2'b11) begin
                        wait_n <= '0;
                        if (op == IO_PROG) st <= I_FILL;
                        else begin
                            st  <= I_CMD;
                            say <= 1'b1;
                        end
                    end else if (over) begin
                        late <= side & ~(s_idle & ~s_data);
                        fail <= side & ~(s_idle & ~s_data);
                        done <= 1'b1;
                        st   <= I_REST;
                    end
                I_FILL: if (wi_valid) st <= I_CODE;
                I_CODE: if (e_o)      st <= I_SEND;
                I_SEND: if (pc == '1) st <= wn[0] ? I_FILL : I_BEAT;
                I_BEAT: begin                   // two words have gone to the core dies
                    gap <= '0;
                    if (ack) st <= wn == '0 ? I_GAP : I_FILL;
                end
                I_GAP: begin
                    wait_n <= '0;
                    if (gap == 6'(GAP_N)) begin
                        st  <= I_CMD;
                        say <= 1'b1;
                    end
                end
                I_CMD: begin
                    if (op != IO_RESET) low <= low | ~s_idle;
                    if (ack) begin
                        wait_n <= '0;
                        if (op == IO_SENSE) begin
                            done <= 1'b1;
                            st   <= I_REST;
                        end else st <= op == IO_READ ? I_PAGE : I_END;
                    end else if (over) begin    // nobody takes commands any more
                        late <= left;
                        fail <= left;
                        gap  <= '0;
                        say  <= 1'b1;
                        st   <= I_LATE;
                    end
                end
                I_END: begin                    // busy first, then ready; np_fail comes together with np_idle
                    low <= low | ~up;
                    if (op == IO_RESET && wait_n == LIM_W'(RST_N)) low <= '1;
                    fin <= fin_n;
                    for (int c = 0; c < 2; c++)
                        if (!fin[c] && fin_n[c] && op != IO_RESET) fail[c] <= s_fail[c];
                    if (over) begin
                        late <= ~fin_n;
                        fail <= fail | ~fin_n;
                    end
                    if (fin_n == '1 || over) begin
                        done <= 1'b1;
                        st   <= I_REST;
                    end
                end
                I_LATE: if (gap == 6'(WAY_N)) begin                         // forget it over there too. An answer that was on its
                    done <= 1'b1;                                           // way after all must not be taken for the next one
                    st   <= I_REST;
                end
                // ------------------------------------ data
                I_PAGE: if ((s_data & side) != '0) begin
                        st  <= I_ASK;
                        say <= 1'b1;
                    end else if (over) begin
                        late <= side;
                        fail <= side;
                        done <= 1'b1;
                        st   <= I_REST;
                    end
                I_ASK: begin
                    wait_n <= '0;
                    st     <= I_ANS;
                end
                I_ANS: if (ack) begin
                        st  <= I_PULL;
                        say <= 1'b1;
                    end else if (over) begin
                        late <= side;
                        fail <= side;
                        gap  <= '0;
                        say  <= 1'b1;
                        st   <= I_LATE;
                    end
                I_PULL: st <= I_GET;
                I_GET:  if (p_v && pc == '1) st <= op == IO_PEEK ? I_SUM : I_DEC;
                I_SUM:  if (pc == 3'(SUM_N - 1)) begin
                    say  <= !wn[0];
                    done <= wn[0];
                    st   <= wn[0] ? I_REST : I_PULL;
                end
                I_DEC: st <= I_OUT;
                I_OUT: begin
                    wait_n <= '0;
                    if (d_o) wo_valid <= 1'b1;
                    if (wo_valid && wo_ready) begin
                        wo_valid <= 1'b0;
                        say      <= wn != '1;
                        st       <= !wn[0] ? I_PULL : wn != '1 ? I_ASK : I_REST;
                        done     <= wn == '1;
                    end
                end
                default: st <= I_REST;
            endcase
            if (done) lp_req <= 1'b0;
        end
    assign lp_plane = {pair, side[1]};

    always_ff @(posedge clk) begin
        if (st == I_REST)                                                                                   wn <= '0;
        else if ((wi_valid && wi_ready) || (wo_valid && wo_ready) || (st == I_SUM && pc == 3'(SUM_N - 1)))  wn <= wn + 1'b1;
        pc <= st == I_SEND || st == I_SUM || (st == I_GET && p_v) ? pc + 1'b1 : st == I_GET ? pc : '0;
        if (st == I_REST)     ones <= '0;
        else if (st == I_SUM) ones <= ones + 7'(some_n);
        mark <= 32'(ones) + 32'(some_n) <= ONES;
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_side: assert property (@(posedge clk) disable iff (!rst_n) go || st != I_REST |-> side != '0)
        else $error("an operation without a plane: nobody would answer");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
