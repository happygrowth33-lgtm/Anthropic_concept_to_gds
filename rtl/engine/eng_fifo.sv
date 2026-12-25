// eng_fifo: a few words in flip-flops. Ready and valid depend on the fill count alone.
`default_nettype none
module eng_fifo #(
    parameter int W  = 8,
    parameter int LG = 2
) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          i_valid,
    output logic         i_ready,
    input  wire  [W-1:0] i_data,
    output logic         o_valid,
    input  wire          o_ready,
    output logic [W-1:0] o_data
);
    logic [(1<<LG)-1:0][W-1:0] mem;
    logic [LG-1:0] wp, rp;
    logic [LG:0]   n;
    logic          put, get;
    assign i_ready = !n[LG];
    assign o_valid = n != '0;
    assign o_data  = mem[rp];
    assign put     = i_valid && i_ready;
    assign get     = o_valid && o_ready;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wp <= '0;
            rp <= '0;
            n  <= '0;
        end else begin
            if (put) wp <= wp + 1'b1;
            if (get) rp <= rp + 1'b1;
            n <= n + (LG+1)'(put) - (LG+1)'(get);
        end
    always_ff @(posedge clk) if (put) mem[wp] <= i_data;
endmodule
`default_nettype wire
