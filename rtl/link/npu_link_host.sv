// npu_link_host: npu_host as it stands in a channel strip of the compute die, between the die-to-die adapter and the four read lanes, with the keeper
// that hides a restart of the adapter from it (hbf_base_die_fdi).
//
// The lanes take every answer at once, so its place is free again in the same cycle. The registers of the 16 links of a stack are reached through
// a chain that runs across the strips: a word passes hop strips and is meant for the next one; the answers and the interrupt come back the same way.
// Whoever sends waits for the answer before the next word. Bit 15 of the address leads to the registers beside the link (npu_link_csr); as long as
// adapter and link are not connected, the registers of the link answer with ones, so that the chain never stops. Bit 14 leads to what the read
// lanes have reported (npu_link_events).
`default_nettype none
module npu_link_host (
    input  wire                 clk,
    input  wire                 rst_n,          // of the chain
    input  wire                 link_rst_n,     // of the link, from npu_link_csr
    input  wire                 adp_on,         // adapter and link are connected, 16 cycles after the last reset at the earliest

    input  wire  [3:0]          ar_valid,
    output logic [3:0]          ar_ready,
    input  wire  [3:0][13:0]    ar_id,
    input  wire  [3:0][35:0]    ar_addr,
    input  wire  [3:0][7:0]     ar_len,
    input  wire  [3:0][8:0]     ar_user,
    output logic [3:0]          r_valid,
    output logic [3:0][13:0]    r_id,
    output logic [3:0][511:0]   r_data,
    output logic [3:0][2:0]     r_resp,
    output logic [3:0]          r_last,
    output logic [3:0][8:0]     r_user,
    input  wire  [3:0]          wr_v,
    input  wire  [3:0]          wr_a,
    input  wire  [3:0][127:0]   wr_d,
    output logic [3:0]          wr_free_a,
    output logic [3:0]          wr_free_w,
    output logic [3:0]          b_valid,
    output logic [3:0][13:0]    b_id,
    output logic [3:0][2:0]     b_resp,
    output logic [3:0][8:0]     b_user,
    input  wire  [3:0]          ev_v,           // lost pages and wishes for a refresh, from the read lanes
    input  wire  [3:0][26:0]    ev,

    input  wire                 pl_valid,
    input  wire  [2047:0]       pl_data,
    input  wire                 pl_flit_cancel,
    input  wire                 pl_trdy,
    input  wire                 pl_stallreq,
    input  wire  [3:0]          pl_state_sts,
    input  wire                 pl_inband_pres,
    input  wire                 pl_clk_req,
    input  wire                 pl_wake_ack,
    input  wire                 pl_rx_active_req,
    output logic                lp_valid,
    output logic                lp_irdy,
    output logic [2047:0]       lp_data,
    output logic                lp_stallack,
    output logic [3:0]          lp_state_req,
    output logic                lp_wake_req,
    output logic                lp_clk_ack,
    output logic                lp_rx_active_sts,
    output logic                lp_linkerror,

    // chain, side of the controller (left) and far side
    input  wire                 cs_v_i,
    input  wire  [52:0]         cs_i,           // {hop, write, addr, wdata}
    output logic                ca_v_o,
    output logic [31:0]         ca_o,           // what a register held
    output logic                irq_o,
    output logic                cs_v_o,
    output logic [52:0]         cs_o,
    input  wire                 ca_v_i,
    input  wire  [31:0]         ca_i,
    input  wire                 irq_i,
    // npu_link_csr
    output logic                xs_v,
    output logic [47:0]         xs,             // {write, addr[14:0], wdata}
    input  wire                 xa_v,
    input  wire  [31:0]         xa,
    input  wire                 x_irq,
    output logic                link_ready,
    output logic                link_down,
    output logic                link_error
);
    logic        csr_valid, csr_ready, csr_write, mine, link, off, e_go, e_irq;
    logic [15:0] csr_addr;
    logic [31:0] csr_wdata, csr_rdata, e_data;
    assign mine = cs_v_i && cs_i[52:49] == '0;
    assign link = mine && cs_i[47:46] == 2'b00;
    assign off  = link && !adp_on;
    assign xs   = {csr_write, csr_addr[14:0], csr_wdata};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {cs_v_o, ca_v_o, irq_o, csr_valid, xs_v, e_go} <= '0;
        else begin
            cs_v_o    <= cs_v_i && !mine;
            ca_v_o    <= ca_v_i || csr_ready || xa_v || off || e_go;
            irq_o     <= irq_i || x_irq || e_irq;
            csr_valid <= (link && adp_on) || (csr_valid && !csr_ready);
            e_go      <= mine && cs_i[47:46] == 2'b01;
            xs_v      <= mine && cs_i[47];
        end
    always_ff @(posedge clk) begin
        if (cs_v_i) cs_o <= {cs_i[52:49] - 1'b1, cs_i[48:0]};
        if (mine)   {csr_write, csr_addr, csr_wdata} <= cs_i[48:0];
        if (ca_v_i || csr_ready || xa_v || off || e_go) ca_o <= csr_ready ? csr_rdata : xa_v ? xa : off ? '1 : e_go ? e_data : ca_i;
    end
    npu_link_events u_events (.clk, .rst_n, .ev_v, .ev, .clear(e_go && csr_write), .addr(csr_addr[5:2]), .rdata(e_data), .irq(e_irq));
    logic [3:0] k_state;
    logic       k_pres, k_clk, k_wake, k_rx, k_stall, k_trdy, k_valid, k_cancel;
    hbf_base_die_fdi u_keep (.clk, .rst_n(link_rst_n), .adp_on,
        .a_pl_state_sts(pl_state_sts), .a_pl_inband_pres(pl_inband_pres), .a_pl_clk_req(pl_clk_req), .a_pl_wake_ack(pl_wake_ack),
        .a_pl_rx_active_req(pl_rx_active_req), .a_pl_stallreq(pl_stallreq), .a_pl_trdy(pl_trdy), .a_pl_valid(pl_valid), .a_pl_flit_cancel(pl_flit_cancel),
        .pl_state_sts(k_state), .pl_inband_pres(k_pres), .pl_clk_req(k_clk), .pl_wake_ack(k_wake), .pl_rx_active_req(k_rx),
        .pl_stallreq(k_stall), .pl_trdy(k_trdy), .pl_valid(k_valid), .pl_flit_cancel(k_cancel),
        .lp_stallack, .lp_wake_req, .lp_clk_ack, .lp_rx_active_sts);
    npu_host u_host (.*, .rst_n(link_rst_n), .r_free(r_valid), .b_free(b_valid), .pl_state_sts(k_state), .pl_inband_pres(k_pres), .pl_clk_req(k_clk),
        .pl_wake_ack(k_wake), .pl_rx_active_req(k_rx), .pl_stallreq(k_stall), .pl_trdy(k_trdy), .pl_valid(k_valid), .pl_flit_cancel(k_cancel));
endmodule
`default_nettype wire
