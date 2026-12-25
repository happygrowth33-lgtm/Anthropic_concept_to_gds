// attn_load: brings operand words to the RAMs of the rows.
//
// A row writes its running sums through the same wires, in the five-cycles-late echo of
// every beat of a value pass. A shift register remembers which of the last beats these
// were; a word for a row that is about to write waits until its value pass is over.
`default_nettype none
module attn_load import attn_pkg::*; #(
    parameter int ROWS = 128,
    parameter int GN   = 8,                     // rows of a group (attn_group); the bus has a register in each group
    localparam int R_W = $clog2(ROWS),
    localparam int NGR = (ROWS + GN - 1) / GN
) (
    input  wire                             clk,
    input  wire                             rst_n,
    input  wire                             x_valid,
    output logic                            x_ready,
    input  wire                             x_bank,
    input  wire  [R_W-1:0]                  x_row,
    input  wire  [XA_W-1:0]                 x_addr,
    input  wire  [NM*8-1:0]                 x_data,
    input  wire                             vbeat,      // a beat of a value pass is at row 0's input
    output logic [1:0]                      pend,       // words for this bank still on their way
    output logic                            ld_v,       // into the register of the first group
    output logic                            ld_bank,
    output logic [R_W-1:0]                  ld_row,
    output logic [XA_W-1:0]                 ld_addr,
    output logic [NM*8-1:0]                 ld_data
);
    // Beat at row 0 in cycle c: row r writes in cycle c + r + WB. A word that leaves the
    // first register in cycle t is written in cycle t + 1 by group 0, in t + 1 + g by group g.
    localparam int WB = 5;
    logic [ROWS+WB-3:0] late;                   // [i]: vbeat i + 1 cycles ago
    logic               q_v, q_bank, go;
    logic [R_W-1:0]     q_row;
    logic [XA_W-1:0]    q_addr;
    logic [NM*8-1:0]    q_data;
    // Looked up a cycle ahead: what goes to the first group comes out of registers.
    function automatic logic clear(input logic [R_W-1:0] r);
        clear = !late[(R_W+1)'(r) + (R_W+1)'(WB - 3) - (R_W+1)'(int'(r) / GN)];
    endfunction
    logic [NGR-1:0][1:0] fly;                   // banks of the words that are under way or being written
    logic [1:0]          any;
    always_comb begin
        any = '0;
        for (int g = 0; g < NGR; g++) any |= fly[g];
    end
    assign x_ready = !q_v || go;
    assign pend    = {q_v && q_bank, q_v && !q_bank} | any;
    assign ld_v    = go;
    assign {ld_bank, ld_row, ld_addr, ld_data} = {q_bank, q_row, q_addr, q_data};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            late  <= '0;
            q_v   <= 1'b0;
            go    <= 1'b0;
            fly   <= '0;
        end else begin
            late <= {late[ROWS+WB-4:0], vbeat};
            if (x_ready) q_v <= x_valid;
            go   <= x_ready ? x_valid && clear(x_row) : clear(q_row);
            fly <= (2*NGR)'({fly, go && q_bank, go && !q_bank});
        end
    always_ff @(posedge clk) if (x_ready && x_valid) {q_bank, q_row, q_addr, q_data} <= {x_bank, x_row, x_addr, x_data};
endmodule
`default_nettype wire
