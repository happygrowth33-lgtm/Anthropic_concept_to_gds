// hbf_sbreg_pkg: packets of the UCIe sideband that the registers and the interrupt of the HBF base die use
// (5.8 and table 14 of OCP HBF v0.7.0).
//
// At the RDI a packet is two words of 32 bits (header), or four (header, 64 bits of data; 32-bit data stand in
// the low half), low word first.
//
// Layout of the header, parities and status codes are taken from the UCIe generator of UC Berkeley,
// github.com/ucb-bar/ucie, commit 179eb1a, scala/src/uciedigital/sideband/objects/SidebandMessageEncodings.scala
// and d2dadapter/modules/SidebandMailboxController.scala:
//   Copyright (c) 2026, The Regents of the University of California (Regents)
//   BSD 3-Clause License, see third_party/ucb-ucie/LICENSE
// They were not compared with the UCIe specification itself, which is not at hand.
`default_nettype none
package hbf_sbreg_pkg;
    localparam int SB_CREDITS = 4;                      // whole packets each way after reset, as ucie_adapter_pkg
    localparam int SB_WORDS   = 4;                      // the longest packet

    // opcodes (table 14). Bit 3: 64 instead of 32 bits; bit 2: configuration space; bit 0: write
    localparam logic [4:0] SB_CPL      = 5'b10000;      // completion without data
    localparam logic [4:0] SB_CPL_32   = 5'b10001;
    localparam logic [4:0] SB_CPL_64   = 5'b11001;
    localparam logic [4:0] SB_MSG      = 5'b10010;      // message without data

    localparam logic [2:0] SB_SRC_D2D  = 3'b001;        // sent by the adapter level of a die
    localparam logic [2:0] SB_DST_REQ  = 3'b100;        // bit 2: the other die; its registers
    localparam logic [2:0] SB_DST_CPL  = 3'b101;        // the adapter level of the other die

    // status of a completion
    localparam logic [2:0] SC_OK       = 3'b000;
    localparam logic [2:0] SC_UR       = 3'b001;        // no such register, or a request that is not supported
    localparam logic [2:0] SC_CA       = 3'b100;        // the register exists, but its channel does not answer now
    localparam logic [2:0] SC_TIME     = 3'b110;        // ours, only at the requester: no completion came in time

    // addr[23:20] of every register of the protocol level (5.9.1, 5.9.2)
    localparam logic [3:0] SB_SPACE    = 4'hF;

    // The interrupt: a message without data with the code for vendors, this subcode (the adapter uses 51h) and
    // the level in bit 0 of its information. Table 14 also has an opcode "HBF Vendor Specific", 10011b. It is
    // unknown to UCIe, so a PHY cannot tell whether data follow; ucie_phy_pkg drops it.
    // Another subcode means nothing at all: a packet without data that puts the other side in order (hbf_sbreg_mux).
    localparam logic [7:0] SB_VENDOR   = 8'hFF;
    localparam logic [7:0] SB_SUB_IRQ  = 8'h48;
    localparam logic [7:0] SB_SUB_NONE = 8'h49;

    typedef struct packed {
        logic        dp;                                // [63] parity of the data
        logic        cp;                                // [62] parity of [61:0]
        logic        cr;                                // [61] completions carry a credit
        logic [1:0]  rsv2;                              // [60:59]
        logic [2:0]  dst;                               // [58:56]
        logic [23:0] addr;                              // [55:32] messages: {information, subcode}, completions: status in [2:0]
        logic [2:0]  src;                               // [31:29]
        logic [1:0]  rsv1;                              // [28:27]
        logic [4:0]  tag;                               // [26:22]
        logic [7:0]  be;                                // [21:14] messages: code
        logic [7:0]  rsv0;                              // [13:6]
        logic        ep;                                // [5] the data are known to be wrong
        logic [4:0]  op;                                // [4:0]
    } sb_hdr_t;

    function automatic logic sb_is_req(input logic [4:0] op);       // register request
        return !op[4] && (op[2:1] != 2'b11);
    endfunction
    function automatic logic sb_is_cpl(input logic [4:0] op);
        return op == SB_CPL || op == SB_CPL_32 || op == SB_CPL_64;
    endfunction
    function automatic logic sb_has_data(input logic [4:0] op);
        return (sb_is_req(op) && op[0]) || op == SB_CPL_32 || op == SB_CPL_64 || op == 5'b11000 || op == 5'b11011;
    endfunction
    // hbf_sbreg_mux has looked at the parity of the header, before it believes the opcode; this is the other one
    function automatic logic sb_data_ok(input logic [63:0] h, input logic [63:0] d);
        return (h[63] ^ (^d)) == 1'b0;
    endfunction
    // puts the parities into a header
    function automatic logic [63:0] sb_seal(input sb_hdr_t h, input logic [63:0] d);
        sb_hdr_t x;
        x    = h;
        x.dp = ^d;
        x.cp = ^{x.cr, x.rsv2, x.dst, x.addr, x.src, x.rsv1, x.tag, x.be, x.rsv0, x.ep, x.op};
        return x;
    endfunction
endpackage
`default_nettype wire
