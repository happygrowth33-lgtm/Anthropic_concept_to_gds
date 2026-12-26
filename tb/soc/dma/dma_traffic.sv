// dma_traffic: copies from flash to HBM beside the work of a channel, one after another at random times: pages of any place in the flash go into the words
// from LO on, which belong to nobody else. Every command must be answered once and without a fault.
//   +copy_gap=<cycles>   mean time between two commands (0: none at all)      +copy_pages=<most pages of a command>     +share=<1 .. 255, 0: another one every time>
//   +copy_win=<percent>  commands for a window, which is open now and then
`default_nettype none
module dma_traffic #(
    parameter int LO    = 1 << 15,              // words of HBM that are free
    parameter int HI    = 1 << 16,
    parameter int PAGES = 1 << 12               // pages of the channel that hold something
) (
    input  wire               clk,
    input  wire               rst_n,
    output logic              cp_valid,
    input  wire               cp_ready,
    output logic [75:0]       cp_d,
    output logic              win_open,
    output logic [15:0]       win_close_in,
    output logic [7:0]        share,
    input  wire               dn_valid,
    input  wire  [7:0]        dn_tag,
    input  wire  [3:0]        dn_err,
    input  wire               er_valid
);
    int           gap, most, sh, pw, wait_, n_go, n_dn;
    longint       pages, t_win;
    logic [255:0] open;
    logic [7:0]   tag;
    initial begin
        if (!$value$plusargs("copy_gap=%d", gap)) gap = 2000;
        if (!$value$plusargs("copy_pages=%d", most)) most = 200;
        if (!$value$plusargs("share=%d", sh)) sh = 0;
        if (!$value$plusargs("copy_win=%d", pw)) pw = 20;
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cp_valid <= 1'b0; win_open <= 1'b0; win_close_in <= '0; share <= 8'd16; open <= '0; tag <= '0;
            wait_ = 100; n_go = 0; n_dn = 0; pages = 0; t_win = 0;
        end else begin
            if (cp_valid && cp_ready) begin cp_valid <= 1'b0; n_go++; tag <= tag + 1'b1; end
            if (wait_ > 0) wait_--;
            else if (gap != 0 && !cp_valid && !open[tag]) begin
                automatic int n = $urandom_range(3) == 0 ? $urandom_range(4, 1) : $urandom_range(most, 1);
                cp_valid  <= 1'b1;
                cp_d      <= {tag, $urandom_range(99) < pw, 1'b0, 1'b0, 24'($urandom_range(PAGES - 1 - n)), 25'(LO + int'($urandom_range(HI - LO - 1 - 16*n))), 16'(n)};
                open[tag] <= 1'b1;
                pages     += longint'(n);
                wait_      = int'($urandom_range(2*gap));
                if (sh == 0) share <= 8'($urandom_range(3) == 0 ? $urandom_range(255, 1) : $urandom_range(16, 1));
            end
            if (sh != 0) share <= 8'(sh);
            if (dn_valid) begin
                n_dn++;
                open[dn_tag] <= 1'b0;
                if (!open[dn_tag] || dn_err != '0 || er_valid) $fatal(1, "copy with tag %0d: error %0d, given %0d", dn_tag, dn_err, open[dn_tag]);
            end
            if (t_win > 0) t_win--;
            else begin win_open <= !win_open; t_win = longint'($urandom_range(win_open ? 20000 : 5000, 100)); end
            win_close_in <= win_open ? 16'(t_win / 64) : '0;
        end
    final $display("%m: %0d copies given, %0d answered, %0d pages asked for", n_go, n_dn, pages);
endmodule
`default_nettype wire
