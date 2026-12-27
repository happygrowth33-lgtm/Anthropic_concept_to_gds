// nand_full: the core dies of one HBF host channel, behavioural, with everything the base die has
// to live with. One cycle is 1 ns. It takes the place of tb/hbf/nand_model.sv: with every input
// of the second group tied to 0 the pins behave as those of that model, cycle by cycle.
//
// 2**PL_LG planes on two channels, plane p on channel p[0]. Contract, seen from the base die:
//   nc_*   commands, valid/ready. SENSE reads a page into the plane's sense latch (tR); from there
//          it moves to the I/O latch as soon as that is free. PROG writes the I/O latch into the
//          array (tPROG), ERASE clears the block of nc_row (tERS), DROP frees the I/O latch.
//          RESET (plane ignored) stops all planes of its channel and empties their latches.
//   nr_*   nr_ready: low for tRST after power-up and after a RESET; only a RESET is allowed then.
//   np_*   state per plane: np_data = I/O latch holds a sensed page (low for at least one cycle
//          between two pages), np_idle = array idle and sense latch empty, np_fail = the last
//          PROG or ERASE failed.
//   nd_*   asks for 128 + 16 bytes of an I/O latch, nq_* brings them exactly TDL cycles later;
//          nd_free empties the latch after that.
//   ni_*   fills the I/O latch for a PROG.
// Every misuse ends the simulation (--assert).
//
// rst_n is the power of the dies: low = no power. A reset of the base die alone does not come here.
// The array keeps its contents without power. What a loss of power or a RESET cuts short:
//   program   the cells of the page have reached their state in proportion to the time that was
//             left to them: it reads as erased (but is not), as noise, or nearly right
//   erase     the same for all cells of the block; nothing may be programmed before a new erase
//   and such pages read a little different every time.
//
// Rows are {physical block, page of the block}; 2**PL_LG * NBLK blocks. Cells: 576 per 64-byte word,
// BCH code as in the notes of the decoder, encoded here from the definition. Erased cells read 1.
// A block that was never erased in the simulation holds
//   cfg_new = 0   a known pattern (of the page number {row, plane}), or the file +mem= (64-byte words); with SCR = 1
//                 scrambled before it was encoded, as the base die does it (hbf_scr): it is the host that sees the pattern
//   cfg_new = 1   nothing: erased, as delivered
// and if it is bad from the factory (cfg_fbad_pm, back door) the first 128 + 16 bytes of its page 0 read
// 0. Such a block must never be erased or programmed. +image=<file> has pages that are already in the
// array: lines of page, pair of words (both hexadecimal) and the 1152 cells.
// Array times: cfg_tr for a page; if cfg_tr_wl is not zero, cfg_tr_wl for another page of the
// word line that is open in the plane and cfg_tr_blk for another word line of the open block.
`default_nettype none
module nand_full
    import hbf_mgt_pkg::PB_W;
#(
    parameter int PL_LG    = 7,
    parameter int TDL      = 8,                 // cycles from nd_valid to nq_valid, 2 or more
    parameter int BLK_LG   = 10,                // pages of a plane per block
    parameter int WL_PAGES = 8,                 // pages per word line
    parameter int BLK_WLS  = (1 << BLK_LG) / WL_PAGES,  // word lines that open together
`ifdef CONNECTED
    parameter int STACK_ID = 0,
