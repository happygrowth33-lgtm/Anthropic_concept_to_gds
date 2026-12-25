// ucie_phy_pkg: numbers, codes and small functions of the logical PHY (UCIe-A x64).
//
// Everything that comes from UCIe stands here and nowhere else, so that it can be compared
// with the specification, which was not at hand. Origin of each group:
//   [B] read from the open UCIe stack of UC Berkeley, github.com/ucb-bar/ucie, commit 179eb1a3:
//       Copyright (c) 2026, The Regents of the University of California (Regents)
//       BSD 3-Clause License, see third_party/ucb-ucie/LICENSE
//   [M] from memory of the UCIe specification, not checked against the document
//   [O] own choice
`default_nettype none
package ucie_phy_pkg;
    localparam int LANES  = 64;                     // advanced package, x64
    localparam int REDS   = 4;                      // spare data lanes TRD_P[3:0] [M]
    localparam int HALF   = 32;                     // two spare lanes serve 32 data lanes [M]
    localparam int UI     = 32;                     // bits per lane and cycle: 32 GT/s at 1 GHz
    localparam int FLIT_W = LANES * UI;             // 256 bytes
    localparam int LANE_W = $clog2(LANES);

    typedef logic [UI-1:0]            word_t;       // bit 0 is the first on the wire
    typedef logic [LANES-1:0]         lanes_t;
    typedef logic [LANES-1:0][UI-1:0] block_t;

    // ---------------------------------------------------------------- valid lane [B]
    localparam word_t VLD_WORD = 32'h0F0F_0F0F;     // four ones, four zeros per 8 bits with data

    // ---------------------------------------------------------------- scrambler [B]
    // x^23 + x^21 + x^16 + x^8 + x^5 + x^2 + 1, one sequence for every lane number modulo 8.
    // The registers hold the next 32 bits of the sequence instead of the state: no logic is
    // left between them and the data.
    localparam int SEEDS  = 8;
    localparam int LFSR_W = 23;
    localparam logic [LFSR_W-1:0] LFSR_POLY = 23'h21_0125;
    localparam logic [SEEDS-1:0][LFSR_W-1:0] LFSR_SEED = {
        23'h1b_b807, 23'h02_77ce, 23'h19_cfc9, 23'h01_0f12, 23'h18_c0db, 23'h1e_c760, 23'h06_07bb, 23'h1d_bfbc};

    // the first 32 bits after the seed: Galois form, the bit that leaves at the top
    function automatic logic [SEEDS-1:0][UI-1:0] lfsr_first();
        logic [LFSR_W-1:0] s;
        for (int k = 0; k < SEEDS; k++) begin
            s = LFSR_SEED[k];
            for (int i = 0; i < UI; i++) begin
                lfsr_first[k][i] = s[LFSR_W-1];
                s = {s[LFSR_W-2:0], 1'b0} ^ (s[LFSR_W-1] ? LFSR_POLY : '0);
            end
        end
    endfunction
    localparam logic [SEEDS-1:0][UI-1:0] LFSR_FIRST = lfsr_first();

    // row k: the bits of this word whose sum is bit k of the next one
    // (o[n+23] = o[n+21] + o[n+16] + o[n+8] + o[n+5] + o[n+2] + o[n], used until only this word is left)
    function automatic logic [UI-1:0][UI-1:0] lfsr_jump();
        logic [2*UI-1:0][UI-1:0] r;
        r = '0;
        for (int i = 0; i < UI; i++) r[i][i] = 1'b1;
        for (int i = UI; i < 2*UI; i++)
            for (int t = 0; t < LFSR_W; t++)
                if (LFSR_POLY[t]) r[i] = r[i] ^ r[i - LFSR_W + t];
        lfsr_jump = r[2*UI-1:UI];
    endfunction
    localparam logic [UI-1:0][UI-1:0] LFSR_JUMP = lfsr_jump();

    function automatic word_t lfsr_next(input word_t w);
        for (int k = 0; k < UI; k++) lfsr_next[k] = ^(w & LFSR_JUMP[k]);
    endfunction

    // ---------------------------------------------------------------- bytes to lanes [B]
    // Byte i of every 64 goes to lane i, the four groups follow each other in time.
    function automatic block_t to_lanes(input logic [FLIT_W-1:0] d);
        for (int l = 0; l < LANES; l++)
            for (int s = 0; s < UI/8; s++) to_lanes[l][8*s +: 8] = d[8*(l + LANES*s) +: 8];
    endfunction
    function automatic logic [FLIT_W-1:0] to_bytes(input block_t w);
        for (int l = 0; l < LANES; l++)
            for (int s = 0; s < UI/8; s++) to_bytes[8*(l + LANES*s) +: 8] = w[l][8*s +: 8];
    endfunction

    // ---------------------------------------------------------------- training pattern [O]
    localparam int BURST   = 8;                     // words of the scrambler sequence, valid framed
    localparam int PERIOD  = 24;                    // then silence up to this many words
    localparam int GAP     = 4;                     // empty cycles that tell the receiver the burst is over

    // ---------------------------------------------------------------- lane repair [M]
    // Lane numbers that spare lanes TRD_P[3:0] stand in for, FFh: not used.
    typedef logic [REDS-1:0][7:0] map_t;
    localparam logic [7:0] SPARE = 8'hFF;
    // Logical lanes that moved one down (towards the even spare lane) and one up (towards the odd one).
    // First bad lane x of a half: lanes up to x move down; second bad lane y > x: lanes from y on move up.
    function automatic lanes_t moved_down(input map_t m);
        for (int l = 0; l < LANES; l++)
            moved_down[l] = m[2*(l/HALF)] != SPARE && l % HALF <= int'(m[2*(l/HALF)][4:0]);
    endfunction
    function automatic lanes_t moved_up(input map_t m);
        for (int l = 0; l < LANES; l++)
            moved_up[l] = m[2*(l/HALF) + 1] != SPARE && l % HALF >= int'(m[2*(l/HALF) + 1][4:0]);
    endfunction

    // ---------------------------------------------------------------- RDI states [B]
    localparam logic [3:0] RDI_RESET = 4'h0, RDI_ACTIVE = 4'h1, RDI_LINKERROR = 4'hA, RDI_RETRAIN = 4'hB;

    // ---------------------------------------------------------------- sideband packets [B]
    localparam int SB_W   = 64;                     // bits of a header and of the data behind it
    localparam int SB_GAP = 32;                     // bit-times of silence after each 64 bits
    localparam logic [SB_W-1:0] SB_CLOCK = 64'h5555_5555_5555_5555;     // pattern of SBINIT

    typedef struct packed {
        logic        dp;                            // even parity of the data
        logic        cp;                            // even parity of the header without dp
        logic        cr;
        logic [1:0]  z60;
        logic [2:0]  dst;
        logic [15:0] info;
        logic [7:0]  sub;
        logic [2:0]  src;
        logic [1:0]  z28;
        logic [4:0]  tag;
        logic [7:0]  code;
        logic [7:0]  z13;
        logic        ep;
        logic [4:0]  op;
    } sb_hdr_t;

    localparam logic [4:0] OP_MSG = 5'b10010, OP_MSG_D = 5'b11011;
    localparam logic [2:0] SB_PHY = 3'b010, SB_REMOTE = 3'b100;         // who, and "of the other die"

    // packets that carry 64 bits of data; 32-bit accesses fill them up with zeros
    function automatic logic sb_has_data(input logic [4:0] op);
        sb_has_data = op inside {5'b00001, 5'b00011, 5'b00101, 5'b01001, 5'b01011, 5'b01101,
                                 5'b10001, 5'b11001, 5'b11011, 5'b11000};
    endfunction
    // Can this be a header? The parity is even in half of all random numbers, and after a header with a
    // wrong bit the receiver may take data for the next header. Reserved bits are 0 in every format [M];
    // without data the bit for the parity of the data is 0 as well.
    function automatic logic sb_header_ok(input sb_hdr_t h);
        sb_header_ok = !(^h[SB_W-2:0]) && h.z13 == '0 && h.z28 == '0 && h.z60 == '0 && h.dst[2]
            && (sb_has_data(h.op) || (!h.dp && h.op inside {5'b00000, 5'b00010, 5'b00100, 5'b01000, 5'b01010, 5'b01100,
                                                            5'b10000, 5'b10010, 5'b10111}));
    endfunction

    // ---------------------------------------------------------------- messages of the PHY [B]
    typedef logic [15:0] msg_t;                     // {code, subcode}
    localparam msg_t M_OOR        = 16'h91_00;      // SBINIT out of reset, no answer
    localparam msg_t M_SBINIT     = 16'h95_01;      // SBINIT done
    localparam msg_t M_PARAM      = 16'hA5_00;      // MBINIT.PARAM configuration
    localparam msg_t M_CAL        = 16'hA5_02;
    localparam msg_t M_RCLK       = 16'hA5_04;      // MBINIT.REPAIRCLK result
    localparam msg_t M_RVAL       = 16'hA5_0A;      // MBINIT.REPAIRVAL result
    localparam msg_t M_RMB_APPLY  = 16'hA5_12;      // MBINIT.REPAIRMB apply repair
    localparam msg_t M_RMB_END    = 16'hA5_13;
    localparam msg_t M_TEST       = 16'h85_03;      // point test started by the transmitter, result per lane
    localparam msg_t M_SPEED      = 16'hB5_04;      // MBTRAIN.SPEEDIDLE done
    localparam msg_t M_VTC        = 16'hB5_09;      // MBTRAIN.VALTRAINCENTER done
    localparam msg_t M_REP_APPLY  = 16'hB5_1C;      // MBTRAIN.REPAIR apply repair
    localparam msg_t M_LINKSPEED  = 16'hB5_19;      // MBTRAIN.LINKSPEED done
    localparam msg_t M_PHYRETRAIN = 16'hC5_01;
    localparam msg_t M_TRAINERROR = 16'hE5_00;
    localparam msg_t M_RDI_ACTIVE    = 16'h01_01;
    localparam msg_t M_RDI_LINKERROR = 16'h01_0A;
    localparam msg_t M_RDI_RETRAIN   = 16'h01_0B;
    localparam logic [7:0] C_RDI_REQ = 8'h01, C_RDI_RSP = 8'h02;
    localparam logic [3:0] C_REQ = 4'h5, C_RSP = 4'hA;                  // low nibble of the training codes

    function automatic msg_t answer_to(input msg_t m);
        answer_to = {m[15:8] == C_RDI_REQ ? C_RDI_RSP : {m[15:12], C_RSP}, m[7:0]};
    endfunction
    localparam logic [15:0] INFO_SPEEDIDLE = 16'h0002;                  // PHYRETRAIN goes on in SPEEDIDLE
    localparam logic [15:0] INFO_CLK_OK    = 16'h000F;                  // REPAIRCLK: all four lanes good

    // MBINIT.PARAM: [3:0] highest rate, 5 = 32 GT/s; [9] the receiver needs a clock that runs on without data
    // (its last words come out of the alignment a few cycles after the valid lane has gone quiet); all others 0:
    // [8:4] swing, [10] clock phase, [12:11] module number, [14] feature extension of the sideband
    localparam logic [SB_W-1:0] PARAM = 64'h0000_0000_0000_0205;

    // ---------------------------------------------------------------- training states [B]
    localparam logic [4:0] LS_RESET = 5'h00, LS_SBINIT = 5'h01, LS_PARAM = 5'h02, LS_CAL = 5'h03,
                           LS_REPAIRCLK = 5'h04, LS_REPAIRVAL = 5'h05, LS_REPAIRMB = 5'h07,
                           LS_SPEEDIDLE = 5'h0A, LS_VALTRAINCENTER = 5'h0D, LS_LINKSPEED = 5'h13, LS_REPAIR = 5'h14,
                           LS_PHYRETRAIN = 5'h15, LS_LINKINIT = 5'h16, LS_ACTIVE = 5'h17, LS_TRAINERROR = 5'h18;

    // ---------------------------------------------------------------- analog front end [O]
    localparam logic [1:0] AFE_CAL = 2'd0;          // power up, PLL, impedance, 4 GT/s
    localparam logic [1:0] AFE_SPEED = 2'd1;        // go to 32 GT/s and centre clock, references, lanes
    localparam logic [1:0] AFE_AGAIN = 2'd2;        // centre again at 32 GT/s
    localparam int AFE_W = LANES + REDS + 1;        // one result per receiver: valid, spare lanes, data lanes
endpackage
`default_nettype wire
