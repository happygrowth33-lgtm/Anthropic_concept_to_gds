// The compute die's own end of the link, npu_host, behind the ports of hbf_link_host, whose name it takes: with it npu_end works with either of
// the two, and run.py npu has this file in place of rtl/link/hbf_link_host.sv.
//
// npu_host cannot be held up. So read data and write responses wait here for whoever reads them, as in the page buffers of the read lanes, and a
// place is free again when they are taken. Writes go in as words of 128 bits: one for an address, then four for every beat.
`default_nettype none
module hbf_link_host #(
    parameter int RX_R = 960,                   // granules, 14 per beat
    parameter int RX_B = 44,
    parameter int CREDIT_GAP = 0
) (
    input  wire                 clk,
    input  wire                 rst_n,

    input  wire  [3:0]          ar_valid,
    output logic [3:0]          ar_ready,
    input  wire  [3:0][13:0]    ar_id,
    input  wire  [3:0][35:0]    ar_addr,
    input  wire  [3:0][7:0]     ar_len,
    input  wire  [3:0][8:0]     ar_user,
    output logic [3:0]          r_valid,
    input  wire  [3:0]          r_ready,
    output logic [3:0][13:0]    r_id,
    output logic [3:0][511:0]   r_data,
    output logic [3:0][2:0]     r_resp,
    output logic [3:0]          r_last,
    output logic [3:0][8:0]     r_user,
    input  wire  [3:0]          aw_valid,
    output logic [3:0]          aw_ready,
    input  wire  [3:0][13:0]    aw_id,
    input  wire  [3:0][35:0]    aw_addr,
    input  wire  [3:0][7:0]     aw_len,
    input  wire  [3:0][8:0]     aw_user,
    input  wire  [3:0]          w_valid,
    output logic [3:0]          w_ready,
    input  wire  [3:0][511:0]   w_data,
    input  wire  [3:0]          w_last,
    output logic [3:0]          b_valid,
    input  wire  [3:0]          b_ready,
    output logic [3:0][13:0]    b_id,
    output logic [3:0][2:0]     b_resp,
    output logic [3:0][8:0]     b_user,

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

    output logic                link_ready,
    output logic                link_down,
    output logic                link_error,
    input  wire                 csr_valid,
    output logic                csr_ready,
    input  wire                 csr_write,
    input  wire  [15:0]         csr_addr,
    input  wire  [31:0]         csr_wdata,
    output logic [31:0]         csr_rdata
);
    localparam int BEAT = 14, PLACES = 2;       // granules of a beat; places for addresses and for beats in npu_host_wr
    typedef struct packed {logic [13:0] id; logic [511:0] data; logic [2:0] resp; logic last; logic [8:0] user;} r_t;
    typedef struct packed {logic [13:0] id; logic [2:0] resp; logic [8:0] user;} b_t;
    typedef struct packed {logic [13:0] id; logic [35:0] addr; logic [7:0] len; logic [8:0] user;} a_t;
    logic [3:0]          hr_valid, hr_last, r_free, hb_valid, b_free, wr_v, wr_a, free_a, free_w;
    logic [3:0][13:0]    hr_id, hb_id;
    logic [3:0][511:0]   hr_data;
    logic [3:0][2:0]     hr_resp, hb_resp;
    logic [3:0][8:0]     hr_user, hb_user;
    logic [3:0][127:0]   wr_d;
    npu_host #(.RX_R(RX_R), .RX_B(RX_B), .CREDIT_GAP(CREDIT_GAP)) u_host (.clk, .rst_n,
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user,
        .r_valid(hr_valid), .r_id(hr_id), .r_data(hr_data), .r_resp(hr_resp), .r_last(hr_last), .r_user(hr_user), .r_free,
        .wr_v, .wr_a, .wr_d, .wr_free_a(free_a), .wr_free_w(free_w),
        .b_valid(hb_valid), .b_id(hb_id), .b_resp(hb_resp), .b_user(hb_user), .b_free,
        .pl_valid, .pl_data, .pl_flit_cancel, .pl_trdy, .pl_stallreq, .pl_state_sts, .pl_inband_pres, .pl_clk_req, .pl_wake_ack,
        .pl_rx_active_req, .lp_valid, .lp_irdy, .lp_data, .lp_stallack, .lp_state_req, .lp_wake_req, .lp_clk_ack, .lp_rx_active_sts,
        .lp_linkerror, .link_ready, .link_down, .link_error, .csr_valid, .csr_ready, .csr_write, .csr_addr, .csr_wdata, .csr_rdata);

    for (genvar p = 0; p < 4; p++) begin : port
        r_t                r_q [$];
        b_t                b_q [$];
        a_t                a_q [$];
        logic [3:0][127:0] w_q [$];
        int                n_a, n_w;            // free places in npu_host_wr
        int                due;                 // beats whose address has gone
        logic [1:0]        k;                   // next quarter of the first beat
        always @(posedge clk) begin
            {r_free[p], b_free[p], wr_v[p]} <= '0;
            if (!rst_n) begin
                r_q.delete(); b_q.delete(); a_q.delete(); w_q.delete();
                n_a = PLACES; n_w = PLACES; due = 0; k = '0;
                {r_valid[p], b_valid[p], aw_ready[p], w_ready[p]} <= '0;
            end else begin
                if (hr_valid[p]) r_q.push_back('{hr_id[p], hr_data[p], hr_resp[p], hr_last[p], hr_user[p]});
                if (hb_valid[p]) b_q.push_back('{hb_id[p], hb_resp[p], hb_user[p]});
                if (r_q.size() + int'(r_valid[p]) > RX_R / BEAT) $error("port %0d: more read data than places", p);
                if (b_q.size() + int'(b_valid[p]) > RX_B)        $error("port %0d: more write responses than places", p);
                if (r_valid[p] && r_ready[p]) begin r_free[p] <= 1'b1; r_valid[p] <= 1'b0; end
                if (b_valid[p] && b_ready[p]) begin b_free[p] <= 1'b1; b_valid[p] <= 1'b0; end
                if ((!r_valid[p] || r_ready[p]) && r_q.size() != 0) begin
                    {r_id[p], r_data[p], r_resp[p], r_last[p], r_user[p]} <= r_q.pop_front();
                    r_valid[p] <= 1'b1;
                end
                if ((!b_valid[p] || b_ready[p]) && b_q.size() != 0) begin
                    {b_id[p], b_resp[p], b_user[p]} <= b_q.pop_front();
                    b_valid[p] <= 1'b1;
                end
                if (aw_valid[p] && aw_ready[p]) a_q.push_back('{aw_id[p], aw_addr[p], aw_len[p], aw_user[p]});
                if (w_valid[p] && w_ready[p])   w_q.push_back(w_data[p]);
                n_a += int'(free_a[p]);
                n_w += int'(free_w[p]);
                if (k == '0 && a_q.size() != 0 && n_a != 0) begin
                    automatic a_t a = a_q.pop_front();
                    wr_v[p] <= 1'b1; wr_a[p] <= 1'b1; wr_d[p] <= 128'(a);
                    due += int'(a.len) + 1;
                    n_a--;
                end else if (w_q.size() != 0 && due != 0 && (k != '0 || n_w != 0)) begin
                    wr_v[p] <= 1'b1; wr_a[p] <= 1'b0; wr_d[p] <= w_q[0][k];
                    if (k == '0) n_w--;
                    if (k == '1) begin void'(w_q.pop_front()); due--; end
                    k++;
                end
                aw_ready[p] <= a_q.size() < 2;
                w_ready[p]  <= w_q.size() < 2;
            end
        end
    end
endmodule
`default_nettype wire