`endif
    parameter int MEM_LG   = 14,                // 64-byte words of the +mem= file
    parameter bit SCR      = 0,                 // 1: known pattern and +mem= lie scrambled in the array
    parameter int NBLK     = 1 << PB_W          // physical blocks of a plane
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire  [15:0]                 cfg_tr, cfg_tr_blk, cfg_tr_wl,
    input  wire  [31:0]                 cfg_tprog, cfg_ters,
    input  wire  [31:0]                 cfg_rber,       // raw errors per 2**32 cells, new ones in every read
    input  wire  [9:0]                  cfg_shift_pm,   // pages per 1000 whose read level has moved
    input  wire  [2:0]                  cfg_shift_max,  // to one of the levels 1..cfg_shift_max
    input  wire  [23:0]                 cfg_bad_page,   // never correctable (all ones: none)
    input  wire  [9:0]                  cfg_pfail_pm,   // PROG and ERASE per 1000 that fail
    input  wire  [9:0]                  cfg_stall_pm,   // cycles per 1000 with nc_ready low
    input  wire                         cfg_use_mem,

    // ---- new against nand_model, may all be tied to 0
    input  wire                         cfg_new,        // as delivered: erased, instead of the known pattern
    input  wire  [9:0]                  cfg_fbad_pm,    // blocks per 1000 that are bad from the factory
    input  wire  [31:0]                 cfg_trst_up,    // cycles from power-up to nr_ready
    input  wire  [31:0]                 cfg_trst,       // cycles from RESET to nr_ready
    // back door of the bench, one operation per cycle:
    //   0 look: cells without read errors on bk_q, next page of the block on bk_next (all ones: never touched), a cycle later
    //   1 write a pair of words, the page counts as programmed    2 factory mark on the block: bk_data[0]
    //   3 every program and erase of the block fails: bk_data[0]  4 page never correctable: bk_data[0]
    //   5 page readable at level bk_data[2:0] only, 0: at all     6 erase the block now
    //   7 block back to what it was before the simulation touched it
    input  wire                         bk_valid,
    input  wire  [2:0]                  bk_op,
    input  wire  [PB_W+BLK_LG+PL_LG-1:0] bk_page,
    input  wire  [4:0]                  bk_beat,
    input  wire  [1151:0]               bk_data,
    output logic [1151:0]               bk_q,
    output logic [15:0]                 bk_next,
    output logic [1:0]                  nr_ready,
    // ----

    input  wire  [1:0]                  nc_valid,
    output logic [1:0]                  nc_ready,
    input  wire  [1:0][2:0]             nc_op,
    input  wire  [1:0][PL_LG-1:0]       nc_plane,
    input  wire  [1:0][PB_W+BLK_LG-1:0] nc_row,
    input  wire  [1:0][2:0]             nc_lvl,
    output logic [(1<<PL_LG)-1:0]       np_data,
    output logic [(1<<PL_LG)-1:0]       np_idle,
    output logic [(1<<PL_LG)-1:0]       np_fail,

    input  wire  [1:0]                  nd_valid,
    input  wire  [1:0][PL_LG-1:0]       nd_plane,
    input  wire  [1:0][4:0]             nd_beat,
    input  wire  [1:0]                  nd_free,
    output logic [1:0]                  nq_valid,
    output logic [1:0][1151:0]          nq_data,
    input  wire  [1:0]                  ni_valid,
    input  wire  [1:0][PL_LG-1:0]       ni_plane,
    input  wire  [1:0][4:0]             ni_beat,
    input  wire  [1:0][1151:0]          ni_data,

    output logic [31:0]                 senses,
    output logic [31:0]                 opens,          // senses that took cfg_tr
    output logic [47:0]                 sense_ns        // plane time spent sensing
);
    localparam int NP    = 1 << PL_LG;
    localparam int PG_W  = PB_W + BLK_LG + PL_LG;
    localparam logic [2:0] SENSE = 3'd0, PROG = 3'd1, ERASE = 3'd2, DROP = 3'd3, RESET = 3'd4;
    typedef logic [PG_W-1:0] page_t;            // {physical block, page of the block, plane}
    typedef logic [575:0]    word_t;
    typedef logic [1151:0]   pair_t;
    typedef logic [31:0][1151:0] cells_t;       // a page; packed, the simulator has trouble with maps of arrays

    // ------------------------------------------------------------ the code, from its definition
    // BCH over GF(2^10) with x^10 + x^3 + 1, roots a^1, a^3 .. a^11 and their conjugates.
    logic [59:0]  tab [256];                    // b(x) * x^60 mod g(x)
    logic [511:0] pat0;                         // the pattern for page 0, beat 0
    logic [59:0]  par0;                         // its check bits
    logic [59:0]  parx [4][256];                // what byte i of {page, beat} adds to them
    logic [511:0] mem  [1 << MEM_LG];
    logic [59:0]  memp [1 << MEM_LG];           // check bits of mem, all worked out at the start
    logic [511:0] scr  [3][256];                // scrambler: what byte i of {page of the block, plane, beat} adds
    logic [59:0]  scrp [3][256];                // and to the check bits
    initial begin
        automatic int           alog [1023];
        automatic int           lg   [1024];
        automatic bit           root [1023];
        automatic int           g    [61];
        automatic logic [59:0]  gen;
        automatic int           deg = 0, x = 1;
        automatic string        fn;
        for (int i = 0; i < 1023; i++) begin
            alog[i] = x;
            lg[x]   = i;
            root[i] = 0;
            x = x << 1;
            if (x > 1023) x = x ^ 'h409;
        end
        for (int s = 1; s <= 11; s += 2)
            for (int k = 0; k < 10; k++) root[(s << k) % 1023] = 1;
        foreach (g[i]) g[i] = 0;
        g[0] = 1;
        for (int r = 0; r < 1023; r++) if (root[r]) begin      // times (x + a^r)
            deg++;
            for (int i = deg; i >= 0; i--)
                g[i] = (g[i] == 0 ? 0 : alog[(lg[g[i]] + r) % 1023]) ^ (i > 0 ? g[i-1] : 0);
        end
        if (deg != 60 || g[60] != 1) $fatal(1, "nand_full: generator of degree %0d", deg);
        for (int i = 0; i < 60; i++) begin
            if (g[i] > 1) $fatal(1, "nand_full: generator is not binary");
            gen[i] = g[i][0];
        end
        for (int b = 0; b < 256; b++) begin
            automatic logic [59:0] r = {8'(b), 52'd0};
            repeat (8) r = r[59] ? {r[58:0], 1'b0} ^ gen : {r[58:0], 1'b0};
            tab[b] = r;
        end
        // the pattern is a linear function of the page number, so its check bits are, too
        for (int j = 0; j < 16; j++) pat0[j*32 +: 32] = 32'(j) * 32'h9E37_79B9;
        par0 = check(pat0);
        for (int i = 0; i < 4; i++)
            for (int b = 0; b < 256; b++) parx[i][b] = check({16{32'(b) << (8*i)}});
        if (SCR) make_scr();
        if ($value$plusargs("mem=%s", fn)) begin
`ifdef CONNECTED
            fn = $sformatf("%s/stack%0d.hex", fn, STACK_ID);
