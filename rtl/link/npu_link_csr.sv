// npu_link_csr: what software sees of a channel's flash end besides the registers of the link: the resets of adapter and link, the counters of
// the adapter, and accesses to the registers of the base die over the sideband, which work while the link is down.
//
// Reached through the chain of npu_link_host (bit 15 of the address is 1): a word with xs_v, the answer with xa_v one cycle later.
//   0x00 rw  [0] adapter and main band of the PHY run, [1] the link runs (0: the others are reset as well), [8] interrupt on. All are 1 after reset.
//        r   [2] both run and are connected; before that the registers of the link answer with ones
//            If nothing is under way, the adapter can be reset alone: the link sees a Retrain and goes on afterwards (hbf_base_die_fdi)
//   0x04 r   [2:0] err_cause and [3] num_mode of the adapter, [4] interrupt of the base die, [5] an access is under way,
//            [10:8] status of the last one (SC_*), [16] link_ready, [17] link_down, [18] link_error
//   0x08 rw  data of an access, low half; 0x0C high half
//   0x10 w   start an access: [31] write, [30] MMIO register (0: always-on), [29] 64 bits, [19:0] byte address. Ignored while one is under way
//   0x40 + 4 k  r  counter k of the adapter, in the order of its ports
//
// A reset spreads over a block within some cycles and at no particular time. So the two are cut apart 15 cycles before one of them changes,
// and connected again 16 cycles after it; nobody sees half a reset, neither when software asks for it nor after power-up. The main band of the PHY
// follows last, both ways, as at the base die (hbf_rst).
`default_nettype none
module npu_link_csr #(
    parameter int LIMIT = 8_000_000             // see hbf_sbreg_host
) (
    input  wire               clk,
    input  wire               rst_n,
    input  wire               xs_v,
    input  wire  [47:0]       xs,               // {write, addr[14:0], wdata}
    output logic              xa_v,
    output logic [31:0]       xa,
    output logic              x_irq,

    output logic              adp_rst_n,
    output logic              link_rst_n,
    output logic              adp_on,           // connected
    output logic              phy_rst_n,        // main band of the PHY
    input  wire               link_ready, link_down, link_error,
    // adapter
    input  wire  [2:0]        err_cause,
    input  wire               num_mode,
    input  wire  [9:0][31:0]  n,
    input  wire  [31:0]       a_lp_cfg,
    input  wire               a_lp_cfg_vld,
    output logic              a_pl_cfg_crd,
    output logic [31:0]       a_pl_cfg,
    output logic              a_pl_cfg_vld,
    input  wire               a_lp_cfg_crd,
    // PHY
    output logic [31:0]       r_lp_cfg,
    output logic              r_lp_cfg_vld,
    input  wire               r_pl_cfg_crd,
    input  wire  [31:0]       r_pl_cfg,
    input  wire               r_pl_cfg_vld,
    output logic              r_lp_cfg_crd
);
    logic        run_a, run_l, irq_on, irq, q_valid, q_ready, busy, we, mmio, wide, p_valid;
    logic [4:0]  step;                          // cycles since the last change of run_*, up to 31
    logic [19:0] addr;
    logic [63:0] data, p_rdata;
    logic [2:0]  p_status, status;
    wire         write = xs_v && xs[47];
    wire  [14:0] at    = xs[46:32];
    wire         go    = write && at == 15'h10 && !busy;
    hbf_sbreg_host #(.LIMIT(LIMIT)) u_reg (.clk, .rst_n, .adp_on,
        .a_lp_cfg, .a_lp_cfg_vld, .a_pl_cfg_crd, .a_pl_cfg, .a_pl_cfg_vld, .a_lp_cfg_crd, .r_lp_cfg, .r_lp_cfg_vld, .r_pl_cfg_crd, .r_pl_cfg, .r_pl_cfg_vld, .r_lp_cfg_crd,
        .q_valid, .q_ready, .q_we(we), .q_mmio(mmio), .q_wide(wide), .q_addr(addr), .q_wdata(data), .p_valid, .p_status, .p_rdata, .irq, .irq_seen());

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {irq_on, run_l, run_a}                           <= '1;
            {step, phy_rst_n, adp_on, link_rst_n, adp_rst_n} <= '0;
            {xa_v, x_irq, q_valid, busy, status}             <= '0;
        end else begin
            if (write && at == '0) {irq_on, run_l, run_a} <= {xs[8], xs[1:0]};
            step   <= write && at == '0 && xs[1:0] != {run_l, run_a} ? '0 : step == '1 ? step : step + 1'b1;
            adp_on <= step == '1 && run_l && run_a;
            if (step == 5'd15) {link_rst_n, adp_rst_n} <= {run_l, run_l && run_a};
            if (step == '1)    phy_rst_n               <= adp_on;
            xa_v    <= xs_v;
            x_irq   <= irq_on && (irq || (adp_on && (link_down || link_error)));
            q_valid <= go || (q_valid && !q_ready);
            busy    <= go || (busy && !p_valid);
            if (p_valid) status <= p_status;
        end
    always_ff @(posedge clk) begin
        if (go) {we, mmio, wide, addr} <= {xs[31:29], xs[19:0]};
        if (p_valid && !we)                      data        <= p_rdata;
        else if (write && at == 15'h08 && !busy) data[31:0]  <= xs[31:0];
        else if (write && at == 15'h0C && !busy) data[63:32] <= xs[31:0];
        if (xs_v)
            unique case (1'b1)
                at == 15'h00:                                    xa <= {23'd0, irq_on, 5'd0, adp_on, run_l, run_a};
                at == 15'h04:                                    xa <= {13'd0, {link_error, link_down, link_ready} & {3{adp_on}}, 5'd0, status, 2'd0, busy, irq,
                                                                        {num_mode, err_cause} & {4{adp_on}}};
                at == 15'h08:                                    xa <= data[31:0];
                at == 15'h0C:                                    xa <= data[63:32];
                at[14:6] == 9'd1 && at[5:2] < 4'd10 && adp_on:   xa <= n[at[5:2]];
                default:                                         xa <= '0;
            endcase
    end
endmodule
`default_nettype wire
