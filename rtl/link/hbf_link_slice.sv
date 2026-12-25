// hbf_link_slice: register slice for one valid/ready channel.
//
// Both directions are registered, so no path runs through the module, and it
// still passes one word per cycle: a second entry catches the word that arrives
// in the cycle in which the output stalls.
`default_nettype none
module hbf_link_slice #(
    parameter int W = 8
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
    logic         s_valid;                      // the second entry holds a word
    logic [W-1:0] s_data;
    logic         go;                           // the output register may take a word
    assign i_ready = !s_valid;
    assign go      = o_ready || !o_valid;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            o_valid <= 1'b0;
            s_valid <= 1'b0;
        end else begin
            if (go) o_valid <= i_valid || s_valid;
            s_valid <= !go && (i_valid || s_valid);
        end

    always_ff @(posedge clk) begin
        if (go)                              o_data <= s_valid ? s_data : i_data;
        if (!go && i_valid && !s_valid)      s_data <= i_data;
    end
endmodule
`default_nettype wire
