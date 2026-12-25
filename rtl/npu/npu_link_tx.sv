// npu_link_tx: sender of a link whose other end is some registers away. A word leaves only if the FIFO there has a
// place for it; a place comes back with a pulse. Ready comes from a register, so does everything that leaves; with
// REG = 0 the word is in a register already and passes through.
`default_nettype none
module npu_link_tx #(
    parameter int W  = 8,
    parameter int LG = 4,                       // places at the other end; at least the cycles there and back
    parameter bit REG = 1
) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          i_valid,
    output logic         i_ready,
    input  wire  [W-1:0] i_data,
    output logic         v,
    output logic [W-1:0] d,
    input  wire          credit
);
    logic [LG:0] n, n_next;                     // places
    assign n_next = n - (LG+1)'(i_valid && i_ready) + (LG+1)'(credit);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            n       <= (LG+1)'(1 << LG);
            i_ready <= 1'b0;
        end else begin
            n       <= n_next;
            i_ready <= n_next != '0;
        end
    if (REG) begin : reg_
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) v <= 1'b0;
            else        v <= i_valid && i_ready;
        always_ff @(posedge clk) if (i_valid && i_ready) d <= i_data;
    end else begin : thru
        assign v = i_valid && i_ready;
        assign d = i_data;
    end
endmodule

// npu_link_rx: the other end. RAM = 1: the words stand in a memory instead of flip-flops, a cycle later.
module npu_link_rx #(
    parameter int W  = 8,
    parameter int LG = 4,
    parameter bit RAM = 0
) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          v,
    input  wire  [W-1:0] d,
    output logic         credit,
    output logic         o_valid,
    input  wire          o_ready,
    output logic [W-1:0] o_data
);
    if (RAM) begin : ram
        logic [LG-1:0] wa, ra;
        logic          re;
        npu_ramfifo #(.LG(LG)) u_q (.clk, .rst_n, .put(v), .waddr(wa), .re, .raddr(ra), .valid(o_valid), .ready(o_ready));
        ram_1r1w #(.AW(LG), .DW(W)) u_m (.clk, .we(v), .waddr(wa), .wdata(d), .re, .raddr(ra), .rdata(o_data));
    end else begin : ff
        logic room;
        eng_fifo #(.W(W), .LG(LG)) u_q (.clk, .rst_n, .i_valid(v), .i_ready(room), .i_data(d), .o_valid, .o_ready, .o_data);
`ifndef SYNTHESIS
        /* verilator lint_off SYNCASYNCNET */
        a_room: assert property (@(posedge clk) disable iff (!rst_n) v |-> room);
        /* verilator lint_on SYNCASYNCNET */
`endif
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) credit <= 1'b0;
        else        credit <= o_valid && o_ready;
endmodule

// npu_pass: N registers on a long way. The data only move with their valid bit.
module npu_pass #(
    parameter int W = 8,
    parameter int N = 3
) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          v_i,
    input  wire  [W-1:0] d_i,
    output logic         v_o,
    output logic [W-1:0] d_o
);
    logic [N:0]          v;
    logic [N:0][W-1:0]   d;
    assign v[0] = v_i;
    assign d[0] = d_i;
    assign v_o  = v[N];
    assign d_o  = d[N];
    for (genvar i = 1; i <= N; i++) begin : r
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) v[i] <= 1'b0;
            else        v[i] <= v[i-1];
        always_ff @(posedge clk) if (v[i-1]) d[i] <= d[i-1];
    end
endmodule
`default_nettype wire
