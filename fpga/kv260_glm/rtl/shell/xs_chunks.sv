// Chunk table: from "buffer offset" to the physical address of the board's memory, one entry per chunk of 2 MiB.
//
// A buffer of Linux is a list of 2 MiB pages that lie anywhere. Software writes one entry per page; the circuits only know offsets
// 0, 1, 2 ... into the list. An entry that was never written (or an offset behind the last entry) answers "not ok", so that no circuit
// can reach memory that Linux has not handed over.
//
// Two lookup ports, one for the reads and one for the writes. The answer stands in the cycle after the question.
// Plain subset, see README.md in this folder.
`default_nettype none
module xs_chunks #(
    parameter integer CHUNK_LG = 21,            // bytes per chunk, as a power of two
    parameter integer ENT_LG   = 8,             // entries, as a power of two
    parameter integer PA_W     = 40             // bits of a physical address
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire                         clear,          // forgets all entries
    input  wire                         we,
    input  wire  [ENT_LG-1:0]           wa,
    input  wire                         w_ok,           // 0 forgets this entry
    input  wire  [PA_W-CHUNK_LG-1:0]    w_base,
    input  wire  [31:CHUNK_LG]          a_idx,
    output logic                        a_ok,
    output logic [PA_W-CHUNK_LG-1:0]    a_base,
    input  wire  [31:CHUNK_LG]          b_idx,
    output logic                        b_ok,
    output logic [PA_W-CHUNK_LG-1:0]    b_base
);
    localparam integer N  = 1 << ENT_LG;
    localparam integer TW = 32 - CHUNK_LG;      // bits of a chunk number in a 32-bit offset

    (* ram_style = "distributed" *) logic [PA_W-CHUNK_LG-1:0] ram [0:N-1];
    logic [N-1:0]  ok;
    logic [TW-1:0] ai, bi;
    logic          a_in, b_in;

    assign ai   = a_idx;
    assign bi   = b_idx;
    assign a_in = (ai >> ENT_LG) == '0;
    assign b_in = (bi >> ENT_LG) == '0;

    always_ff @(posedge clk) begin
        if (we) ram[wa] <= w_base;
        a_base <= ram[ai[ENT_LG-1:0]];
        b_base <= ram[bi[ENT_LG-1:0]];
    end
    always_ff @(posedge clk)
        if (!rst_n) begin
            ok   <= '0;
            a_ok <= 1'b0;
            b_ok <= 1'b0;
        end else begin
            a_ok <= a_in && ok[ai[ENT_LG-1:0]];
            b_ok <= b_in && ok[bi[ENT_LG-1:0]];
            if (clear)   ok     <= '0;
            else if (we) ok[wa] <= w_ok;
        end
endmodule
`default_nettype wire
