// csr_chain: register bus -> register chain of the flash links of one stack. A command walks once around: {hop 4, write 1, addr 16, data 32} goes in on
// ch_o, every link counts hop down and the one that sees 0 answers (npu_link_host); the answer comes back on ca_i as a pulse with the data.
// The chain has no way to say "wait", so there is one command at a time. A link that is silent is noticed by REG_LIMIT of the controller:
// LIMIT cycles after the command this circuit gives up, answers 0 and sets `lost` for one cycle, so that the bus is free again.
`default_nettype none
module csr_chain #(
    parameter int LIMIT = 1024
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         reg_valid,
    output logic        reg_ready,
    input  wire         reg_write,
    input  wire  [19:0] reg_addr,       // [19:16] link, [15:0] its address
    input  wire  [31:0] reg_wdata,
    output logic [31:0] reg_rdata,
    output logic        ch_v,
    output logic [52:0] ch_o,
    input  wire         ca_v,
    input  wire  [31:0] ca_i,
    output logic        lost
);
    logic                       open;
    logic [$clog2(LIMIT+1)-1:0] n;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {open, ch_v, reg_ready, lost, n} <= '0;
        else begin
            ch_v      <= reg_valid && !open && !reg_ready;
            reg_ready <= open && (ca_v || int'(n) == LIMIT);
            lost      <= open && !ca_v && int'(n) == LIMIT;
            n         <= open ? n + 1'b1 : '0;
            if (!open) open <= reg_valid && !reg_ready;
            else if (ca_v || int'(n) == LIMIT) open <= 1'b0;
        end
    always_ff @(posedge clk) begin
        if (!open) ch_o <= {reg_addr[19:16], reg_write, reg_addr[15:0], reg_wdata};
        reg_rdata <= ca_v ? ca_i : '0;
    end
endmodule
`default_nettype wire
