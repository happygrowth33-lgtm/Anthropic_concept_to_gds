// chan_mem: one order for the two clients of a channel's HBM port. The strip (words of the staging ring, experts that stay in HBM) goes first, the
// copies (chan_dma) take what it leaves. For more clients put one of these behind the other.
//
//   - While no copy offers anything, every wire of the strip passes through in the same cycle.
//   - What has been offered to HBM stays until it is taken, also a word of a copy when the strip comes meanwhile: it costs the strip one place.
//   - A copy that has waited 2**AGE_LG cycles gets the next place, so nobody waits for ever. While a page that must reach the flash inside a window waits
//     for its words (soon), a read gets it after 2**SOON_LG cycles, and the reads behind it follow at once: just then the tiles live on the ring and could
//     keep the port busy all the time. The buffers behind it hold 32 words, and the wires to the flash end take a word in 16 cycles, so the strip loses little.
//   - HBM returns words in the order of the requests. gap: how many of the strip lie in front of each one of the copies.
//   - A read returns every write that was taken before it or with it, so no client overtakes itself.
`default_nettype none
module chan_mem #(
    parameter int A_W    = 25,
    parameter int HAD_W  = 24,                  // address of the strip
    parameter int RT_LG  = 10,                  // reads of the strip that may be under way
    parameter int RC_LG  = 5,                   // those of the copies
    parameter int AGE_LG = 8,
    parameter int SOON_LG = 4
) (
    input  wire                 clk,
    input  wire                 rst_n,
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
    // copies
    input  wire                 cw_valid,
    output logic                cw_ready,
    input  wire  [A_W-1:0]      cw_addr,
    input  wire  [2047:0]       cw_data,
    input  wire                 soon,
    input  wire                 cr_valid,
    output logic                cr_ready,
    input  wire  [A_W-1:0]      cr_addr,
    output logic                cd_valid,
    output logic [2047:0]       cd_data,
    // HBM
    output logic                hw_valid,
    input  wire                 hw_ready,
    output logic [A_W-1:0]      hw_addr,
    output logic [2047:0]       hw_data,
    output logic                hr_valid,
    input  wire                 hr_ready,
    output logic [A_W-1:0]      hr_addr,
    input  wire                 hd_valid,
    input  wire  [2047:0]       hd_data
);
    logic              wc, rc;                  // the port belongs to the copies in this cycle
    logic [AGE_LG-1:0] w_age, r_age;
    logic              room, r_old;             // the read has waited for long enough
    assign hw_valid   = wc ? cw_valid : s_hw_valid;
    assign hw_addr    = wc ? cw_addr  : A_W'(s_hw_addr);
    assign hw_data    = wc ? cw_data  : s_hw_data;
    assign s_hw_ready = hw_ready && !wc;
    assign cw_ready   = hw_ready && wc;
    assign hr_valid   = rc ? cr_valid : s_hr_valid;
    assign hr_addr    = rc ? cr_addr  : A_W'(s_hr_addr);
    assign s_hr_ready = hr_ready && !rc;
    assign cr_ready   = hr_ready && rc;
    assign r_old = r_age == '1 || soon && r_age[AGE_LG-1:SOON_LG] != '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {wc, rc} <= '0;
            w_age    <= '0;
            r_age    <= '0;
        end else begin
            wc    <= wc ? cw_valid && (!hw_ready || !s_hw_valid) : cw_valid && (!s_hw_valid || hw_ready && w_age == '1);
            rc    <= rc ? cr_valid && (!hr_ready || (!s_hr_valid || soon) && room) : cr_valid && room && (!s_hr_valid || hr_ready && r_old);
            w_age <= !cw_valid || wc ? '0 : w_age == '1 ? w_age : w_age + 1'b1;
            r_age <= !cr_valid || rc ? '0 : r_age == '1 ? r_age : r_age + 1'b1;
        end

    // whose word comes next
    logic [2**RC_LG-1:0][RT_LG-1:0] gap;
    logic [RC_LG-1:0]  wp, rp;
    logic [RC_LG:0]    n;                       // in gap
    logic              h_v, h_z;                // the oldest read of a copy, h strip words in front of it; none
    logic [RT_LG-1:0]  h, tail, t_now, h_nx;    // tail: strip words behind the last read of a copy
    logic              put, get, c_acc, s_ret, c_ret, next;
    assign cd_valid   = hd_valid && h_v && h_z;
    assign s_hd_valid = hd_valid && !(h_v && h_z);
    assign cd_data    = hd_data;
    assign s_hd_data  = hd_data;
    assign c_acc = cr_valid && cr_ready;
    assign c_ret = cd_valid;
    assign s_ret = s_hd_valid;
    assign t_now = tail - RT_LG'(s_ret && !h_v);
    assign next  = c_ret || !h_v;               // place for the next one at h
    assign get   = next && n != '0;
    assign put   = c_acc && !(next && n == '0);
    assign h_nx  = !next ? h - RT_LG'(s_ret) : n != '0 ? gap[rp] : t_now;
    assign room  = n < (RC_LG+1)'(2**RC_LG - 1);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            wp   <= '0;
            rp   <= '0;
            n    <= '0;
            h_v  <= 1'b0;
            h_z  <= 1'b0;
            tail <= '0;
        end else begin
            wp   <= wp + RC_LG'(put);
            rp   <= rp + RC_LG'(get);
            n    <= n + (RC_LG+1)'(put) - (RC_LG+1)'(get);
            h_v  <= !next || n != '0 || c_acc;
            h_z  <= h_nx == '0;
            tail <= c_acc ? '0 : t_now + RT_LG'(s_hr_valid && s_hr_ready);
        end
    always_ff @(posedge clk) begin
        if (put) gap[wp] <= t_now;
        h <= h_nx;
    end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_tail: assert property (@(posedge clk) disable iff (!rst_n) !(tail == '1 && s_hr_valid && s_hr_ready && !c_acc && !s_ret));
    a_owed: assert property (@(posedge clk) disable iff (!rst_n) hd_valid |-> h_v || tail != '0);       // no word that nobody asked for
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
