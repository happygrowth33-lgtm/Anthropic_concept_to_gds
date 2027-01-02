// AXI4-Lite slave -> the register bus of ctl_core (reg_valid held with stable contents until reg_ready; reg_rdata counts in that cycle).
//
// One access at a time; a waiting write and a waiting read take turns. A register that does not answer within LIMIT cycles ends the
// access all the same: a read gives 0xDEADBEEF, `late` is set for one cycle, and the bus stays held until the answer comes. Until then every
// further access ends at once in the same way, without reaching the bus, as in ctl_core: the processor is never held up, but a write (also one to a
// STOP register) is LOST. Software sees it by reading back. Logic behind this bridge that must stop also then has to use `late` itself.
// The response is OKAY also in these cases. On this processor an error response to a write arrives as an asynchronous abort, which Linux cannot
// pin on a program; a sticky bit in a register is the safer message.
`default_nettype none
module xs_axil #(
    parameter integer ADDR_W = 16,              // at most 24
    parameter integer LIMIT  = 4096
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 s_awvalid,
    output logic                s_awready,
    input  wire  [ADDR_W-1:0]   s_awaddr,
    input  wire                 s_wvalid,
    output logic                s_wready,
    input  wire  [31:0]         s_wdata,
    input  wire  [3:0]          s_wstrb,
    output logic                s_bvalid,
    input  wire                 s_bready,
    output logic [1:0]          s_bresp,
    input  wire                 s_arvalid,
    output logic                s_arready,
    input  wire  [ADDR_W-1:0]   s_araddr,
    output logic                s_rvalid,
    input  wire                 s_rready,
    output logic [31:0]         s_rdata,
    output logic [1:0]          s_rresp,
    output logic                reg_valid,
    input  wire                 reg_ready,
    output logic                reg_write,
    output logic [23:0]         reg_addr,
    output logic [31:0]         reg_wdata,
    output logic [3:0]          reg_strb,
    input  wire  [31:0]         reg_rdata,
    output logic                late
);
    logic              aw_full, w_full, ar_full;                        // a taken half or request that waits for its turn
    logic [ADDR_W-1:0] aw_q, ar_q;
    logic [31:0]       w_q;
    logic [3:0]        ws_q;
    logic              given_up;                                        // the access on the register bus has no one waiting any more
    logic              last_was_wr;
    logic [31:0]       cnt;
    logic              wr_can, rd_can, pick_wr, pick_rd, end_ok, end_late;
    logic              dead, lost_wr, lost_rd;                          // the bus is held by an access that was given up

    assign s_bresp   = 2'b00;
    assign s_rresp   = 2'b00;
    assign s_awready = !aw_full;
    assign s_wready  = !w_full;
    assign s_arready = !ar_full;
    assign wr_can    = aw_full && w_full && !s_bvalid && !reg_valid;
    assign rd_can    = ar_full && !s_rvalid && !reg_valid;
    assign pick_wr   = wr_can && !(rd_can && last_was_wr);
    assign pick_rd   = rd_can && !pick_wr;
    assign end_ok    = reg_valid && reg_ready && !given_up;
    assign end_late  = reg_valid && !reg_ready && !given_up && cnt == LIMIT - 1;
    assign dead      = reg_valid && given_up;
    assign lost_wr   = dead && aw_full && w_full && !s_bvalid;
    assign lost_rd   = dead && ar_full && !s_rvalid;

    always_ff @(posedge clk)
        if (!rst_n) begin
            aw_full     <= 1'b0;
            w_full      <= 1'b0;
            ar_full     <= 1'b0;
            s_bvalid    <= 1'b0;
            s_rvalid    <= 1'b0;
            s_rdata     <= '0;
            reg_valid   <= 1'b0;
            reg_write   <= 1'b0;
            reg_addr    <= '0;
            reg_wdata   <= '0;
            reg_strb    <= '0;
            given_up    <= 1'b0;
            last_was_wr <= 1'b0;
            late        <= 1'b0;
            cnt         <= '0;
            aw_q        <= '0;
            ar_q        <= '0;
            w_q         <= '0;
            ws_q        <= '0;
        end else begin
            late <= 1'b0;
            if (s_awvalid && s_awready) begin
                aw_full <= 1'b1;
                aw_q    <= s_awaddr;
            end
            if (s_wvalid && s_wready) begin
                w_full <= 1'b1;
                w_q    <= s_wdata;
                ws_q   <= s_wstrb;
            end
            if (s_arvalid && s_arready) begin
                ar_full <= 1'b1;
                ar_q    <= s_araddr;
            end
            if (s_bvalid && s_bready) s_bvalid <= 1'b0;
            if (s_rvalid && s_rready) s_rvalid <= 1'b0;

            if (pick_wr || pick_rd) begin
                reg_valid   <= 1'b1;
                reg_write   <= pick_wr;
                reg_addr    <= 24'(pick_wr ? {aw_q[ADDR_W-1:2], 2'd0} : {ar_q[ADDR_W-1:2], 2'd0});
                reg_wdata   <= w_q;
                reg_strb    <= pick_wr ? ws_q : 4'd0;
                last_was_wr <= pick_wr;
                given_up    <= 1'b0;
                cnt         <= '0;
            end
            if (reg_valid) begin
                cnt <= cnt + 32'd1;
                if (reg_ready) reg_valid <= 1'b0;
            end
            if (end_late) begin
                given_up <= 1'b1;
                late     <= 1'b1;
            end
            if (end_ok || end_late) begin
                if (reg_write) begin
                    s_bvalid <= 1'b1;
                    aw_full  <= 1'b0;
                    w_full   <= 1'b0;
                end else begin
                    s_rvalid <= 1'b1;
                    s_rdata  <= end_ok ? reg_rdata : 32'hDEADBEEF;
                    ar_full  <= 1'b0;
                end
            end
            if (lost_wr || lost_rd) late <= 1'b1;
            if (lost_wr) begin
                s_bvalid <= 1'b1;
                aw_full  <= 1'b0;
                w_full   <= 1'b0;
            end
            if (lost_rd) begin
                s_rvalid <= 1'b1;
                s_rdata  <= 32'hDEADBEEF;
                ar_full  <= 1'b0;
            end
        end
endmodule
`default_nettype wire
