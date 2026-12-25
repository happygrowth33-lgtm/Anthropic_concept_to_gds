// nand_model: the core dies of one HBF host channel, behavioural. One cycle is 1 ns.
//
// 2**PL_LG planes on two channels, plane p on channel p[0]. Contract, seen from the base die:
//   nc_*   commands, valid/ready. SENSE reads a page into the plane's sense latch (tR); from there
//          it moves to the I/O latch as soon as that is free. PROG writes the I/O latch into the
//          array (tPROG), ERASE clears the block of nc_row (tERS), DROP frees the I/O latch.
//   np_*   state per plane: np_data = I/O latch holds a sensed page (low for at least one cycle
//          between two pages), np_idle = array idle and sense latch empty, np_fail = the last
//          PROG or ERASE failed.
//   nd_*   asks for 128 + 16 bytes of an I/O latch, nq_* brings them exactly TDL cycles later;
//          nd_free empties the latch after that.
//   ni_*   fills the I/O latch for a PROG.
// Every misuse ends the simulation (--assert).
//
// Cells: 576 per 64-byte word, BCH code as in the notes of the decoder, encoded here from the
// definition. A block that was never erased in the simulation holds a known pattern, or the
// contents of the file +mem= (64-byte words). Erased cells read 1.
// Array times: cfg_tr for a page; if cfg_tr_wl is not zero, cfg_tr_wl for another page of the
// word line that is open in the plane and cfg_tr_blk for another word line of the open block.
`default_nettype none
module nand_model #(
    parameter int PL_LG    = 7,
    parameter int TDL      = 8,                 // cycles from nd_valid to nq_valid
    parameter int BLK_LG   = 10,                // pages of a plane per block
    parameter int WL_PAGES = 8,                 // pages per word line
    parameter int BLK_WLS  = (1 << BLK_LG) / WL_PAGES,  // word lines that open together
    parameter int MEM_LG   = 14                 // 64-byte words of the +mem= file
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
    input  wire                         cfg_alias = 1'b0,   // see read_array
    input  wire  [2:0]                  cfg_max_lvl = 3'd0, // last retry stage of the base die

    input  wire  [1:0]                  nc_valid,
    output logic [1:0]                  nc_ready,
    input  wire  [1:0][2:0]             nc_op,
    input  wire  [1:0][PL_LG-1:0]       nc_plane,
    input  wire  [1:0][22-PL_LG:0]      nc_row,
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
    localparam int ROW_W = 23 - PL_LG;
    localparam logic [2:0] SENSE = 3'd0, PROG = 3'd1, ERASE = 3'd2, DROP = 3'd3;
    typedef logic [22:0]     page_t;
    typedef logic [575:0]    word_t;
    typedef logic [1151:0]   pair_t;

    // ------------------------------------------------------------ the code, from its definition
    // BCH over GF(2^10) with x^10 + x^3 + 1, roots a^1, a^3 .. a^11 and their conjugates.
    logic [59:0] tab [256];                     // b(x) * x^60 mod g(x)
    initial begin
        automatic int           alog [1023];
        automatic int           lg   [1024];
        automatic bit           root [1023];
        automatic int           g    [61];
        automatic logic [59:0]  gen;
        automatic int           deg = 0, x = 1;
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
        if (deg != 60 || g[60] != 1) $fatal(1, "nand_model: generator of degree %0d", deg);
        for (int i = 0; i < 60; i++) begin
            if (g[i] > 1) $fatal(1, "nand_model: generator is not binary");
            gen[i] = g[i][0];
        end
        for (int b = 0; b < 256; b++) begin
            automatic logic [59:0] r = {8'(b), 52'd0};
            repeat (8) r = r[59] ? {r[58:0], 1'b0} ^ gen : {r[58:0], 1'b0};
            tab[b] = r;
        end
    end
    // data bit i is the coefficient of x^(60+i), parity bit 512+j that of x^j
    function automatic word_t encode(input logic [511:0] d);
        automatic logic [59:0] r = '0;
        for (int i = 63; i >= 0; i--) r = {r[51:0], 8'd0} ^ tab[r[59:52] ^ d[8*i +: 8]];
        encode = {3'b000, ^{r, d}, r, d};
    endfunction

    // ------------------------------------------------------------ contents of the array
    logic [511:0] mem [1 << MEM_LG];
    string        fn;
    initial if ($value$plusargs("mem=%s", fn)) $readmemh(fn, mem);
    pair_t        store [int];                  // written in this simulation: {page, pair}
    int           ptr   [int];                  // erased blocks: next page to be programmed

    function automatic logic [511:0] pattern(input page_t page, input logic [5:0] beat);
        for (int j = 0; j < 16; j++) pattern[j*32 +: 32] = {3'b0, page, beat} ^ (32'(j) * 32'h9E37_79B9);
    endfunction
    function automatic int unsigned hash(input page_t page, input int unsigned salt);
        hash = {9'd0, page} * 32'h9E37_79B1 ^ (salt * 32'h85EB_CA77);
        hash ^= hash >> 15; hash *= 32'h2C1B_3C6D; hash ^= hash >> 12;
    endfunction
    function automatic int block(input page_t page);
        return int'({page[22:PL_LG+BLK_LG], page[PL_LG-1:0]});
    endfunction
    function automatic int offset(input page_t page);
        return int'(page[PL_LG +: BLK_LG]);
    endfunction
    function automatic pair_t cells(input page_t page, input int k);
        if (!ptr.exists(block(page)))           // never erased here
            for (int w = 0; w < 2; w++)
                cells[w*576 +: 576] = encode(cfg_use_mem ? mem[MEM_LG'({page, 6'(2*k + w)})] : pattern(page, 6'(2*k + w)));
        else if (offset(page) < ptr[block(page)]) cells = store[int'({page, 5'(k)})];
        else cells = '1;
    endfunction

    // ------------------------------------------------------------ planes
    // (unroll_disable: the simulator would write out every plane and every beat one by one)
    typedef enum {A_IDLE, A_SENSE, A_PROG, A_ERASE} arr_t;
    arr_t           arr   [NP];
    longint         tend  [NP];
    page_t          apage [NP];                 // page the array works on
    int             lwl   [NP];                 // open word line, -1: none
    bit             sl_v  [NP], io_v [NP], fail [NP];
    pair_t          sl_d  [NP][32];             // sense latch
    pair_t          io_d  [NP][32];             // I/O latch
    logic [31:0]    io_in [NP];                 // parts of a page to be programmed that have come in
    pair_t          pr_d  [NP][32];             // page being programmed
    longint         now;
    int             nsense, nopen;
    longint         nbusy;
    logic [TDL-1:0][1:0]         q_v;
    logic [TDL-1:0][1:0][1151:0] q_d;           // no loop for this one: the simulator got it wrong
    logic [1:0][1151:0]          out;
    assign nq_valid = q_v[TDL-1];
    assign nq_data  = q_d[TDL-1];

    function automatic int sense_time(input int p, input int row);
        automatic int wl = row / WL_PAGES;
        sense_time = int'(cfg_tr);
        if (cfg_tr_wl != 0 && lwl[p] >= 0)
            if (wl == lwl[p])                          sense_time = int'(cfg_tr_wl);
            else if (wl / BLK_WLS == lwl[p] / BLK_WLS) sense_time = int'(cfg_tr_blk);
        lwl[p] = wl;
    endfunction

    // good cells before the next raw error
    function automatic int gap();
        automatic real u = (real'($urandom) + 1.0) / 4294967296.0;
        automatic real g = $ln(u) / $ln(1.0 - real'(cfg_rber) / 4294967296.0);
        return g > 1.0e9 ? 1000000000 : int'($floor(g));
    endfunction

    // Reads the page into the sense latch, with errors. Seven wrong cells in a word are the
    // fewest that the code cannot correct, and it always notices them. With many more it takes one word in about 47,600
    // for another code word. cfg_alias makes this happen all the time: at a wrong level a word can come from another page,
    // free of errors. But never at the last stage, and never before a word that the code notices, or without one in the
    // first damaged pair: nobody could tell then.
    logic [63:0][3:0] errs;                     // wrong cells per word among c[571:0], 15 = 15 or more
    logic [63:0][3:0] errx;                     // {wrong marker cells, parity cell wrong}
    logic [63:0]      hurt, swap;               // damaged words, those from another page
    int               logfile;
    string            lfn;
    initial if ($value$plusargs("nandlog=%s", lfn)) logfile = $fopen(lfn, "w"); else logfile = 0;
    task automatic read_array(input int p, input page_t page, input logic [2:0] lvl);
        automatic bit          erased = ptr.exists(block(page)) && offset(page) >= ptr[block(page)];
        automatic int unsigned h      = hash(page, 1);
        automatic bit          bad    = {1'b0, page} == cfg_bad_page;
        automatic bit          moved  = h % 1000 < 32'(cfg_shift_pm)
                                     && lvl != 3'(1 + (h >> 12) % (cfg_shift_max == 0 ? 1 : 32'(cfg_shift_max)));
        automatic int          pair = 0, sure;
        errs = '0;
        errx = '0;
        swap = '0;
        /* verilator unroll_disable */
        for (int k = 0; k < 32; k++) sl_d[p][k] = cells(page, k);
        if (cfg_rber != 0) begin
            /* verilator unroll_disable */
            for (int i = gap(); i < 64*576; i += 1 + gap()) begin
                automatic int w = i / 576;
                sl_d[p][w/2][i % 1152] ^= 1'b1;
                if (i % 576 > 572)                             errx[w] += 4'd2;
                else if (i % 576 == 572)                       errx[w][0] = 1'b1;
                else if (errs[w] != 4'd15)                     errs[w]++;
            end
        end
        if (!erased && (bad || moved)) begin
            /* verilator unroll_disable */
            for (int w = 63; w >= 0; w--) begin
                hurt[w] = bad || w == int'(h[31:26]) || (hash(page, 32'(w) + 100) & 32'(h[25:24])) != 0;
                swap[w] = hurt[w] && !bad && cfg_alias && lvl < cfg_max_lvl && $urandom_range(3) == 0;
                if (hurt[w]) pair = w / 2;
            end
            sure = 2*pair + (hurt[2*pair] && hurt[2*pair+1] ? int'($urandom_range(1)) : int'(hurt[2*pair+1]));
            swap[sure] = 1'b0;
            /* verilator unroll_disable */
            for (int w = 0; w < 64; w++)
                if (swap[w]) begin
                    sl_d[p][w/2][576*(w%2) +: 576] = encode(pattern(~page, 6'(w)));
                    errs[w] = 4'd0;
                    errx[w] = 4'd0;
                end else if (hurt[w]) begin
                    automatic word_t clean = word_t'(cells(page, w/2) >> (576*(w%2)));
                    automatic int    at    = int'($urandom_range(572));
                    errs[w] = 4'd7;
                    errx[w] = 4'd0;
                    repeat (7) begin
                        clean[at] ^= 1'b1;
                        if (at == 572) begin
                            errs[w] = 4'd6;
                            errx[w] = 4'd1;
                        end
                        at = (at + 1 + int'($urandom_range(80))) % 573;
                    end
                    sl_d[p][w/2][576*(w%2) +: 576] = clean;
                end
        end
        if (logfile != 0) begin
            $fwrite(logfile, "S %0d %0d %0d %0d %h %h %h\n", now, page, lvl, erased, errs, errx, swap);
            $fflush(logfile);
        end
    endtask

    task automatic step(input int p);           // end of an array operation, sense latch to I/O latch
        if (sl_v[p] && !io_v[p] && io_in[p] == '0) begin
            io_d[p] = sl_d[p];
            io_v[p] = 1;
            sl_v[p] = 0;
        end
        if (arr[p] != A_IDLE && now >= tend[p]) begin
            automatic int b = block(apage[p]);
            unique case (arr[p])
                A_SENSE: if (!io_v[p] && io_in[p] == '0) begin
                    io_d[p] = sl_d[p];
                    io_v[p] = 1;
                end else sl_v[p] = 1;
                A_PROG: begin
                    /* verilator unroll_disable */
                    for (int k = 0; k < 32; k++) store[int'({apage[p], 5'(k)})] = pr_d[p][k];
                    ptr[b] = offset(apage[p]) + 1;
                end
                default: if (!fail[p]) begin
                    /* verilator unroll_disable */
                    for (int i = 0; ptr.exists(b) && i < 32*ptr[b]; i++)
                        store.delete(int'({apage[p][22:PL_LG+BLK_LG], BLK_LG'(i >> 5), PL_LG'(p), 5'(i)}));
                    ptr[b] = 0;
                end
            endcase
            arr[p] = A_IDLE;
        end
    endtask

    task automatic command(input logic [2:0] op, input page_t page, input logic [2:0] lvl);
        automatic int p = int'(page[PL_LG-1:0]);
        automatic int b = block(page);
        if (op != DROP) begin
            assert (np_idle[p] && arr[p] == A_IDLE) else $error("nand_model: command to a busy plane");
            apage[p] = page;
        end
        unique case (op)
            SENSE: begin
                automatic int tr = sense_time(p, int'(page[22:PL_LG]));
                read_array(p, page, lvl);
                arr[p]  = A_SENSE;
                tend[p] = now + longint'(tr);
                nbusy  += longint'(tr);
                nsense++;
                if (tr == int'(cfg_tr)) nopen++;
            end
            PROG: begin
                assert (&io_in[p])     else $error("nand_model: program without a full page");
                assert (ptr.exists(b)) else $error("nand_model: program on a page that is not erased");
                if (ptr.exists(b))
                    assert (offset(page) == ptr[b])
                        else $error("nand_model: program out of order or on a page that is not erased");
                pr_d[p]  = io_d[p];
                io_in[p] = '0;
                fail[p]  = $urandom_range(999) < 32'(cfg_pfail_pm);
                if (fail[p]) begin              // leaves a page that cannot be read
                    /* verilator unroll_disable */
                    for (int k = 0; k < 32; k++) pr_d[p][k] ^= {2{576'h7F}} << $urandom_range(500);
                end
                arr[p]  = A_PROG;
                tend[p] = now + longint'(cfg_tprog);
                lwl[p]  = -1;
                if (logfile != 0) $fwrite(logfile, "P %0d %0d %0d\n", now, page, fail[p]);
            end
            ERASE: begin
                fail[p] = $urandom_range(999) < 32'(cfg_pfail_pm);
                arr[p]  = A_ERASE;
                tend[p] = now + longint'(cfg_ters);
                lwl[p]  = -1;
                if (logfile != 0) $fwrite(logfile, "E %0d %0d %0d\n", now, page, fail[p]);
            end
            DROP: begin
                assert (io_v[p] || io_in[p] != '0) else $error("nand_model: nothing to drop");
                io_v[p]  = 0;
                io_in[p] = '0;
            end
            default: $error("nand_model: unknown command");
        endcase
    endtask

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            /* verilator unroll_disable */
            for (int p = 0; p < NP; p++) begin
                arr[p] = A_IDLE; sl_v[p] = 0; io_v[p] = 0; fail[p] = 0; lwl[p] = -1; io_in[p] = '0;
            end
            now = 0; nsense = 0; nopen = 0; nbusy = 0;
            nc_ready <= '0;
            q_v      <= '0;
            np_data  <= '0;
            np_idle  <= '1;
            np_fail  <= '0;
            senses   <= '0;
            opens    <= '0;
            sense_ns <= '0;
        end else begin
            now++;
            /* verilator unroll_disable */
            for (int p = 0; p < NP; p++) if (arr[p] != A_IDLE || sl_v[p]) step(p);
            // -------------------- data out and in
            for (int c = 0; c < 2; c++) out[c] = io_d[int'(nd_plane[c])][nd_beat[c]];
            q_v <= {q_v[TDL-2:0], nd_valid};
            q_d <= {q_d[TDL-2:0], out};
            /* verilator unroll_disable */
            for (int c = 0; c < 2; c++) begin
                automatic int p = int'(nd_plane[c]);
                automatic int i = int'(ni_plane[c]);
                if (nd_valid[c]) begin
                    assert (p % 2 == c)  else $error("nand_model: data asked on the wrong channel");
                    assert (np_data[p])  else $error("nand_model: data asked from an empty latch");
                    if (nd_free[c]) io_v[p] = 0;
                end
                if (ni_valid[c]) begin
                    assert (i % 2 == c) else $error("nand_model: data on the wrong channel");
                    assert (!io_v[i])   else $error("nand_model: I/O latch overwritten");
                    assert (!io_in[i][ni_beat[c]]) else $error("nand_model: part of a page sent twice");
                    io_d[i][ni_beat[c]]  = ni_data[c];
                    io_in[i][ni_beat[c]] = 1'b1;
                end
            end
            // -------------------- commands
            /* verilator unroll_disable */
            for (int c = 0; c < 2; c++) begin
                if (nc_valid[c] && nc_ready[c]) begin
                    assert (nc_plane[c][0] == 1'(c)) else $error("nand_model: command on the wrong channel");
                    assert (!(nc_op[c] inside {PROG, DROP}) || !((nd_valid[c] && nd_plane[c] == nc_plane[c]) ||
                                                                 (ni_valid[c] && ni_plane[c] == nc_plane[c])))
                        else $error("nand_model: two users of an I/O latch at once");
                    command(nc_op[c], {nc_row[c], nc_plane[c]}, nc_lvl[c]);
                end
                nc_ready[c] <= $urandom_range(999) >= 32'(cfg_stall_pm);
            end
            // -------------------- what the base die sees
            /* verilator unroll_disable */
            for (int p = 0; p < NP; p++) begin
                np_data[p] <= io_v[p];
                np_idle[p] <= arr[p] == A_IDLE && !sl_v[p];
                np_fail[p] <= fail[p] && arr[p] == A_IDLE;
            end
            senses   <= 32'(nsense);
            opens    <= 32'(nopen);
            sense_ns <= 48'(nbusy);
        end

    // a command waits unchanged for nc_ready
    /* verilator lint_off SYNCASYNCNET */
    for (genvar c = 0; c < 2; c++) begin : prot
        a_hold: assert property (@(posedge clk) disable iff (!rst_n)
            nc_valid[c] && !nc_ready[c] |=> nc_valid[c] && $stable({nc_op[c], nc_plane[c], nc_row[c], nc_lvl[c]}))
            else $error("nand_model: command changed before it was taken");
    end
    /* verilator lint_on SYNCASYNCNET */
endmodule
`default_nettype wire
