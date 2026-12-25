// ucie_adapter_pkg: formats, codes and small functions of the UCIe die-to-die adapter.
//
// Every constant that comes from outside stands here and nowhere else. Where it comes from:
//   [doc] a document or code that can be read (named at the constant)
//   [mem] from memory of the UCIe specification, NOT checked against the document:
//         correct it here, the rest of the adapter follows
//   [own] our own choice
//
// The layout of the sideband packets, their parity and the message codes are taken from
// the UCIe generator of UC Berkeley, github.com/ucb-bar/ucie, commit 179eb1a,
// scala/src/uciedigital/sideband/objects/SidebandMessageEncodings.scala and SidebandParity.scala:
//   Copyright (c) 2026, The Regents of the University of California (Regents)
//   BSD 3-Clause License, see third_party/ucb-ucie/LICENSE
`default_nettype none
package ucie_adapter_pkg;

    // ------------------------------------------------------------------ flit format 6
    // 256 bytes = two halves of 128. Bytes 0-1 header, 126-127 and 254-255 CRC, the other
    // 250 belong to the protocol layer.
    // [doc] HBF specification 5.1.1.3 (adapter writes header and one CRC per 128 bytes);
    //       byte positions: header comments of AOU_RX_CORE.sv and AOU_TX_CORE.sv
    localparam int FLIT_W   = 2048;
    localparam int HALF_W   = 1024;
    localparam int HDR_W    = 16;
    localparam int CRC_W    = 16;
    localparam int BODY_W   = HALF_W - CRC_W;           // what one CRC covers: 126 bytes
    localparam int PAY0_W   = BODY_W - HDR_W;           // useful bits of the first half (124 bytes)
    localparam int PAY_W    = PAY0_W + BODY_W;          // useful bits of a flit (250 bytes)
    localparam int KEEP_W   = PAY_W + 2 * CRC_W;        // what the retry buffer keeps of a flit

    function automatic logic [PAY_W-1:0] flit_payload(input logic [FLIT_W-1:0] f);
        return {f[HALF_W +: BODY_W], f[HDR_W +: PAY0_W]};
    endfunction
    function automatic logic [FLIT_W-1:0] flit_build(input logic [HDR_W-1:0] h, input logic [PAY_W-1:0] p,
                                                     input logic [CRC_W-1:0] c0, input logic [CRC_W-1:0] c1);
        return {c1, p[PAY0_W +: BODY_W], c0, p[0 +: PAY0_W], h};
    endfunction

    // ------------------------------------------------------------------ flit header
    // byte 0 = {protocol identifier[1:0], stack, 0, S[7:4]}, byte 1 = {kind[1:0], 0, 0, S[3:0]}  [mem]
    localparam logic [1:0] PID_NOP  = 2'b00;            // [doc] AoU MAS, "NOP Flits" (UCIe r3.0 table 3-5)
    localparam logic [1:0] PID_DATA = 2'b11;            // [doc] what the AoU core sends (AOU_TX_CORE.sv, "flit header")
    typedef enum logic [1:0] {
        K_EXPL = 2'b00,                                 // [mem] S is the number of this flit
        K_ACK  = 2'b01,                                 // [mem] S is the last good flit
        K_NAK  = 2'b10                                  // [mem] the same, and everything behind it is wanted again
    } kind_t;
    function automatic logic [HDR_W-1:0] hdr_build(input logic [1:0] pid, input logic [1:0] kind, input logic [7:0] s);
        return {kind, 2'b00, s[3:0], pid, 2'b00, s[7:4]};
    endfunction
    function automatic logic [1:0] hdr_pid(input logic [HDR_W-1:0] h);  return h[7:6];           endfunction
    function automatic logic [1:0] hdr_kind(input logic [HDR_W-1:0] h); return h[15:14];         endfunction
    function automatic logic [7:0] hdr_num(input logic [HDR_W-1:0] h);  return {h[3:0], h[11:8]}; endfunction

    // ------------------------------------------------------------------ flit numbers
    // [mem] 8 bits, 1..255 and then 1 again, 0 is not a number; at most 127 flits on the way
    localparam logic [7:0] SEQ_FIRST   = 8'd1;
    localparam logic [7:0] SEQ_LAST    = 8'd255;
    localparam int         MAX_UNACKED = 127;
    function automatic logic [7:0] seq_next(input logic [7:0] n);
        return n == SEQ_LAST ? SEQ_FIRST : n + 8'd1;
    endfunction
    // steps from b forward to a (0..254)
    function automatic logic [7:0] seq_dist(input logic [7:0] a, input logic [7:0] b);
        return a >= b ? a - b : a - b - 8'd1;
    endfunction

    // ------------------------------------------------------------------ CRC
    // [mem] x^16 + x^15 + x^2 + 1, start value 0, not inverted. Bit b of byte i of a half stands
    // for x^(8i+b); bytes 126 and 127 count as zero. Low byte of the CRC goes first (byte 126).
    localparam logic [15:0] CRC_POLY = 16'h8005;
    // [own] the number of the flit takes the place of the zero byte 126 in the calculation (it is not sent)
    localparam int NUM_POS = BODY_W;
    localparam int NUM_W   = 8;

    typedef logic [CRC_W-1:0][BODY_W-1:0] crc_rows_t;
    typedef logic [CRC_W-1:0][NUM_W-1:0]  num_rows_t;
    typedef logic [CRC_W-1:0][CRC_W-1:0]  syn_rows_t;

    // The CRC as 16 parities over fixed sets of bits: one balanced tree per CRC bit instead of a
    // chain as long as the message. rows[j][i] = coefficient of x^j in x^(i+16) mod P.
    function automatic crc_rows_t crc_rows();
        logic [15:0] r;
        crc_rows_t   m;
        r = CRC_POLY;                                   // x^16 mod P
        for (int y = 0; y < BODY_W / 8; y++)
            for (int b = 0; b < 8; b++) begin
                for (int j = 0; j < CRC_W; j++) m[j][8*y + b] = r[j];
                r = {r[14:0], 1'b0} ^ (r[15] ? CRC_POLY : 16'h0);
            end
        return m;
    endfunction
    function automatic num_rows_t num_rows();
        logic [15:0] r;
        num_rows_t   m;
        r = CRC_POLY;
        for (int y = 0; y < NUM_POS / 8; y++)
            for (int b = 0; b < 8; b++) r = {r[14:0], 1'b0} ^ (r[15] ? CRC_POLY : 16'h0);
        for (int b = 0; b < NUM_W; b++) begin
            for (int j = 0; j < CRC_W; j++) m[j][b] = r[j];
            r = {r[14:0], 1'b0} ^ (r[15] ? CRC_POLY : 16'h0);
        end
        return m;
    endfunction
    localparam crc_rows_t CRC_ROWS = crc_rows();
    localparam num_rows_t NUM_ROWS = num_rows();

    function automatic logic [CRC_W-1:0] crc_body(input logic [BODY_W-1:0] d);
        for (int j = 0; j < CRC_W; j++) crc_body[j] = ^(d & CRC_ROWS[j]);
    endfunction
    function automatic logic [CRC_W-1:0] crc_hdr(input logic [HDR_W-1:0] h);
        for (int j = 0; j < CRC_W; j++) crc_hdr[j] = ^(h & CRC_ROWS[j][HDR_W-1:0]);
    endfunction
    function automatic logic [CRC_W-1:0] crc_num(input logic [NUM_W-1:0] n);
        for (int j = 0; j < CRC_W; j++) crc_num[j] = ^(n & NUM_ROWS[j]);
    endfunction

    // The way back: an undamaged flit leaves the remainder crc_num(n). Elimination on [NUM_ROWS | 1]
    // gives 8 rows that read n and 8 rows that are 0 for every number, whatever the polynomial.
    function automatic syn_rows_t num_solve();
        num_rows_t        a;
        syn_rows_t        t;
        logic [NUM_W-1:0] ar;
        logic [CRC_W-1:0] tr;
        a = NUM_ROWS;
        for (int r = 0; r < CRC_W; r++) t[r] = CRC_W'(1) << r;
        for (int c = 0; c < NUM_W; c++) begin
            for (int r = CRC_W - 1; r > c; r--)
                if (a[r][c] && !a[c][c]) begin          // bring a row with this bit up
                    ar = a[c]; a[c] = a[r]; a[r] = ar;
                    tr = t[c]; t[c] = t[r]; t[r] = tr;
                end
            for (int r = 0; r < CRC_W; r++)
                if (r != c && a[r][c]) begin
                    a[r] = a[r] ^ a[c];
                    t[r] = t[r] ^ t[c];
                end
        end
        return t;
    endfunction
    localparam syn_rows_t NUM_SOLVE = num_solve();
    function automatic logic [NUM_W-1:0] num_read(input logic [CRC_W-1:0] rem);
        for (int b = 0; b < NUM_W; b++) num_read[b] = ^(rem & NUM_SOLVE[b]);
    endfunction
    function automatic logic num_valid(input logic [CRC_W-1:0] rem);
        num_valid = 1'b1;
        for (int b = NUM_W; b < CRC_W; b++) if (^(rem & NUM_SOLVE[b])) num_valid = 1'b0;
    endfunction

    // ------------------------------------------------------------------ states at FDI and RDI
    // [doc] AOU_FDI_BRINGUP_CTRL.sv (UCIe r1.1 table 8-1). A request of 0 means "no request".
    localparam logic [3:0] ST_RESET = 4'h0, ST_ACTIVE = 4'h1, ST_LINKERROR = 4'hA, ST_RETRAIN = 4'hB;
    // Active after a refused wish for L1 or L2: all rules of Active hold (Berkeley AdapterLSM.scala). L1 is 4'h4, L2 4'h8.
    localparam logic [3:0] ST_PMNAK = 4'h3, ST_LINKRESET = 4'h9, ST_DISABLED = 4'hC;

    // ------------------------------------------------------------------ sideband packets
    // [doc] Berkeley, see the top. Header: opcode [4:0], code [21:14], srcid [31:29], subcode [39:32],
    // info [55:40], dstid [58:56], parity of [61:0] in [62], parity of the data in [63].
    localparam int         SB_CREDITS  = 4;             // [doc] brief: four whole packets each way after reset
    localparam logic [4:0] SB_MSG      = 5'b10010;
    localparam logic [4:0] SB_MSG_DATA = 5'b11011;
    localparam logic [2:0] SB_ID_D2D   = 3'b001;        // bit 2 of dstid: the other die
    localparam logic [7:0] SB_ADVCAP   = 8'h01, SB_REQ = 8'h03, SB_RSP = 8'h04, SB_VENDOR = 8'hFF;
    localparam logic [7:0] SB_SUB_CAP  = 8'h00, SB_SUB_ACTIVE = 8'h01;
    localparam logic [7:0] SB_SUB_L1   = 8'h04, SB_SUB_L2 = 8'h08, SB_SUB_PMNAK = 8'h02;    // wish for a power state; its refusal
    localparam logic [7:0] SB_PARITY_REQ = 8'h07, SB_PARITY_RSP = 8'h08;                    // link test with parity while running ...
    localparam logic [7:0] SB_SUB_PARITY = 8'h00, SB_SUB_PARITY_NAK = 8'h01;                // ... and its refusal
    // [doc] Berkeley UcieTiming.scala: a wish for L1 or L2 is refused 1 us after it at the earliest, 2 us at the latest.
    // Cycles at 1 GHz; with a slower clock it takes longer, and the partner has 8 ms of patience.
    localparam int          PMNAK_WAIT    = 1000;
    localparam logic [15:0] SB_INFO_STALL = 16'hFFFF;   // "not yet": only restarts the partner's time limit
    // vendor-defined message of ours: this subcode, and no vendor number, because we have none
    localparam logic [7:0]  SB_SUB_OURS   = 8'h51;      // [own]
    localparam int          SB_BIT_NUMCRC = 0;          // [own] info bit: sender of this understands numbered flits
    localparam int          SB_BIT_WANT   = 1;          // [own] info bit: your capabilities have not reached me yet

    // capabilities in the data of AdvCap.Adapter
    localparam logic [63:0] CAP_STREAMING = 64'h1 << 4; // [doc] Berkeley D2DAdapter.scala
    localparam logic [63:0] CAP_STACK0    = 64'h1 << 7; // [doc] Berkeley D2DAdapter.scala
    localparam logic [63:0] CAP_RETRY     = 64'h1 << 5; // [mem]
    localparam logic [63:0] CAP_FORMAT6   = 64'h1 << 27;// [mem] latency-optimised 256 bytes with optional bytes
    localparam logic [63:0] CAP_NEEDED    = CAP_STREAMING | CAP_STACK0 | CAP_RETRY | CAP_FORMAT6;

    function automatic logic [63:0] sb_header(input logic [4:0] op, input logic [7:0] code, input logic [7:0] sub,
                                              input logic [15:0] info, input logic [63:0] data);
        logic [61:0] h;
        h        = '0;
        h[4:0]   = op;
        h[21:14] = code;
        h[31:29] = SB_ID_D2D;
        h[39:32] = sub;
        h[55:40] = info;
        h[58:56] = SB_ID_D2D | 3'b100;
        return {^data, ^h, h};
    endfunction
    // packets that bring 64 bits of data behind the header
    function automatic logic sb_has_data(input logic [4:0] op);
        case (op)
            5'b00001, 5'b00011, 5'b00101, 5'b01001, 5'b01011, 5'b01101,     // writes
            5'b10001, 5'b11001, 5'b11000, 5'b11011: return 1'b1;            // completions, messages
            default:                                return 1'b0;
        endcase
    endfunction

    // ------------------------------------------------------------------ why a link was given up
    typedef enum logic [2:0] {
        E_NONE = 3'd0,
        E_PHY  = 3'd1,                                  // training error, or LinkError at the RDI
        E_PROT = 3'd2,                                  // the protocol layer asked for it
        E_CAP  = 3'd3,                                  // the partner cannot do what we need
        E_TIME = 3'd4,                                  // no answer over the sideband
        E_RETRY = 3'd5,                                 // repeats and retraining did not help
        E_PART = 3'd6                                   // the partner alone was reset
    } cause_t;
endpackage
`default_nettype wire
