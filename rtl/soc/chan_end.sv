// chan_end: what stands between the strip of a flash channel and its way to HBM (docs/design/soc.md, 6.2 and 11.2). Blocks and wires, and who gets which answer.
//
//   strip  hw/hr/hd =====> chan_port (copies) =====> chan_mem =====> ring_link_e -> HBM port
//          fw, cu, cs <==>     ^                        ^
//          pw/pr/pd  =====> chan_store (down results) ==+
//   commands of the program (dma_regs) and of the adapter (eng_copy) -> chan_port -> chan_fence -> answers
//
// The strip goes first, copies take what it leaves (chan_port), a word of the store waits 2**AGE_LG cycles at most: the lots behind it stand still if it waits long.
// Commands carry a tag; the tags 0xE0 to 0xEF belong to the adapter, the program does not use them (sw/ctl: 0 to 0x80). The answers find their way back by it.
// The answer to a copy leaves when HBM has all words that were given to the ring link before it (hw_done), not when the link has taken them.
`default_nettype none
module chan_end import eng_pkg::*; #(
    parameter int A_W      = 25,                // words of 256 bytes in the port
    parameter int HAD_W    = HM_W,              // address of the strip
    parameter int BLK_LG   = 10,                // see chan_port
    parameter int BANK_LG  = 5,
    parameter int STORE_LG = 6,                 // see chan_store
    parameter int BUF_LG   = 5,
    parameter int AGE_LG   = 4
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [GD_W:0]       cfg_gd,         // groups of a row of down results
    input  wire  [A_W-1:0]      store_base,
    // DMA, see chan_port
    input  wire  [15:0]         cfg_t_prog, cfg_t_erase, cfg_t_read,
    input  wire  [7:0]          cfg_open, cfg_erases,
    input  wire  [A_W-1:0]      cfg_lo, cfg_hi,
    input  wire                 win_open,
    input  wire  [15:0]         win_close_in,
    input  wire  [7:0]          share,
    input  wire  [1:0]          cp_valid,       // [0] program, [1] adapter
    output logic [1:0]          cp_ready,
    input  wire  [1:0][75:0]    cp_d,
    output logic [1:0]          dn_valid,
    output logic [7:0]          dn_tag,         // the same for both
    output logic [3:0]          dn_err,
    output logic [1:0]          er_valid,       // to everybody who has a command open: a page has no tag
    output logic [21:0]         er_page,
    output logic [1:0]          er_lane,
    output logic [3:0]          er_code,
    // strip
    input  wire                 s_hw_valid,
    output logic                s_hw_ready,
    input  wire  [HAD_W-1:0]    s_hw_addr,
    input  wire  [2047:0]       s_hw_data,
    input  wire                 s_hr_valid,
    output logic                s_hr_ready,
    input  wire  [HAD_W-1:0]    s_hr_addr,
    output logic                s_hd_valid,
    output logic [2047:0]       s_hd_data,
    input  wire                 fw_valid,
    output logic                fw_ready,
    output logic [2:0]          cu_k,
    output logic [127:0]        cu_d,
    input  wire                 cu_ready,
    input  wire  [7:0]          cs,
    input  wire                 pw_valid,
    output logic                pw_ready,
    input  wire  [PS_W-1:0]     pw_addr,
    input  wire  [511:0]        pw_data,
    input  wire                 pr_valid,
    output logic                pr_ready,
    input  wire  [PS_W-1:0]     pr_addr,
    output logic                pd_valid,
    output logic [511:0]        pd_data,
    // HBM, by way of the ring link
    output logic                hw_valid,
    input  wire                 hw_ready,
    output logic [A_W-1:0]      hw_addr,
    output logic [2047:0]       hw_data,
    output logic                hr_valid,
    input  wire                 hr_ready,
    output logic [A_W-1:0]      hr_addr,
    input  wire                 hd_valid,
    input  wire  [2047:0]       hd_data,
    input  wire                 hw_done,        // HBM has one more write; without a ring link: hw_valid && hw_ready
    output logic                ev_fill         // see chan_store
);
    // ------------------------------------------------------------ commands from two sides
    logic              own, c_v, c_r, d_v, d_vq;
    logic [7:0]        d_tag;
    logic [3:0]        d_err;
    logic              e_v;
    logic [1:0][4:0]   open;                    // commands of each side that the DMA has not answered
    assign c_v      = cp_valid[own];
    assign cp_ready = {c_r && own, c_r && !own};
    assign dn_valid = {d_vq && dn_tag[7:4] == 4'hE, d_vq && dn_tag[7:4] != 4'hE};
    assign er_valid = {e_v && open[1] != '0, e_v && open[0] != '0};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            own  <= 1'b0;
            open <= '0;
        end else begin
            if (!c_v || c_r) own <= own ? !cp_valid[0] : cp_valid[1];
            for (int i = 0; i < 2; i++) open[i] <= open[i] + 5'(cp_valid[i] && cp_ready[i]) - 5'(d_v && (d_tag[7:4] == 4'hE) == 1'(i));
        end
    // ------------------------------------------------------------ copies, down results, and their order at the port
    logic              p_hwv, p_hwr, p_hrv, p_hrr, p_hdv, cw_valid, cw_ready, cr_valid, cr_ready, cd_valid;
    logic [A_W-1:0]    p_hwa, p_hra, cw_addr, cr_addr;
    logic [2047:0]     p_hwd, p_hdd, cw_data, cd_data;
    chan_port #(.A_W(A_W), .HAD_W(HAD_W), .BLK_LG(BLK_LG), .BANK_LG(BANK_LG)) u_port (.clk, .rst_n, .cfg_t_prog, .cfg_t_erase, .cfg_t_read, .cfg_open, .cfg_erases, .cfg_lo, .cfg_hi,
        .cp_valid(c_v), .cp_ready(c_r), .cp_d(cp_d[own]), .win_open, .win_close_in, .share, .dn_valid(d_v), .dn_tag(d_tag), .dn_err(d_err), .er_valid(e_v), .er_page, .er_lane, .er_code,
        .s_hw_valid, .s_hw_ready, .s_hw_addr, .s_hw_data, .s_hr_valid, .s_hr_ready, .s_hr_addr, .s_hd_valid, .s_hd_data, .fw_valid, .fw_ready, .cu_k, .cu_d, .cu_ready, .cs,
        .hw_valid(p_hwv), .hw_ready(p_hwr), .hw_addr(p_hwa), .hw_data(p_hwd), .hr_valid(p_hrv), .hr_ready(p_hrr), .hr_addr(p_hra), .hd_valid(p_hdv), .hd_data(p_hdd));
    chan_store #(.A_W(A_W), .LG(STORE_LG), .DQ_LG(BUF_LG)) u_store (.clk, .rst_n, .cfg_gd, .base(store_base), .pw_valid, .pw_ready, .pw_addr, .pw_data, .pr_valid, .pr_ready, .pr_addr, .pd_valid, .pd_data,
        .cw_valid, .cw_ready, .cw_addr, .cw_data, .cr_valid, .cr_ready, .cr_addr, .cd_valid, .cd_data, .ev_fill);
    chan_mem #(.A_W(A_W), .HAD_W(A_W), .AGE_LG(AGE_LG), .SOON_LG(AGE_LG-1)) u_mem (.clk, .rst_n,
        .s_hw_valid(p_hwv), .s_hw_ready(p_hwr), .s_hw_addr(p_hwa), .s_hw_data(p_hwd), .s_hr_valid(p_hrv), .s_hr_ready(p_hrr), .s_hr_addr(p_hra), .s_hd_valid(p_hdv), .s_hd_data(p_hdd),
        .cw_valid, .cw_ready, .cw_addr, .cw_data, .soon(1'b0), .cr_valid, .cr_ready, .cr_addr, .cd_valid, .cd_data,
        .hw_valid, .hw_ready, .hw_addr, .hw_data, .hr_valid, .hr_ready, .hr_addr, .hd_valid, .hd_data);
    chan_fence u_fence (.clk, .rst_n, .w_take(hw_valid && hw_ready), .w_done(hw_done), .i_valid(d_v), .i_tag(d_tag), .i_err(d_err), .o_valid(d_vq), .o_tag(dn_tag), .o_err(dn_err));
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_tag:  assert property (@(posedge clk) disable iff (!rst_n) (cp_valid[0] |-> cp_d[0][75:72] != 4'hE) and (cp_valid[1] |-> cp_d[1][75:72] == 4'hE)) else $error("chan_end: a tag of the other side");
    a_open: assert property (@(posedge clk) disable iff (!rst_n) d_v |-> open[d_tag[7:4] == 4'hE] != '0) else $error("chan_end: an answer to nobody");
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
