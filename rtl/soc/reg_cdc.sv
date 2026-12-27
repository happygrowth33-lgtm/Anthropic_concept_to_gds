// reg_cdc: the register bus into another clock. One access at a time, held until ready on both sides; the content stands still while a toggle crosses.
// An access takes about two cycles of each clock more than the circuit behind it. Both sides have to leave reset before the first access; if one side is
// put into reset alone, the open access is lost and the processor gets its error from REG_LIMIT.
`default_nettype none
module reg_cdc #(
    parameter int AW = 24
) (
    input  wire           a_clk,
    input  wire           a_rst_n,
    input  wire           a_valid,
    output logic          a_ready,
    input  wire           a_write,
    input  wire  [AW-1:0] a_addr,
    input  wire  [31:0]   a_wdata,
    input  wire  [3:0]    a_strb,
    output logic [31:0]   a_rdata,

    input  wire           b_clk,
    input  wire           b_rst_n,
    output logic          b_valid,
    input  wire           b_ready,
    output logic          b_write,
    output logic [AW-1:0] b_addr,
    output logic [31:0]   b_wdata,
    output logic [3:0]    b_strb,
    input  wire  [31:0]   b_rdata
);
    logic a_go, a_back, a_seen, a_open;     // toggles: request given, answer as it arrives, answer taken
    logic b_go, b_seen, b_back;
    ctl_sync u_go   (.clk(b_clk), .rst_n(b_rst_n), .d(a_go),   .q(b_go));
    ctl_sync u_back (.clk(a_clk), .rst_n(a_rst_n), .d(b_back), .q(a_back));
    assign a_ready = a_open && a_back != a_seen;
    always_ff @(posedge a_clk or negedge a_rst_n)
        if (!a_rst_n) {a_go, a_seen, a_open} <= '0;
        else begin
            a_seen <= a_back;
            if (a_ready) a_open <= 1'b0;
            else if (a_valid && !a_open) {a_open, a_go} <= {1'b1, !a_go};
        end
    // a_* are held by the processor until a_ready, so they are quiet long before b_go changes
    always_ff @(posedge b_clk or negedge b_rst_n)
        if (!b_rst_n) {b_seen, b_valid, b_back} <= '0;
        else begin
            b_seen <= b_go;
            if (b_go != b_seen) b_valid <= 1'b1;
            else if (b_valid && b_ready) {b_valid, b_back} <= {1'b0, !b_back};
        end
    always_ff @(posedge b_clk) begin
        if (b_go != b_seen) {b_write, b_addr, b_wdata, b_strb} <= {a_write, a_addr, a_wdata, a_strb};
        if (b_valid && b_ready) a_rdata <= b_rdata;             // quiet when a_back changes
    end
endmodule
`default_nettype wire
