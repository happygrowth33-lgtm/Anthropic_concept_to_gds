// The data path of a link, cut into slices: every select line has few loads, and synthesis and layout meet the same piece many times.
// No control in here: that lies in ss_port, gray_port and link_send.
`default_nettype none

// link_in: input queue for B bits, written with the clock that came with the words. Whoever reads makes sure that the word is old enough.
(* keep_hierarchy *)
module link_in #(
    parameter int B     = 128,
    parameter int DEPTH = 10,
    parameter bit LOOK  = 1'b0                  // second read port, for the header of the word that arrives
) (
    input  wire                 li_clk,
    input  wire  [DEPTH-1:0]    we,             // one hot, or 0
    input  wire  [B-1:0]        li_d,
    input  wire  [DEPTH-1:0]    rsel,           // one hot: head of the queue
    output logic [B-1:0]        r_d,
    input  wire  [DEPTH-1:0]    asel,
    output logic [B-1:0]        a_d
);
    logic [DEPTH-1:0][B-1:0] q;
    for (genvar i = 0; i < DEPTH; i++) begin : g_q
        always_ff @(posedge li_clk) if (we[i]) q[i] <= li_d;
    end
    always_comb begin
        r_d = '0;
        a_d = '0;
        for (int i = 0; i < DEPTH; i++) begin
            r_d |= {B{rsel[i]}} & q[i];
            if (LOOK) a_d |= {B{asel[i]}} & q[i];
        end
    end
endmodule

// link_out: output queue for B bits. Word 0 drives the wires, the others move up.
(* keep_hierarchy *)
module link_out #(
    parameter int B  = 128,
    parameter int OQ = 4
) (
    input  wire                 clk,
    input  wire  [OQ-1:0]       load,           // word i takes t_d
    input  wire  [OQ-1:0]       shift,          // word i takes word i + 1
    input  wire  [B-1:0]        t_d,
    output wire  [B-1:0]        lo_d
);
    logic [OQ:0][B-1:0] q;
    assign q[OQ] = '0;                          // nothing behind the last word
    for (genvar i = 0; i < OQ; i++) begin : g_q
        always_ff @(posedge clk) if (load[i] | shift[i]) q[i] <= shift[i] ? q[i+1] : t_d;
    end
    assign lo_d = q[0];
endmodule

// link_send: control of the output queue. The word in place 0 stands on the wires until the receiver has a place for it; lo_v is a register and
// says in which cycle it counts.
module link_send #(
    parameter int OQ = 4
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             t_valid,
    output wire             t_ready,
    input  wire             may,                // there is a credit that no word has taken yet
    output wire             use_cr,             // the word of the next cycle takes it
    output logic            lo_v,
    output logic [OQ-1:0]   load,
    output logic [OQ-1:0]   shift
);
    logic [OQ-1:0] occ, occ_s, occ_n;           // words in the queue as a row of ones: now, without the one that leaves, at the end of the cycle
    wire           push = t_valid & t_ready;
    assign t_ready = !occ[OQ-1];
    always_comb begin
        occ_s = lo_v ? occ >> 1 : occ;
        occ_n = push ? (occ_s << 1) | OQ'(1) : occ_s;
        load  = occ_n & ~occ_s;
        shift = {OQ{lo_v}} & (occ >> 1);
    end
    assign use_cr = occ_n[0] & may;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            occ  <= '0;
            lo_v <= 1'b0;
        end else begin
            occ  <= occ_n;
            lo_v <= use_cr;
        end
endmodule
// link_clk: the clock that goes with the words, low after the rising edge of clk, high after the falling one. It comes out of registers, so it leaves
// with the delays of its words: tree, register, wire. An inverter at the clock of the port would be early by the depth of the tree.
(* keep_hierarchy *)
module link_clk (
    input  wire             clk,
    input  wire             rst_n,              // no clock leaves before our own reset is released
    output wire             lo_clk
);
    logic rise, fall;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) rise <= 1'b0;
        else        rise <= ~fall;
    always_ff @(negedge clk) fall <= rise;      // no reset: the kit has no such register for the falling edge
    assign lo_clk = ~(rise ^ fall);
endmodule
`default_nettype wire
