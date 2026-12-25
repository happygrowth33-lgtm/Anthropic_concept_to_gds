// Checks for one valid/ready stage that keeps the order: a FIFO, a register slice, a chain of them.
//
// One word is marked on its way in; which one is left open, so what is shown for it holds for every word. `ahead`
// counts the words that stand before it. It has to come out unchanged when they are gone, not earlier, not later.
// That covers order, loss, doubling and changed data at once.
`default_nettype none
module stream_check #(
    parameter int W   = 1,
    parameter int MAX = 2                       // words that fit
) (
    input wire          clk, rst_n,
    input wire          i_valid, i_ready, o_valid, o_ready,
    input wire  [W-1:0] i_data, o_data,
    output logic [15:0] held,                   // words inside
    output logic        m_v,                    // the marked word is inside
    output logic [15:0] ahead,
    output logic [W-1:0] m_d
);
    logic         mark;                         // open: no driver
    logic         seen, was, stay;              // reset has been; one cycle later
    logic [W-1:0] last;
    initial seen = 1'b0;
    wire          in  = i_valid && i_ready, out = o_valid && o_ready;

    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            held <= '0; m_v <= 1'b0; ahead <= '0; stay <= 1'b0; was <= 1'b0;
        end else begin
            held <= held + 16'(in) - 16'(out);
            if (in && mark && !m_v) begin
                m_v   <= 1'b1;
                ahead <= held - 16'(out);
            end else if (m_v && out) begin
                if (ahead == '0) m_v <= 1'b0;
                else             ahead <= ahead - 16'd1;
            end
            stay <= o_valid && !o_ready;
            was  <= 1'b1;
        end
    always_ff @(posedge clk) begin
        if (in && mark && !m_v) m_d <= i_data;
        last <= o_data;
    end

    always @(posedge clk) begin
        if (!seen) r_reset: assume (!rst_n);
        if (seen && rst_n) begin
            a_room:   assert (held <= 16'(MAX));                                // never more than fit
            a_made:   assert (!o_valid || held != '0);                          // nothing comes out that did not go in
            a_order:  assert (!(m_v && ahead == '0 && o_valid) || o_data == m_d);
            a_inside: assert (!m_v || ahead < held);
            a_stands: assert (!stay || (o_valid && o_data == last));            // an offer is not taken back
            c_full:   cover (held == 16'(MAX) && m_v && ahead == 16'(MAX - 1));
            c_out:    cover (m_v && ahead == '0 && out && was);
        end
    end
endmodule
`default_nettype wire
