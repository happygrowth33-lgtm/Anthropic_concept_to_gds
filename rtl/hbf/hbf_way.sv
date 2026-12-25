// Registers on the long ways between the blocks of the channel strip: a wire of more than about 600 um does not reach the next
// register within a cycle of 1 ns.
//
// hbf_way      N registers, without a reset: hbf_rst_way holds the blocks in reset for some cycles more, and by then the registers
//              here have got what comes out of a block in reset
// hbf_way_vr   one stage for a valid/ready pair: both directions leave a register, one word per cycle passes
// hbf_way_req  a request that stands until its answer (sb_*, ao_*), over N registers in each direction. The answer is one cycle long,
//              as at the block that gives it, and the next request may follow in the cycle after it
// hbf_rst_way  reset of one block at the end of a long way. It begins at once, also without a clock, and ends N cycles after rst_n.
//              Every block has a chain of its own, all of the same length, so all of them begin in the same cycle. Register i of the chain
//              may see the end of rst_n up to i cycles late, for nothing but zeros comes from the registers before it so early
//              (multicycle path in the constraints of the strip)
// hbf_way_open one copy of "the gate is open" at the pins that it gates
//
// The layout keeps hbf_rst_way and hbf_way_open as modules (SYNTH_KEEP_MODULES): equal copies must not become one.
`default_nettype none
module hbf_way #(
    parameter int W = 1,
    parameter int N = 1
) (
    input  wire             clk,
    input  wire  [W-1:0]    d,
    output logic [W-1:0]    q
);
    logic [N:0][W-1:0] s;
    assign s[0] = d;
    assign q    = s[N];
    for (genvar i = 0; i < N; i++) begin : g
        always_ff @(posedge clk) s[i+1] <= s[i];
    end
endmodule

module hbf_rst_way #(
    parameter int N = 5                         // more than registers stand in any hbf_way
) (
    input  wire             clk,
    input  wire             rst_n,
    output logic            q
);
    logic [N-2:0] s;                            // apart from q, which is a reset and nothing else
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {q, s} <= '0;
        else        {q, s} <= {s, 1'b1};
endmodule

module hbf_way_open (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             d,
    output logic            q
);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) q <= 1'b0;
        else        q <= d;
endmodule

module hbf_way_vr #(
    parameter int W = 1
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             i_valid,
    output logic            i_ready,
    input  wire  [W-1:0]    i_data,
    output logic            o_valid,
    input  wire             o_ready,
    output logic [W-1:0]    o_data
);
    // hbf_fifo has registers only behind its pointers; here every wire that leaves comes straight out of a flip-flop
    logic           more;                       // a second word waits
    logic [W-1:0]   next;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            o_valid <= 1'b0;
            more    <= 1'b0;
            i_ready <= 1'b0;
        end else if (o_ready || !o_valid) begin
            o_valid <= more || (i_valid && i_ready);
            more    <= 1'b0;
            i_ready <= 1'b1;
        end else begin
            more    <= more || (i_valid && i_ready);
            i_ready <= !more && !(i_valid && i_ready);
        end
    always_ff @(posedge clk) begin
        if (o_ready || !o_valid) o_data <= more ? next : i_data;
        if (!more)               next   <= i_data;
    end
endmodule

module hbf_way_req #(
    parameter int QW = 1,
    parameter int AW = 1,
    parameter int N  = 1                        // registers on the way, besides the one at each end
) (
    input  wire             clk,
    input  wire             s_rst_n,            // one reset for each end, both end in the same cycle
    input  wire             d_rst_n,
    input  wire             s_valid,            // stands with s_q until s_ack
    input  wire  [QW-1:0]   s_q,
    output logic            s_ack,              // one cycle, with s_a
    output logic [AW-1:0]   s_a,
    output logic            d_valid,
    output logic [QW-1:0]   d_q,
    input  wire             d_ack,
    input  wire  [AW-1:0]   d_a
);
    // A request and its answer are told by the change of a level each, so nothing depends on the length of the way.
    logic           q_t, q_n, q_o, a_t, a_n, a_o, busy;
    logic [QW-1:0]  q_d, q_e;
    logic [AW-1:0]  a_d, a_e;
    hbf_way #(.W(1 + QW), .N(N)) u_q (.clk, .d({q_t, q_d}), .q({q_n, q_e}));
    hbf_way #(.W(1 + AW), .N(N)) u_a (.clk, .d({a_t, a_d}), .q({a_n, a_e}));
    always_ff @(posedge clk or negedge s_rst_n)     // the side that asks
        if (!s_rst_n) begin
            q_t <= 1'b0; busy <= 1'b0; a_o <= 1'b0; s_ack <= 1'b0;
        end else begin
            s_ack <= 1'b0;
            a_o   <= a_n;
            if (s_valid && !busy && !s_ack) begin
                q_t  <= !q_t;
                busy <= 1'b1;
            end else if (a_n != a_o) begin
                s_ack <= 1'b1;
                busy  <= 1'b0;
            end
        end
    always_ff @(posedge clk or negedge d_rst_n)     // the side that answers
        if (!d_rst_n) begin
            a_t <= 1'b0; q_o <= 1'b0; d_valid <= 1'b0;
        end else begin
            q_o <= q_n;
            if (q_n != q_o) d_valid <= 1'b1;
            else if (d_valid && d_ack) begin
                d_valid <= 1'b0;
                a_t     <= !a_t;
            end
        end
    always_ff @(posedge clk) begin
        if (s_valid && !busy) q_d <= s_q;
        if (a_n != a_o)       s_a <= a_e;
        if (q_n != q_o)       d_q <= q_e;
        if (d_valid && d_ack) a_d <= d_a;
    end
endmodule
`default_nettype wire
