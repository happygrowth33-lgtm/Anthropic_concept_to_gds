// What is sent, and what the wire makes of it. Everything goes in groups of 64 bits, two words each: a header, and behind some of them one group
// of data. The words that arrive are open. `hit`: this group is a header that was damaged so that its parity shows it (one bit, or any odd number);
// then nobody knows from the received opcode whether data follow (`more_free`). Data are open anyway, damaged or not.
`default_nettype none
module rev2_wire (
    input wire         clk, rst_n, vld, hit, more_free, may_hit,
    input wire  [31:0] word,
    input wire         has_data,                                // of the low word of this group, by the table of the packages
    output logic       half,                                    // the next word is the upper one
    output logic       data,                                    // this group is really data
    output logic       header,                                  // in the cycle of the upper word: this group is really a header, and undamaged
    output logic       plain                                    // ... and brings no data
);
    logic        seen, more_q, par;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    wire odd = par ^ (^word[30:0]);                             // parity of the 63 bits
    assign header = vld && half && !data && !hit;
    assign plain  = header && !more_q;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin half <= 1'b0; data <= 1'b0; par <= 1'b0; more_q <= 1'b0; end
        else if (vld) begin
            half <= !half;
            if (!half) begin par <= ^word; more_q <= has_data; end
            else       data <= !data && (hit ? more_free : more_q);
        end
    always @(posedge clk) if (seen && rst_n && vld && half && !data) begin
        r_sound: assume (odd == hit);
        r_other: assume (hit || word[26]);                      // bit 58 of every header: "of the other die"
    end
    always @(posedge clk) if (seen && rst_n) r_hit: assume (!hit || (vld && half && !data && may_hit));
endmodule
