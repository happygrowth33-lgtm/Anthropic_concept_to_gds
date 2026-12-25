// hbf_blk_eng, steps that answer a question of the registers: the question stands until it is answered (hbf_csr asserts the same, a_bm).
// If it were taken back, the count of the 16 bits would begin anew, and the step would not end.
`default_nettype none
module blk_ask_props (
    input wire clk, bm_req, bm_ack
);
    logic asked;
    initial asked = 1'b0;
    always_ff @(posedge clk) asked <= bm_req && !bm_ack;
    always @(posedge clk) begin
        r_bm: assume (!asked || bm_req);
        c_bm: cover (bm_ack);
    end
endmodule
bind hbf_blk_eng blk_ask_props u_ask (.*);
`default_nettype wire
