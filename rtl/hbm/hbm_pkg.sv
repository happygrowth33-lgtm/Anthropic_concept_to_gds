// Types of the HBM4 controller.
//
// Eight pseudo-channels work in lockstep, so one burst (32 bytes each) is one 256-byte word.
// Word pairs: the even word lies in bank group 0, the odd word in bank group 1, same bank
// number, row and column. A pair of bursts takes 4 device clocks and never has to wait for the
// bank-group rule inside the pair. The controller keeps its books by bank pairs; only port K can
// ask for single words, and then opens and reads just the bank in which they lie.
package hbm_pkg;
    localparam int BA_W  = 3;           // banks per bank group, log2
    localparam int PB_W  = 2 + BA_W;    // bank pair: {stack ID, bank}
    localparam int ROW_W = 14;
    localparam int COL_W = 5;           // 32 bursts per 1 KB page
    localparam int OFF_W = COL_W + 1;   // word inside a row of a bank pair: 64 words = 16 KiB
    localparam int BLK_W = 2;           // 4 KiB blocks per row of a bank pair, log2
    localparam int KI_W  = 5;           // number of a row job of port K

    // Row commands, one bank group per command
    typedef enum logic [1:0] {ROW_ACT, ROW_PRE, ROW_REF} row_op_e;

    // Settings, constant while traffic runs.
    //   g_*: device clocks from the first burst of a word pair to that of the next; a pair of which only
    //        one word is wanted counts from the place where its even word stands or would stand
    //   t_*: controller cycles
    typedef struct packed {
        logic [6:0] g_rr;       // read  -> read,  same stack ID
        logic [6:0] g_rx;       // read  -> read,  other stack ID
        logic [6:0] g_ww;       // write -> write, same stack ID
        logic [6:0] g_wx;       // write -> write, other stack ID
        logic [6:0] g_rw;       // read  -> write
        logic [6:0] g_wr;       // write -> read
        logic [3:0] t_rrd;      // between the two activates of a bank pair
        logic [4:0] t_act;      // activate of a bank pair -> next activate or refresh
        logic [3:0] t_one;      // activate of a single bank -> next activate or refresh
        logic [5:0] t_faw;      // at most four activates or refreshes of banks within this time
        logic [5:0] t_rcdr;     // activate -> read
        logic [5:0] t_rcdw;     // activate -> write
        logic [6:0] t_rc;       // activate -> activate, same bank pair
        logic [5:0] t_rp;       // precharge -> idle
        logic [6:0] t_rda;      // read with auto-precharge  -> idle
        logic [6:0] t_wra;      // write with auto-precharge -> idle
        logic [4:0] t_rref;     // between per-bank refreshes, and refresh -> activate elsewhere
        logic [8:0] t_rfc;      // refresh of a bank pair -> idle
        logic [8:0] t_refi;     // one bank pair is due every t_refi cycles
        logic [5:0] ref_max;    // bank-pair refreshes that may be late before they go first
        logic [7:0] idle;       // a read job without new words is closed after this time, a write job after 8 x
        logic [7:0] w_hi;       // a write phase starts when this many word pairs wait
        logic [7:0] w_len;      // longest write phase while reads wait, in word pairs, at least 1
        logic [7:0] r_len;      // word pairs that port R gets per read phase, however many writes wait
        logic [7:0] w_age;      // closed write jobs wait no longer than this for a write phase, in 16 cycles
        logic [4:0] r_burst;    // word pairs of port R before port K is asked again
        logic [7:0] k_share;    // part of the word pairs guaranteed to port K, in 1/256; a lonely word counts like a pair
        logic       w_ilv;      // alternate writes between two rows (two stack IDs)
    } hbm_cfg_t;

    // Row job: consecutive words inside one row of a bank pair
    typedef struct packed {
        logic              v;       // not finished
        logic              rdy;     // bank and row known, nothing older in the way
        logic              act;     // owns its bank pair
        logic              sealed;  // no more words will join
        logic [OFF_W-1:0]  first;
        logic [OFF_W-1:0]  last;
        logic [PB_W-1:0]   pb;
        logic [ROW_W-1:0]  row;
    } job_t;

    // The same for port K: requests for up to four 4 KiB blocks of one row
    typedef struct packed {
        logic                v;
        logic                rdy;
        logic                act;
        logic                whole; // opened for all words of a block
        logic [1:0]          m;     // bank groups in which the row is opened; no request of the job needs another
        logic [2**BLK_W-1:0] blk;   // blocks with a request that is still to be read
        logic [PB_W-1:0]     pb;
        logic [ROW_W-1:0]    row;
    } kjob_t;

    typedef enum logic [1:0] {SRC_W, SRC_R, SRC_K} src_e;

    // (a + b) modulo 3 for a, b below 3
    function automatic logic [1:0] add_mod3(input logic [1:0] a, input logic [1:0] b);
        case ({a, b})
            4'b0000, 4'b0110, 4'b1001: return 2'd0;
            4'b0001, 4'b0100, 4'b1010: return 2'd1;
            default:                   return 2'd2;
        endcase
    endfunction

    // Place of a 16 KiB chunk (word address / 64) in the stack: stack IDs take turns, then
    // banks, then rows, so neighbours in address are never in the same bank pair.
    // Three stack IDs need a division by 3. Long division in base 4, but because 4 = 1 modulo 3
    // the remainder in front of every digit is a digit sum: a prefix network instead of a chain.
    function automatic logic [PB_W+ROW_W-1:0] chunk_place(input logic [19:0] ch, input int n_sid);
        localparam int ND = 10;                         // digits
        logic [ND:0][1:0] r;                            // r[i]: digits i and above, modulo 3
        logic [19:0]      q;
        logic [1:0]       s;
        r[ND] = 2'd0;
        for (int i = 0; i < ND; i++) r[i] = ch[2*i +: 2] == 2'd3 ? 2'd0 : ch[2*i +: 2];
        for (int d = 1; d < ND; d = 2 * d)
            for (int i = 0; i + d < ND; i++) r[i] = add_mod3(r[i], r[i+d]);
        case (n_sid)
            1:       begin q = ch;               s = 2'd0; end
            2:       begin q = {1'b0, ch[19:1]}; s = {1'b0, ch[0]}; end
            4:       begin q = {2'b0, ch[19:2]}; s = ch[1:0]; end
            default: begin
                for (int i = 0; i < ND; i++) begin
                    logic [3:0] part;                   // remainder x 4 + digit, below 12
                    part = {r[i+1], ch[2*i +: 2]};
                    q[2*i +: 2] = part < 4'd3 ? 2'd0 : part < 4'd6 ? 2'd1 : part < 4'd9 ? 2'd2 : 2'd3;
                end
                s = r[0];
            end
        endcase
        return {s, q[BA_W-1:0], q[BA_W +: ROW_W]};
    endfunction

    // Event counters, 32 bits, free running
    typedef struct packed {
        logic [31:0] w_pair;    // word pairs written
        logic [31:0] r_pair;    // word pairs read for port R
        logic [31:0] k_pair;    // word pairs read for port K
        logic [31:0] half;      // of these: pairs with one word only
        logic [31:0] act;       // bank pairs or single banks activated, one operation each
        logic [31:0] pre;       // bank pairs closed by a precharge command
        logic [31:0] refr;      // bank pairs refreshed
        logic [31:0] ref_late;  // refreshes that had to go first
        logic [31:0] turn;      // changes from reading to writing
        logic [31:0] empty;     // cycles without a word pair to send
        logic [31:0] full;      // cycles a word pair waited for room in a return buffer
    } hbm_stat_t;
endpackage