`endif
            $readmemh(fn, mem);
            for (int i = 0; i < 1 << MEM_LG; i++) memp[i] = check(mem[i]);
        end
    end
    // bit j of the pattern: parity of a hash of j, XOR the parity of some of the 24 bits of {page, plane, beat}
    function automatic void make_scr();
        for (int j = 0; j < 512; j++) begin
            automatic logic [31:0] h = 32'(j + 1) * 32'hB5F5_5337;
            automatic logic [23:0] taps;
            h    = h ^ (h >> 16);
            taps = 24'(1 + h % 3) << 14;
            for (int t = 2; t <= 10; t += 4) if ((h >> t) % 9 != 8) taps ^= 24'd1 << (16 + (h >> t) % 9);
            taps ^= 24'd1 << (6 + (h >> 14) % 8);
            for (int t = 17; t <= 20; t += 3) if ((h >> t) % 7 != 6) taps ^= 24'd1 << ((h >> t) % 7);
            for (int i = 0; i < 3; i++)
                for (int b = 0; b < 256; b++) scr[i][b][j] = ^(taps[8*i +: 8] & 8'(b)) ^ (i == 0 && ^h);
        end
        for (int i = 0; i < 3; i++) for (int b = 0; b < 256; b++) scrp[i][b] = check(scr[i][b]);
    endfunction
    // data bit i is the coefficient of x^(60+i), parity bit 512+j that of x^j
    function automatic logic [59:0] check(input logic [511:0] d);
        check = '0;
        for (int i = 63; i >= 0; i--) check = {check[51:0], 8'd0} ^ tab[check[59:52] ^ d[8*i +: 8]];
    endfunction
    function automatic word_t word(input logic [511:0] d, input logic [59:0] r);
        word = {3'b000, ^{r, d}, r, d};
    endfunction

    // ------------------------------------------------------------ contents of the array
    cells_t       store [int];                  // pages written in this simulation
    int           ptr   [int];                  // blocks erased here: next page to be programmed
    bit           fbad  [int];                  // factory marks set or taken away by the back door
    bit           dead  [int];                  // blocks that fail from now on
    bit           kill  [int];                  // pages that are never correctable
    logic [2:0]   need  [int];                  // pages that can be read at one level only
    real          cutp  [int];                  // pages whose program was cut short, how far it had come
    real          cute  [int];                  // the same for blocks and erases

    function automatic int unsigned hash(input page_t page, input int unsigned salt);
        hash = 32'(page) * 32'h9E37_79B1 ^ (salt * 32'h85EB_CA77);
        hash ^= hash >> 15; hash *= 32'h2C1B_3C6D; hash ^= hash >> 12;
    endfunction
    function automatic int block(input page_t page);
        return int'({page[PG_W-1:PL_LG+BLK_LG], page[PL_LG-1:0]});
    endfunction
    function automatic int offset(input page_t page);
        return int'(page[PL_LG +: BLK_LG]);
    endfunction
    function automatic bit marked(input int b);
        if (fbad.exists(b)) return fbad[b];
        return cfg_fbad_pm != 0 && hash(page_t'(b), 77) % 1000 < 32'(cfg_fbad_pm);
    endfunction
    function automatic bit erased(input page_t page);
        automatic int b = block(page);
        return ptr.exists(b) ? offset(page) >= ptr[b] : cfg_new && !(marked(b) && offset(page) == 0);
    endfunction

    // what a page holds, before any error of a read
    function automatic pair_t clean(input page_t page, input int k);
        automatic int b = block(page);
        if (ptr.exists(b)) return offset(page) < ptr[b] ? store[int'(page)][k] : '1;
        if (marked(b) && offset(page) == 0 && k == 0) return '0;
        if (cfg_new) return '1;
        for (int w = 0; w < 2; w++) begin
            automatic logic [31:0] x = 32'({page, 6'(2*k + w)});
            automatic int          m = int'(x[MEM_LG-1:0]);
            automatic logic [511:0] d = cfg_use_mem ? mem[m] : {16{x}} ^ pat0;
            automatic logic [59:0]  r = cfg_use_mem ? memp[m]
                                      : par0 ^ parx[0][x[7:0]] ^ parx[1][x[15:8]] ^ parx[2][x[23:16]] ^ parx[3][x[31:24]];
            if (SCR) begin
                automatic logic [23:0] at = {10'(page[PL_LG +: BLK_LG]), 8'(page[PL_LG-1:0]), 6'(2*k + w)};
                for (int i = 0; i < 3; i++) begin
                    d ^= scr[i][at[8*i +: 8]];
                    r ^= scrp[i][at[8*i +: 8]];
                end
            end
            clean[w*576 +: 576] = word(d, r);
        end
    endfunction

    // cells that have reached their new state when an operation was cut short after the share f of its time
    function automatic pair_t moved_cells(input real f);
        automatic real g = f < 0.1 ? 0.0 : f > 0.9 ? 1.0 : (f - 0.1) / 0.8;
        automatic int unsigned lim = int'(g * 1.0e6);
        for (int i = 0; i < 1152; i++) moved_cells[i] = $urandom_range(999_999) < lim;
    endfunction

    string        ifn;
    initial if ($value$plusargs("image=%s", ifn)) begin
        automatic int    f = $fopen(ifn, "r");
        automatic int    page, k;
        automatic pair_t d;
        if (f == 0) $fatal(1, "nand_full: no file %s", ifn);
        while ($fscanf(f, "%h %h %h", page, k, d) == 3) poke(page_t'(page), k, d);
        $fclose(f);
    end
    task automatic poke(input page_t page, input int k, input pair_t d);
        automatic int     b = block(page), pg = int'(page);
        automatic cells_t t;
        for (int i = 0; i < 32; i++) t[i] = '1;
        if (!ptr.exists(b) || ptr[b] <= offset(page)) begin
            for (int o = ptr.exists(b) ? ptr[b] : 0; o <= offset(page); o++) begin  // pages in between hold ones
                automatic int q = int'({page[PG_W-1:PL_LG+BLK_LG], BLK_LG'(o), page[PL_LG-1:0]});
                store[q] = t;
            end
            ptr[b] = offset(page) + 1;
        end
        t = store[pg];
        t[k] = d;
        store[pg] = t;
    endtask
    task automatic wipe(input page_t page);     // the pages of a block are gone
        automatic int b = block(page);
        if (ptr.exists(b))
            for (int o = 0; o < ptr[b]; o++) begin
                automatic int q = int'({page[PG_W-1:PL_LG+BLK_LG], BLK_LG'(o), page[PL_LG-1:0]});
                store.delete(q);
                if (cutp.exists(q)) cutp.delete(q);
            end
        if (cute.exists(b)) cute.delete(b);
    endtask

    // ------------------------------------------------------------ planes
    typedef enum {A_IDLE, A_SENSE, A_PROG, A_ERASE} arr_t;
    arr_t           arr   [NP];
    longint         tbeg  [NP];
    longint         tend  [NP];
    page_t          apage [NP];                 // page the array works on
    int             lwl   [NP];                 // open word line, -1: none
    bit [NP-1:0]    sl_v, io_v, fail;           // sense latch full, I/O latch full, last operation failed
    bit [NP-1:0]    io_b;                       // which half of lat is the I/O latch, the other is the sense latch
    bit [NP-1:0]    v_idle, v_fail;             // what goes to the pins
    bit [NP-1:0]    freed;                      // I/O latches that were emptied in the cycle before
    cells_t         lat   [2*NP];
    logic [31:0]    io_in [NP];                 // parts of a page to be programmed that have come in
    cells_t         pr_d  [NP];                 // page being programmed
    longint         now, tnext;                 // tnext: nothing in the array ends before
    localparam longint NEVER = longint'(64'h7FFF_FFFF_FFFF_FFFF), DARK = NEVER - 1;     // DARK: no power, all stopped
    longint         trst  [2];                  // end of the reset of a channel
    int             nsense, nopen;
    longint         nbusy;
    logic [TDL-1:0][1:0]    q_v;
    pair_t                  q_d [2][TDL];       // data on their way out, a ring
    int                     q_p;
    assign nq_valid = q_v[TDL-1];

    function automatic int sense_time(input int p, input int row);
        automatic int wl = row / WL_PAGES;
        sense_time = int'(cfg_tr);
        if (cfg_tr_wl != 0 && lwl[p] >= 0)
            if (wl == lwl[p])                          sense_time = int'(cfg_tr_wl);
            else if (wl / BLK_WLS == lwl[p] / BLK_WLS) sense_time = int'(cfg_tr_blk);
        lwl[p] = wl;
    endfunction

    // good cells before the next raw error
    function automatic int gap(input real rate);
        automatic real u = (real'($urandom) + 1.0) / 4294967296.0;
        automatic real g = $ln(u) / $ln(1.0 - rate);
        return g > 1.0e9 ? 1000000000 : int'($floor(g));
    endfunction

    // Reads the page into the sense latch, with errors. Seven wrong cells in a word are the
    // fewest that the code cannot correct, and it always notices them.
    logic [63:0][3:0] errs;                     // wrong cells per word among c[571:0], 15 = 15 or more
    logic [63:0][3:0] errx;                     // {wrong marker cells, parity cell wrong}
    int               logfile;
    string            lfn;
    initial if ($value$plusargs("nandlog=%s", lfn)) logfile = $fopen(lfn, "w"); else logfile = 0;
    task automatic read_array(input int p, input page_t page, input logic [2:0] lvl);
        automatic int          pg   = int'(page), b = block(page);
        automatic int          l    = 2*p + (io_b[p] ? 0 : 1);
        automatic bit          er   = erased(page);
        automatic int unsigned h    = hash(page, 1);
        automatic bit          bad  = 24'(page) == cfg_bad_page || kill.exists(pg);
        automatic bit          mv   = h % 1000 < 32'(cfg_shift_pm)
                                      && lvl != 3'(1 + (h >> 12) % (cfg_shift_max == 0 ? 1 : 32'(cfg_shift_max)));
        automatic bit          frail = cutp.exists(pg) || cute.exists(b);
        automatic real         rate = real'(cfg_rber) / 4294967296.0;
        if (need.exists(pg)) mv = lvl != need[pg];
        if (frail && rate < 2.0e-3) rate = 2.0e-3;
        errs = '0;
        errx = '0;
        if (ptr.exists(b) && !er) lat[l] = store[pg];
        else begin
            /* verilator unroll_disable */
            for (int k = 0; k < 32; k++) lat[l][k] = clean(page, k);
        end
        if (cute.exists(b)) begin               // cells that the erase has reached
            /* verilator unroll_disable */
            for (int k = 0; k < 32; k++) lat[l][k] |= moved_cells(cute[b]);
        end
        if (rate != 0.0) begin
            /* verilator unroll_disable */
            for (int i = gap(rate); i < 64*576; i += 1 + gap(rate)) begin
                automatic int w = i / 576;
                lat[l][w/2][i % 1152] ^= 1'b1;
                if (i % 576 > 572)                             errx[w] += 4'd2;
                else if (i % 576 == 572)                       errx[w][0] = 1'b1;
                else if (errs[w] != 4'd15)                     errs[w]++;
            end
        end
        if (!er && (bad || mv)) begin
            /* verilator unroll_disable */
            for (int w = 0; w < 64; w++)
                if (bad || w == int'(h[31:26]) || (hash(page, 32'(w) + 100) & 32'(h[25:24])) != 0) begin
                    automatic word_t c  = word_t'(clean(page, w/2) >> (576*(w%2)));
                    automatic int    at = int'($urandom_range(572));
                    errs[w] = 4'd7;
                    errx[w] = 4'd0;
                    repeat (7) begin
                        c[at] ^= 1'b1;
                        if (at == 572) begin
                            errs[w] = 4'd6;
                            errx[w] = 4'd1;
                        end
                        at = (at + 1 + int'($urandom_range(80))) % 573;
                    end
                    lat[l][w/2][576*(w%2) +: 576] = c;
                end
        end
        if (logfile != 0) begin
            $fwrite(logfile, "S %0d %0d %0d %0d %h %h\n", now, page, lvl, er, errs, errx);
            if (frail) $fwrite(logfile, "W %0d %0d\n", now, page);      // remains of a cut operation: errs says nothing
            $fflush(logfile);
        end
    endtask

    task automatic latch_up(input int p);       // sense latch to I/O latch
        io_b[p]   = !io_b[p];
        io_v[p]   = 1;
        sl_v[p]   = 0;
        v_idle[p] = arr[p] == A_IDLE;
    endtask

    task automatic finish(input int p);         // end of an array operation
        automatic int b = block(apage[p]), pg = int'(apage[p]);
        unique case (arr[p])
            A_SENSE: if (!io_v[p] && io_in[p] == '0) begin
                io_b[p] = !io_b[p];
                io_v[p] = 1;
            end else sl_v[p] = 1;
            A_PROG: begin
                store[pg] = pr_d[p];
                ptr[b] = offset(apage[p]) + 1;
            end
            default: if (!fail[p]) begin
                wipe(apage[p]);
                ptr[b] = 0;
            end
        endcase
        arr[p]    = A_IDLE;
        v_idle[p] = !sl_v[p];
        v_fail[p] = fail[p];
    endtask

    // power lost, or RESET: what the array was doing stays half done
    task automatic stop(input int p);
        automatic int  b = block(apage[p]), pg = int'(apage[p]);
        automatic real f = tend[p] > tbeg[p] ? real'(now - tbeg[p]) / real'(tend[p] - tbeg[p]) : 1.0;
        if (arr[p] == A_PROG) begin
            /* verilator unroll_disable */
            for (int k = 0; k < 32; k++) pr_d[p][k] = pr_d[p][k] | ~moved_cells(f);
            store[pg] = pr_d[p];
            ptr[b]    = offset(apage[p]) + 1;
            cutp[pg]  = f;
        end
        if (arr[p] == A_ERASE) begin
            if (cute.exists(b) && cute[b] > f) f = cute[b];
            cute[b] = f;
        end
        if (logfile != 0 && (arr[p] == A_PROG || arr[p] == A_ERASE))
            $fwrite(logfile, "X %0d %0d %0d %0d\n", now, apage[p], arr[p] == A_PROG, int'(f * 100.0));
        if (arr[p] == A_SENSE) lwl[p] = -1;
        arr[p]    = A_IDLE;
        io_in[p]  = '0;
        sl_v[p]   = 0;
        io_v[p]   = 0;
        fail[p]   = 0;
        v_idle[p] = 1;
        v_fail[p] = 0;
        freed[p]  = 0;
    endtask

    task automatic command(input int c, input logic [2:0] op, input page_t page, input logic [2:0] lvl);
        automatic int p = int'(page[PL_LG-1:0]);
        automatic int b = block(page);
        automatic int t = 0;
        if (op == RESET) begin
            /* verilator unroll_disable */
            for (int q = c; q < NP; q += 2) begin
                stop(q);
                lwl[q] = -1;
            end
            if (now + longint'(cfg_trst) > trst[c]) trst[c] = now + longint'(cfg_trst);     // power-up is not cut short
            if (logfile != 0) $fwrite(logfile, "R %0d %0d\n", now, c);
            return;
        end
        assert (nr_ready[c]) else $error("nand_full: command during a reset of the die");
        assert (int'(page[PG_W-1:PL_LG+BLK_LG]) < NBLK) else $error("nand_full: a block that does not exist");
        if (op != DROP) begin
            assert (np_idle[p] && arr[p] == A_IDLE) else $error("nand_full: command to a busy plane");
            apage[p] = page;
        end
        unique case (op)
            SENSE: begin
                t = sense_time(p, int'(page[PG_W-1:PL_LG]));
                read_array(p, page, lvl);
                arr[p] = A_SENSE;
                nbusy += longint'(t);
                nsense++;
                if (t == int'(cfg_tr)) nopen++;
            end
            PROG: begin
                if (cfg_new && !ptr.exists(b)) ptr[b] = 0;
                assert (&io_in[p])     else $error("nand_full: program without a full page");
                assert (!marked(b))    else $error("nand_full: program of a block with a factory mark");
                assert (!cute.exists(b)) else $error("nand_full: program of a block whose erase was cut short");
                assert (ptr.exists(b)) else $error("nand_full: program on a page that is not erased");
                if (ptr.exists(b))
                    assert (offset(page) == ptr[b])
                        else $error("nand_full: program out of order or on a page that is not erased");
                pr_d[p]  = lat[2*p + (io_b[p] ? 1 : 0)];
                io_in[p] = '0;
                freed[p] = 1;
                fail[p]  = dead.exists(b) || (cfg_pfail_pm != 0 && $urandom_range(999) < 32'(cfg_pfail_pm));
                if (fail[p]) begin              // leaves a page that cannot be read
                    /* verilator unroll_disable */
                    for (int k = 0; k < 32; k++) pr_d[p][k] ^= {2{576'h7F}} << $urandom_range(500);
                end
                arr[p] = A_PROG;
                t      = int'(cfg_tprog);
                lwl[p] = -1;
                if (logfile != 0) $fwrite(logfile, "P %0d %0d %0d\n", now, page, fail[p]);
            end
            ERASE: begin
                assert (!marked(b)) else $error("nand_full: erase of a block with a factory mark");
                fail[p] = dead.exists(b) || (cfg_pfail_pm != 0 && $urandom_range(999) < 32'(cfg_pfail_pm));
                arr[p]  = A_ERASE;
                t       = int'(cfg_ters);
                lwl[p]  = -1;
                if (logfile != 0) $fwrite(logfile, "E %0d %0d %0d\n", now, page, fail[p]);
            end
            DROP: begin
                assert (io_v[p] || io_in[p] != '0) else $error("nand_full: nothing to drop");
                io_v[p]  = 0;
                io_in[p] = '0;
                freed[p] = 1;
            end
            default: $error("nand_full: unknown command");
        endcase
        if (op != DROP) begin
            tbeg[p] = now;
            tend[p] = now + longint'(t);
            if (tend[p] < tnext) tnext = tend[p];
            v_idle[p] = 0;
            v_fail[p] = 0;
        end
    endtask

    task automatic backdoor();
        automatic int b = block(bk_page), pg = int'(bk_page);
        unique case (bk_op)
            3'd0: begin
                bk_q    <= clean(bk_page, int'(bk_beat)) | (cute.exists(b) ? moved_cells(cute[b]) : '0);
                bk_next <= ptr.exists(b) ? 16'(ptr[b]) : '1;
            end
            3'd1: poke(bk_page, int'(bk_beat), bk_data);
            3'd2: fbad[b] = bk_data[0];
            3'd3: if (bk_data[0]) dead[b] = 1; else if (dead.exists(b)) dead.delete(b);
            3'd4: if (bk_data[0]) kill[pg] = 1; else if (kill.exists(pg)) kill.delete(pg);
            3'd5: if (bk_data[2:0] != 0) need[pg] = bk_data[2:0]; else if (need.exists(pg)) need.delete(pg);
            default: begin
                wipe(bk_page);
                if (bk_op == 3'd6) ptr[b] = 0;
                else if (ptr.exists(b)) ptr.delete(b);
            end
        endcase
    endtask

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            /* verilator unroll_disable */
            for (int p = 0; p < NP && tnext != DARK; p++) begin
                stop(p);
                lwl[p] = -1;
            end
            now = 0; nsense = 0; nopen = 0; nbusy = 0;
            tnext    = DARK;
            trst[0]  = longint'(cfg_trst_up);
            trst[1]  = longint'(cfg_trst_up);
            q_p      = 0;
            nr_ready <= '0;
            nc_ready <= '0;
            q_v      <= '0;
            np_data  <= '0;
            np_idle  <= '1;
            np_fail  <= '0;
            senses   <= '0;
            opens    <= '0;
            sense_ns <= '0;
        end else begin
            if (tnext == DARK) tnext = NEVER;
            now++;
            if (freed != '0) begin
                /* verilator unroll_disable */
                for (int p = 0; p < NP; p++)
                    if (freed[p] && sl_v[p] && !io_v[p] && io_in[p] == '0) latch_up(p);
                freed = '0;
            end
            if (now >= tnext) begin
                tnext = NEVER;
                /* verilator unroll_disable */
                for (int p = 0; p < NP; p++)
                    if (arr[p] != A_IDLE)
                        if (now >= tend[p])        finish(p);
                        else if (tend[p] < tnext)  tnext = tend[p];
            end
            // -------------------- data out and in
            for (int c = 0; c < 2; c++) begin
                automatic int p = int'(nd_plane[c]);
                automatic int i = int'(ni_plane[c]);
                if (nd_valid[c]) begin
                    q_d[c][q_p] = lat[2*p + (io_b[p] ? 1 : 0)][nd_beat[c]];
                    assert (p % 2 == c)  else $error("nand_full: data asked on the wrong channel");
                    assert (np_data[p])  else $error("nand_full: data asked from an empty latch");
                    if (nd_free[c]) begin
                        io_v[p]  = 0;
                        freed[p] = 1;
                    end
                end
                if (ni_valid[c]) begin
                    assert (i % 2 == c) else $error("nand_full: data on the wrong channel");
                    assert (!io_v[i])   else $error("nand_full: I/O latch overwritten");
                    assert (!io_in[i][ni_beat[c]]) else $error("nand_full: part of a page sent twice");
                    lat[2*i + (io_b[i] ? 1 : 0)][ni_beat[c]] = ni_data[c];
                    io_in[i][ni_beat[c]] = 1'b1;
                end
            end
            q_v <= {q_v[TDL-2:0], nd_valid};
            q_p  = q_p == TDL-1 ? 0 : q_p + 1;
            for (int c = 0; c < 2; c++) if (q_v[TDL-2][c]) nq_data[c] <= q_d[c][q_p];
            // -------------------- commands
            for (int c = 0; c < 2; c++) begin
                if (nc_valid[c] && nc_ready[c]) begin
                    assert (nc_op[c] == RESET || nc_plane[c][0] == 1'(c)) else $error("nand_full: command on the wrong channel");
                    assert (!(nc_op[c] inside {PROG, DROP}) || !((nd_valid[c] && nd_plane[c] == nc_plane[c]) ||
                                                                 (ni_valid[c] && ni_plane[c] == nc_plane[c])))
                        else $error("nand_full: two users of an I/O latch at once");
                    command(c, nc_op[c], {nc_row[c], nc_plane[c]}, nc_lvl[c]);
                end
                nc_ready[c] <= cfg_stall_pm == 0 || $urandom_range(999) >= 32'(cfg_stall_pm);
                nr_ready[c] <= now >= trst[c];
            end
            if (bk_valid) backdoor();
            // -------------------- what the base die sees
            np_data  <= io_v;
            np_idle  <= v_idle;
            np_fail  <= v_fail;
            senses   <= 32'(nsense);
            opens    <= 32'(nopen);
            sense_ns <= 48'(nbusy);
        end

    // a command waits unchanged for nc_ready
    /* verilator lint_off SYNCASYNCNET */
    for (genvar c = 0; c < 2; c++) begin : prot
        a_hold: assert property (@(posedge clk) disable iff (!rst_n)
            nc_valid[c] && !nc_ready[c] |=> nc_valid[c] && $stable({nc_op[c], nc_plane[c], nc_row[c], nc_lvl[c]}))
            else $error("nand_full: command changed before it was taken");
    end
    /* verilator lint_on SYNCASYNCNET */
endmodule
`default_nettype wire
