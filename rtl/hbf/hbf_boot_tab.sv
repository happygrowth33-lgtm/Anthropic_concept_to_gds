// hbf_boot_tab: everything hbf_boot does with the tables of hbf_blk.
//
//   SAVE  all entries in a row, 12 per word, zeros after the last one; check sum on the way. The entries of the
//         table blocks as BUMP would write them: hbf_blk takes no writes while the channel runs
//   LOAD  words back into entries. `page_go` before a page is read, `page_again` before it is read once more
//   FIX   plane by plane:
//           0  read the phy_t: which blocks are good?
//           1  read the map_t: which of them are in use?
//           2  write the map_t: every block of the host is blank and has a good physical block of its own. One that
//              pointed to a bad block, to none, or to one that another entry has already gets the next free one
//           3  write the phy_t: in use, free, bad, table block
//         If the contents of the blocks are good (FIX_KEEP) nothing is written, `walk` of hbf_blk repairs what a reset
//         has cut short. Entries that cannot be are counted: a block that does not exist or that is there twice (a cut
//         swap leaves one), a table block that is none. Many of them in a plane: the RAM has lost its contents (`broken`)
//   PUT   state of one block, all counts 0
//   BUMP  the entries of the 2**TP_LG table blocks: state, and `more` erase cycles
//
// `go` is taken while `busy` is 0: SAVE rests while a word waits, LOAD while it waits for one.
`default_nettype none
module hbf_boot_tab
    import hbf_mgt_pkg::*, hbf_boot_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int LB_W   = 6,
    parameter int SPARES = 4,
    parameter int TP_LG  = 3
) (
    input  wire                             clk,
    input  wire                             rst_n,

    input  wire                             go,
    input  wire  tb_op_t                    op,
    output logic                            busy,
    input  wire  fix_t                      fix,        // FIX: what is known about the contents
    output logic                            broken,     // FIX: more impossible entries in a plane than a reset can leave
    input  wire  [LB_W:0]                   p_blk,      // PUT
    input  wire  [PL_LG-1:0]                p_plane,
    input  wire                             p_bad,
    input  wire  [(1<<TP_LG)-1:0]           t_bad,      // table blocks that are bad
    input  wire  [(1<<TP_LG)-1:0][MORE_W-1:0] more,     // erases of them that hbf_blk does not know of
    output logic                            f_bad_v,    // FIX: the table block of plane f_plane is bad (or not)
    output logic [PL_LG-1:0]                f_plane,
    output logic                            f_bad,

    output logic [31:0]                     crc,        // of the entries so far
    output logic                            so_valid,   // SAVE
    input  wire                             so_ready,
    output logic [511:0]                    so_data,
    input  wire                             li_valid,   // LOAD
    output logic                            li_ready,
    input  wire  [511:0]                    li_data,
    input  wire                             page_go,
    input  wire                             page_again,

    output logic                            tb_valid,
    input  wire                             tb_ready,
    output logic                            tb_we,
    output logic                            tb_sel,
    output logic [LB_W+PL_LG:0]             tb_addr,
    output logic [39:0]                     tb_wdata,
    input  wire                             tb_rvalid,
    input  wire  [39:0]                     tb_rdata
);
    localparam int H    = 1 << LB_W;            // blocks of a plane that the host sees
    localparam int T    = H + SPARES;           // the table block
    localparam int B_W  = LB_W + 1;
    localparam int NT   = 1 << TP_LG;
    localparam int MANY = 2;                    // impossible entries in a plane that need not mean anything
    localparam logic [PB_W-1:0] NONE = '1;      // hbf_blk: a block of the host that waits for a physical one

    typedef enum logic [3:0] {
        T_REST,
        T_PACK, T_FULL,                         // SAVE
        T_WORD, T_SPLIT,                        // LOAD
        T_ASK, T_ANS, T_LOOK, T_REF, T_SEEK, T_WR, T_NEXT,      // FIX, BUMP, PUT: entry by entry
        T_LAST                                  // until the last write is taken
    } st_t;
    typedef struct packed {                     // where we are in the row of entries
        logic               over;               // behind the last one
        logic               sel;
        logic [B_W-1:0]     blk;
        logic [PL_LG-1:0]   pl;
    } at_t;

    st_t                st;
    at_t                at, at_page;
    at_t                at_in;                  // SAVE: the entry that comes in
    logic [31:0]        crc_page;
    logic [3:0]         asked, got;             // entries of this word
    logic [ENT_W*ENT_N-1:0] sh;                 // the word, next entry at the bottom
    logic               rv;                     // an answer of the RAM, registered
    logic [ENT_W-1:0]   rd;
    tb_op_t             job;                    // entry by entry: FIX, PUT or BUMP
    logic [1:0]         ph;                     // FIX: the four passes
    logic [T:0]         good, used;
    logic [H-1:0]       need;                   // shifted along with the passes over the map
    logic [B_W-1:0]     free_p;                 // no free good block below this one
    logic               have;
    logic [1:0]         n_broken;
    logic               p_in, p_free, p_good, p_none;
    map_t               m;
    phy_t               y;
    logic [B_W-1:0]     m_phys;                 // as index, right only if it is inside the plane
    assign m = rd[$bits(map_t)-1:0];
    assign y = rd;
    assign m_phys = m.phys[B_W-1:0];

    function automatic at_t next_at(input at_t x);
        next_at    = x;
        next_at.pl = x.pl + 1'b1;
        if (x.pl == '1) begin
            next_at.blk = x.blk + 1'b1;
            if (x.blk == (x.sel ? B_W'(T) : B_W'(H - 1))) begin
                next_at.blk  = '0;
                next_at.sel  = 1'b1;
                next_at.over = x.sel;
            end
        end
    endfunction

    // the entry of table block j with the erases that hbf_blk does not know of yet
    function automatic phy_t table_block(input phy_t x, input logic [TP_LG-1:0] j);
        logic [PEC_W:0] n;
        n                 = {1'b0, x.pec} + (PEC_W+1)'(more[j]);
        table_block       = '0;
        table_block.state = t_bad[j] ? PB_BAD : PB_TABLE;
        table_block.pec   = t_bad[j] ? x.pec : n[PEC_W] ? '1 : n[PEC_W-1:0];
    endfunction

    wire                free    = !tb_valid || tb_ready;        // the output register can take a new request
    wire                keep    = fix == FIX_KEEP;
    // a block that failed while it was written keeps its bad physical block until page 0 is written again: its
    // pages can still be read. That is over when the contents are given up
    wire                sound   = keep ? p_in && p_free || p_none : p_in && p_free && p_good;
    wire                last_blk = at.blk == (ph[0] ^ ph[1] ? B_W'(H - 1) : B_W'(T));
    wire                odd_phy = (y.state == PB_TABLE) != (at.blk == B_W'(T)) && !(at.blk == B_W'(T) && y.state == PB_BAD);
    wire                refs    = st == T_REF && !m.retired && sound;
    wire                takes   = st == T_SEEK && free_p != B_W'(T) && good[free_p] && !used[free_p];

    // the entries as FIX, PUT and BUMP write them
    map_t               m_new;
    phy_t               y_new;
    always_comb begin
        m_new         = '0;
        m_new.blank   = 1'b1;
        m_new.retired = need[0] ? !have : m.retired;
        m_new.phys    = !need[0] ? m.phys : have ? PB_W'(free_p) : '0;
        y_new = y;
        unique case (job)
            TB_PUT: begin
                y_new       = '0;
                y_new.state = p_bad ? PB_BAD : PB_FREE;
            end
            TB_BUMP: y_new = table_block(y, at.pl[TP_LG-1:0]);
            default:
                y_new.state = !good[at.blk] ? PB_BAD : at.blk == B_W'(T) ? PB_TABLE : used[at.blk] ? PB_USED : PB_FREE;
        endcase
    end

    wire  [ENT_W-1:0]   ent     = at_in.sel && at_in.blk == B_W'(T) && at_in.pl < PL_LG'(NT) ? table_block(y, at_in.pl[TP_LG-1:0]) : rd;

    assign busy     = !(st inside {T_REST, T_FULL, T_WORD});
    assign so_valid = st == T_FULL;
    assign so_data  = {32'd0, sh};
    assign li_ready = st == T_WORD;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st       <= T_REST;
            tb_valid <= 1'b0;
            rv       <= 1'b0;
            broken   <= 1'b0;
            f_bad_v  <= 1'b0;
        end else begin
            rv      <= tb_rvalid;
            f_bad_v <= 1'b0;
            if (tb_ready) tb_valid <= 1'b0;
            unique case (st)
                T_PACK: begin
                    if (free && asked != 4'(ENT_N) && !at.over) tb_valid <= 1'b1;
                    if (got == 4'(ENT_N)) st <= T_FULL;
                end
                T_FULL:  if (so_ready) st <= T_PACK;
                T_WORD:  if (li_valid) st <= T_SPLIT;
                T_SPLIT: if (free) begin
                    if (at.over || got == 4'(ENT_N)) st <= T_WORD;
                    else tb_valid <= 1'b1;
                end
                T_ASK: if (free) begin
                    tb_valid <= 1'b1;
                    st       <= T_ANS;
                end
                T_ANS: if (rv) st <= T_LOOK;
                T_LOOK: unique case (job == TB_BUMP ? 2'd3 : ph)
                    2'd0:    st <= T_NEXT;
                    2'd1:    st <= T_REF;
                    2'd2:    st <= need[0] ? T_SEEK : T_WR;
                    default: st <= T_WR;
                endcase
                T_REF: st <= T_NEXT;
                T_SEEK: if (free_p == B_W'(T) || takes) st <= T_WR;
                T_WR: if (free) begin
                    tb_valid <= 1'b1;
                    st       <= T_NEXT;
                end
                T_NEXT: begin
                    st <= T_ASK;
                    unique case (job)
                        TB_PUT:  st <= T_LAST;
                        TB_BUMP: if (at.pl == PL_LG'(NT - 1)) st <= T_LAST;
                        default: begin
                            f_bad_v <= ph == 2'd0 && last_blk;
                            if (n_broken > 2'(MANY)) broken <= 1'b1;
                            if (ph == (keep ? 2'd1 : 2'd3) && last_blk && at.pl == '1) st <= T_LAST;
                        end
                    endcase
                end
                T_LAST: if (free) st <= T_REST;
                default: ;                      // T_REST
            endcase
            if (go) begin
                broken <= 1'b0;
                unique case (op)
                    TB_SAVE: st <= T_PACK;
                    TB_LOAD: st <= T_WORD;
                    TB_PUT:  st <= T_WR;
                    default: st <= T_ASK;
                endcase
            end
        end

    always_ff @(posedge clk) begin
        if (tb_rvalid) rd <= tb_rdata;
        f_plane <= at.pl;
        f_bad   <= !good[T];
        unique case (st)
            // -------------------- SAVE: ask as fast as the RAM takes it, answers come in order
            T_PACK: begin
                if (free && asked != 4'(ENT_N) && !at.over) begin
                    tb_we   <= 1'b0;
                    tb_sel  <= at.sel;
                    tb_addr <= {at.blk, at.pl};
                    at      <= next_at(at);
                    asked   <= asked + 1'b1;
                end
                if (rv || (at.over && got == asked && got != 4'(ENT_N))) begin
                    sh  <= {rv ? ent : '0, sh[ENT_W*ENT_N-1:ENT_W]};
                    got <= got + 1'b1;
                end
                if (at.over && got == asked && got != 4'(ENT_N)) asked <= asked + 1'b1;
                if (rv) begin
                    crc   <= crc_next(crc, ent);
                    at_in <= next_at(at_in);
                end
            end
            T_FULL: {asked, got} <= '0;
            // -------------------- LOAD
            T_WORD: begin
                sh  <= li_data[ENT_W*ENT_N-1:0];
                got <= '0;
            end
            T_SPLIT: if (free && !at.over && got != 4'(ENT_N)) begin
                tb_we    <= 1'b1;
                tb_sel   <= at.sel;
                tb_addr  <= {at.blk, at.pl};
                tb_wdata <= sh[ENT_W-1:0];
                sh       <= {ENT_W'(0), sh[ENT_W*ENT_N-1:ENT_W]};
                crc      <= crc_next(crc, sh[ENT_W-1:0]);
                got      <= got + 1'b1;
                at       <= next_at(at);
            end
            // -------------------- entry by entry
            T_ASK: if (free) begin
                tb_we   <= 1'b0;
                tb_sel  <= job == TB_BUMP || ph == 2'd0 || ph == 2'd3;
                tb_addr <= {at.blk, at.pl};
            end
            T_LOOK: begin
                if (ph == 2'd0) good <= {y.state != PB_BAD, good[T:1]};
                if (ph == 2'd0 && job == TB_FIX && odd_phy && n_broken != '1) n_broken <= n_broken + 1'b1;
                p_in   <= m.phys < PB_W'(T);
                p_good <= good[m_phys];
                p_free <= !used[m_phys];
                p_none <= m.phys == NONE && m.blank;
                have   <= 1'b0;
            end
            T_REF: begin
                if (refs && !p_none) used[m_phys] <= 1'b1;
                need <= {!m.retired && !sound, need[H-1:1]};
                if (!m.retired && !sound && n_broken != '1) n_broken <= n_broken + 1'b1;
            end
            T_SEEK: if (takes) begin
                have         <= 1'b1;
                used[free_p] <= 1'b1;
            end else if (free_p != B_W'(T)) free_p <= free_p + 1'b1;
            T_WR: if (free) begin
                tb_we    <= 1'b1;
                tb_sel   <= job != TB_FIX || ph == 2'd3;
                tb_addr  <= job == TB_PUT ? {p_blk, p_plane} : {at.blk, at.pl};
                tb_wdata <= job == TB_FIX && ph == 2'd2 ? ENT_W'(m_new) : y_new;
            end
            T_NEXT: if (job == TB_BUMP) at.pl <= at.pl + 1'b1;
            else if (job == TB_FIX) begin
                if (ph == 2'd2) need <= {1'b0, need[H-1:1]};
                at.blk <= last_blk ? '0 : at.blk + 1'b1;
                if (last_blk) begin
                    ph <= ph == 2'd0 && fix == FIX_NEW ? 2'd2 : ph == 2'd1 && keep ? 2'd0 : ph + 1'b1;
                    if (ph == 2'd0) begin
                        used     <= '0;
                        need     <= '1;
                        free_p   <= '0;
                    end
                    if (ph == (keep ? 2'd1 : 2'd3)) begin
                        at.pl    <= at.pl + 1'b1;
                        n_broken <= '0;
                    end
                end
            end
            default: ;
        endcase
        if (page_go) begin
            at_page  <= at;
            crc_page <= crc;
        end
        if (page_again) begin
            at  <= at_page;
            crc <= crc_page;
        end
        if (go) begin
            job          <= op;
            ph           <= '0;
            at           <= '0;
            at_in        <= '0;
            n_broken     <= '0;
            if (op == TB_BUMP) at.blk <= B_W'(T);
            crc          <= '1;
            {asked, got} <= '0;
        end
    end
endmodule
`default_nettype wire
