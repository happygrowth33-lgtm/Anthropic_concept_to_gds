// hbf_boot_io: what hbf_boot does with the core dies, one operation at a time, with the error-correcting code.
//
//   words -> pattern -> bch_enc -> |            | -> bi_* (both planes of a pair)
//                                  | two words  |
//   words <- pattern <- bch_dec <- |            | <- nq_*
//
// `go` starts an operation; the operands stand still until `done`. No operation can hang: a core die that does not
// answer for LIMIT cycles ends it with `late` for its side.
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

    output logic                            lp_req,
    output logic [PL_LG-1:0]                lp_plane,
    input  wire                             lp_gnt,
    // core dies, as at hbf_boot
    output logic [1:0]                      bc_valid,
    input  wire  [1:0]                      bc_ready,
    output logic [1:0][2:0]                 bc_op,
    output logic [1:0][PL_LG-1:0]           bc_plane,
    output logic [1:0][PB_W+BLK_LG-1:0]     bc_row,
    output logic [1:0][2:0]                 bc_lvl,
    output logic [1:0]                      bd_valid,
    output logic [1:0][PL_LG-1:0]           bd_plane,
    output logic [1:0][4:0]                 bd_beat,
    output logic [1:0]                      bd_free,
    input  wire  [1:0]                      nq_valid,
    input  wire  [1:0][2*CW_W-1:0]          nq_data,
    output logic [1:0]                      bi_valid,
    input  wire  [1:0]                      bi_ready,
    output logic [1:0][PL_LG-1:0]           bi_plane,
    output logic [1:0][4:0]                 bi_beat,
    output logic [1:0][2*CW_W-1:0]          bi_data,
    input  wire  [(1<<PL_LG)-1:0]           np_idle,
    input  wire  [(1<<PL_LG)-1:0]           np_data,
    input  wire  [(1<<PL_LG)-1:0]           np_fail,
    input  wire  [1:0]                      nr_ready
);
    localparam int LIM_W = $clog2(LIMIT + 1);
    localparam int GAP_N = 8;                   // cycles from the last data to the program: it may overtake them on the way
    localparam int RST_N = 200;                 // after a RESET nr_ready has gone low by then, if it ever does
    localparam int SUM_N = 8;                   // steps in which the cells of a mark are counted, 16 cells each
    localparam int ONES  = 16;                  // a mark is 1,024 zeros; so many of the 128 cells looked at may be wrong

    typedef enum logic [3:0] {
        I_REST, I_LEND, I_FREE, I_FILL, I_GAP, I_CMD, I_END,        // command
        I_PAGE, I_ASK, I_ANS, I_SUM, I_DEC, I_OUT           // data to us
    } st_t;
    st_t                st;
    logic [1:0]         pend;                   // commands not taken yet
    logic [1:0]         low, fin;               // plane (dies) seen busy, and ready again after that
    logic [1:0]         s_idle, s_data, s_fail, s_rdy;
    logic [LIM_W-1:0]   wait_n;
    logic               over;                   // a wait has lasted too long
    logic [5:0]         wn;                     // word that comes next, in or out
    logic [4:0]         bn;                     // beat (two words) for the I/O latches
    logic [3:0]         gap;
    logic [2:0]         sn;
    logic [6:0]         ones;
    logic [2*CW_W-1:0]  two;                    // two words of cells, the lower one first
    logic               hold;                   // `two` is full or about to be: no more words
    logic               sent;                   // its last side has just been taken
    wire                ch = side[1];           // READ, PEEK

    // ------------------------------------------------------------ coders
    logic               e_v, e_o, d_v, d_o, d_lost, d_erased;
    logic [511:0]       e_d, d_d;
    logic [CW_W-1:0]    e_c;
    assign wi_ready = st == I_FILL && !hold;
    assign sent     = bi_valid != '0 && (bi_valid & ~bi_ready) == '0;
    bch_enc #(.TAG_W(1)) u_enc (
        .clk, .rst_n, .i_valid(e_v), .i_tag(1'b0), .i_data(e_d), .o_valid(e_o), .o_tag(), .o_code(e_c));
    bch_dec #(.TAG_W(1)) u_dec (
        .clk, .rst_n, .i_valid(d_v), .i_tag(1'b0), .i_code(two[CW_W-1:0]),
        .o_valid(d_o), .o_tag(), .o_data(d_d), .o_ncorr(), .o_uecc(d_lost), .o_erased(d_erased));
    assign d_v = st == I_DEC;

    wire [511:0]        pat = pattern({10'(page), wn});
    always_ff @(posedge clk) begin
        e_d <= wi_data ^ pat;
        if (e_o)                     two <= {e_c, two[2*CW_W-1:CW_W]};
        else if (st == I_ANS)        two <= nq_data[ch];
        else if (st == I_DEC)        two <= {two[CW_W-1:0], two[2*CW_W-1:CW_W]};
        if (st == I_OUT && d_o) begin
            wo_data   <= d_d ^ pat;
            wo_lost   <= d_lost;
            wo_erased <= d_erased;
        end
    end

    // ------------------------------------------------------------ a factory mark: cells of both words that are 1
    logic [15:0]        look;
    logic [4:0]         look_n;
    always_comb begin
        look   = {two[CW_W + 8*sn +: 8], two[8*sn +: 8]};
        look_n = '0;
        for (int i = 0; i < 16; i++) look_n += 5'(look[i]);
    end

    // ------------------------------------------------------------ sequence
    logic [1:0]     up, fin_n;
    logic           second;                     // e_o: second word of a beat
    assign up    = op == IO_RESET ? s_rdy : s_idle;
    assign fin_n = fin | (low & up);

    always_ff @(posedge clk) begin              // one of all planes: a cycle of its own
        for (int c = 0; c < 2; c++) begin
            s_idle[c] <= np_idle[{pair, 1'(c)}];
            s_data[c] <= np_data[{pair, 1'(c)}];
            s_fail[c] <= np_fail[{pair, 1'(c)}];
        end
        s_rdy <= nr_ready;
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st       <= I_REST;
            pend     <= '0;
            low      <= '0;
            fin      <= '0;
            bc_valid <= '0;
            bd_valid <= '0;
            bi_valid <= '0;
            e_v      <= 1'b0;
            second   <= 1'b0;
            wo_valid <= 1'b0;
            done     <= 1'b0;
            fail     <= '0;
            late     <= '0;
            denied   <= 1'b0;
            wait_n   <= '0;
            over     <= 1'b0;
            hold     <= 1'b0;
            lp_req   <= 1'b0;
        end else begin
            done     <= 1'b0;
            bd_valid <= '0;
            bi_valid <= bi_valid & ~bi_ready;
            e_v      <= wi_valid && wi_ready;
            if (wi_valid && wi_ready && wn[0]) hold <= 1'b1;
            else if (sent)                     hold <= 1'b0;
            wait_n   <= wait_n + 1'b1;
            over     <= wait_n == LIM_W'(LIMIT - 1);
            if (e_o) begin
                second <= !second;
                if (second) bi_valid <= side;
            end
            unique case (st)
                I_REST: begin
                    wait_n <= '0;
                    over   <= 1'b0;
                    if (go) begin
                        fail   <= '0;
                        late   <= '0;
                        denied <= 1'b0;
                        low    <= '0;
                        fin    <= ~side;
                        second <= 1'b0;
                        gap    <= '0;
                        st     <= lend ? I_LEND : op == IO_PEEK ? I_PAGE : I_FREE;
                    end
                end
                // ------------------------------------ commands
                I_LEND: begin
                    // the answer to an older request is over, and the write path had time to take that plane back
                    gap <= lp_gnt ? '0 : gap + 1'b1;
                    if (gap == '1 && wait_n[LIM_W-1:REST_LG] != '0) lp_req <= 1'b1;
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
                            st       <= I_CMD;
                            bc_valid <= side;
                        end
                    end else if (over) begin
                        late <= side & ~(s_idle & ~s_data);
                        fail <= side & ~(s_idle & ~s_data);
                        done <= 1'b1;
                        st   <= I_REST;
                    end
                I_FILL: begin
                    wait_n <= '0;
                    gap    <= '0;
                    if (sent && bn == '1) st <= I_GAP;
                end
                I_GAP: begin
                    wait_n <= '0;
                    gap    <= gap + 1'b1;
                    if (gap == 4'(GAP_N)) begin
                        st       <= I_CMD;
                        bc_valid <= side;
                    end
                end
                I_CMD: begin
                    bc_valid <= bc_valid & ~bc_ready;
                    if (op != IO_RESET) low <= low | ~s_idle;
                    if ((bc_valid & ~bc_ready) == '0) begin
                        wait_n <= '0;
                        if (op == IO_SENSE) begin
                            done <= 1'b1;
                            st   <= I_REST;
                        end else st <= op == IO_READ ? I_PAGE : I_END;
                    end else if (over) begin    // nobody takes commands any more
                        bc_valid <= '0;
                        late     <= bc_valid;
                        fail     <= bc_valid;
                        done     <= 1'b1;
                        st       <= I_REST;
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
                // ------------------------------------ data
                I_PAGE: if ((s_data & side) != '0) st <= I_ASK;
                    else if (over) begin
                        late <= side;
                        fail <= side;
                        done <= 1'b1;
                        st   <= I_REST;
                    end
                I_ASK: begin
                    bd_valid <= side;
                    wait_n   <= '0;
                    st       <= I_ANS;
                end
                I_ANS: if ((nq_valid & side) != '0) st <= op == IO_PEEK ? I_SUM : I_DEC;
                    else if (over) begin
                        late <= side;
                        fail <= side;
                        done <= 1'b1;
                        st   <= I_REST;
                    end
                I_SUM: if (sn == 3'(SUM_N - 1)) begin
                    done <= 1'b1;
                    st   <= I_REST;
                end
                I_DEC: st <= I_OUT;
                I_OUT: begin
                    wait_n <= '0;
                    if (d_o) wo_valid <= 1'b1;
                    if (wo_valid && wo_ready) begin
                        wo_valid <= 1'b0;
                        st       <= !wn[0] ? I_DEC : wn != '1 ? I_ASK : I_REST;
                        done     <= wn == '1;
                    end
                end
                default: st <= I_REST;
            endcase
            if (done) lp_req <= 1'b0;
        end
    assign lp_plane = {pair, side[1]};

    always_ff @(posedge clk) begin
        if (st == I_REST)                                                    wn <= '0;
        else if ((wi_valid && wi_ready) || (wo_valid && wo_ready))           wn <= wn + 1'b1;
        if (st == I_REST)                                                    bn <= '0;
        else if (sent)                                                       bn <= bn + 1'b1;
        sn <= st == I_SUM ? sn + 1'b1 : '0;
        if (st == I_ANS)      ones <= '0;
        else if (st == I_SUM) ones <= ones + 7'(look_n);
        mark <= 32'(ones) + 32'(look_n) <= ONES;
        for (int c = 0; c < 2; c++) begin
            if (st == I_REST || st == I_FREE || st == I_GAP) begin
                bc_op[c]    <= op == IO_RESET ? OP_RESET : op == IO_ERASE ? OP_ERASE : op == IO_PROG ? OP_PROG : OP_SENSE;
                bc_plane[c] <= {pair, 1'(c)};
                bc_row[c]   <= {blk, page};
                bc_lvl[c]   <= lvl;
            end
            bd_plane[c] <= {pair, 1'(c)};
            bd_beat[c]  <= wn[5:1];
            bd_free[c]  <= op == IO_PEEK || wn[5:1] == '1;
        end
    end
    for (genvar c = 0; c < 2; c++) begin : g_in
        assign bi_plane[c] = {pair, 1'(c)};
        assign bi_beat[c]  = bn;
        assign bi_data[c]  = two;
    end
endmodule
`default_nettype wire
