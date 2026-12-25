// start_watch: which end of a link is first. For every start of a link layer, one line in the file starts.txt: 0 for the base die or 1 for the
// NPU, and how many cycles the partner's first flit came after the own Active; 0 or less: this end was not Active yet. A start that never gets
// both leaves no line. test_die_link.py counts them.
`default_nettype none
module start_watch #(
    parameter int NPU = 0
) (
    input wire       clk,
    input wire       rst_n,                     // of the link layer
    input wire [3:0] state,                     // FDI, as the link layer sees it
    input wire       valid
);
    localparam logic [3:0] ACTIVE = 4'b0001;
    int   f, now, t_active, t_flit;
    logic seen_active, seen_flit, told;
    initial f = $fopen("starts.txt", "a");      // all instances add to the same file
    always @(posedge clk)
        if (!rst_n) begin
            {seen_active, seen_flit, told} = '0;
            now = 0;
        end else begin
            now++;
            if (state == ACTIVE && !seen_active) begin seen_active = 1'b1; t_active = now; end
            if (valid && !seen_flit)             begin seen_flit = 1'b1;   t_flit = now;   end
            if (seen_active && seen_flit && !told) begin
                told = 1'b1;
                $fdisplay(f, "%0d %0d %m", NPU, t_flit - t_active);
                $fflush(f);
            end
        end
endmodule
bind hbf_base_die_ch start_watch #(.NPU(0)) u_start_watch (.clk(lclk), .rst_n(rst_link_n), .state(p_state), .valid(p_valid));
bind npu_end         start_watch #(.NPU(1)) u_start_watch (.clk, .rst_n(rst_link_n), .state(p_state), .valid(p_valid));
`default_nettype wire
