// attn_load: brings operand words to the RAMs of the rows.
//
// A row writes its running sums through the same wires, in the five-cycles-late echo of
// every beat of a value pass. A shift register remembers which of the last beats these
// were; a word for a row that is about to write waits until its value pass is over.
`default_nettype none
module attn_load import attn_pkg::*; #(
    parameter int ROWS = 128,
    parameter int GR   = 32,                    // rows that share one copy of the bus registers
    localparam int R_W = $clog2(ROWS),
    localparam int NC  = (ROWS + GR - 1) / GR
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
    output logic [ROWS-1:0]                 ld_we,
    output logic [NC-1:0]                   ld_bank,
    output logic [NC-1:0][XA_W-1:0]         ld_addr,
    output logic [NC-1:0][NM*8-1:0]         ld_data
);
    // Beat at row 0 in cycle c: row r writes in cycle c + r + WB. A word that leaves the
    // first register in cycle t is written in cycle t + 1.
    localparam int WB = 5;
    logic [ROWS+WB-3:0] late;                   // [i]: vbeat i + 1 cycles ago
    logic               q_v, q_bank, go;
    logic [R_W-1:0]     q_row;
    logic [XA_W-1:0]    q_addr;
    logic [NM*8-1:0]    q_data;
    assign go      = q_v && !late[(R_W+1)'(q_row) + (R_W+1)'(WB - 2)];
    logic [1:0]         w_bank;                 // bank written in this cycle
    assign x_ready = !q_v || go;
    assign pend    = {q_v && q_bank, q_v && !q_bank} | w_bank;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            late  <= '0;
            q_v   <= 1'b0;
            ld_we <= '0;
            w_bank <= '0;
        end else begin
            late <= {late[ROWS+WB-4:0], vbeat};
            if (x_ready) q_v <= x_valid;
            ld_we  <= go ? ROWS'(1) << q_row : '0;
            w_bank <= {go && q_bank, go && !q_bank};
        end
    always_ff @(posedge clk) begin
        if (x_ready && x_valid) {q_bank, q_row, q_addr, q_data} <= {x_bank, x_row, x_addr, x_data};
        for (int c = 0; c < NC; c++)
            if (go && int'(q_row) / GR == c) begin
                ld_bank[c] <= q_bank;
                ld_addr[c] <= q_addr;
                ld_data[c] <= q_data;
            end
    end
endmodule
`default_nettype wire
