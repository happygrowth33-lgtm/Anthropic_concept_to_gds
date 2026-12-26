// NCH times hbf_therm on one stack with a thermal model of the first order:
//     heat capacity * dT/dt = static power + energy of all reads - (T - coolant) / resistance
// One cycle stands for `cfg_dt` of time, so a second of heating fits into a short simulation; the period of the
// controller is given in the same scale. A channel reads one page (4 KiB) per max(thr_gap, cfg_want) ns.
// With cfg_plant = 0 the temperature comes from the bench, for the tests of the states and of the arithmetic.
`default_nettype none
module tb_hbf_therm
    import hbf_mgt_pkg::*;
#(
    parameter int NCH = 16
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  [NCH-1:0]          ch_rst_n,
    input  wire                     cold, armed,
    input  wire                     cfg_plant,
    input  wire  [7:0]              tj_in,
    // the stack
    input  wire  [31:0]             cfg_dt_ns,      // time per cycle
    input  wire  [31:0]             cfg_cool_mc,    // coolant, 0.001 C
    input  wire  [31:0]             cfg_res_uk,     // resistance, 1e-6 K/W
    input  wire  [31:0]             cfg_cap_uj,     // heat capacity, 1e-6 J/K
    input  wire  [31:0]             cfg_static_mw,
    input  wire  [31:0]             cfg_page_pj,    // energy per page read
    input  wire  [31:0]             cfg_want_ps,    // time between two pages that the host asks for, per channel; 0: no traffic
    input  wire  [31:0]             cfg_sensor,     // cycles between two readings of the sensor
    input  wire  [31:0]             cfg_start_mc,   // temperature at the reset
    // registers
    input  wire  [23:0]             cfg_tttemp, cfg_period,
    input  wire  [7:0]              cfg_shut, cfg_step, cfg_prop, cfg_max_prog,
    input  wire  [15:0]             cfg_gap_min, cfg_gap_max,
    input  wire                     ces_clr, he_ready,
    output logic [NCH-1:0]          light, severe, cattrip, shutdown, ces,
    output logic [15:0]             thr_gap, st_share,          // of channel 0
    output logic [7:0]              thr_max_prog, st_tj,
    output logic [15:0]             share_min, share_max,
    output logic                    he_valid,
    output event_t                  he_event,
    output logic [31:0]             temp_mc, temp_min, temp_max,    // the last two since `clear`
    output logic [31:0]             hot_n,                          // cycles above 85 C since then
    output logic [63:0]             pages_m,                        // pages read by all channels since then, 1/1000
    input  wire                     clear
);
    logic [NCH-1:0][15:0]   gap, share;
    logic [NCH-1:0][7:0]    prog, tjs;
    logic [NCH-1:0]         hv;
    event_t [NCH-1:0]       he;
    logic [7:0]             tj;
    for (genvar c = 0; c < NCH; c++) begin : ch
        hbf_therm u_therm (
            .clk, .rst_n(rst_n && ch_rst_n[c]), .cold, .armed, .tj, .cfg_tttemp, .cfg_shut, .cfg_period, .cfg_step, .cfg_prop,
            .cfg_gap_min, .cfg_gap_max, .cfg_max_prog, .thr_gap(gap[c]), .thr_max_prog(prog[c]), .light(light[c]), .severe(severe[c]),
            .cattrip(cattrip[c]), .shutdown(shutdown[c]), .ces(ces[c]), .ces_clr, .st_tj(tjs[c]), .st_share(share[c]),
            .he_valid(hv[c]), .he_ready, .he_event(he[c]));
    end
    assign {thr_gap, thr_max_prog, st_tj, st_share, he_valid, he_event} = {gap[0], prog[0], tjs[0], share[0], hv[0], he[0]};
    always_comb begin
        share_min = '1;
        share_max = '0;
        for (int c = 0; c < NCH; c++) begin
            if (share[c] < share_min) share_min = share[c];
            if (share[c] > share_max) share_max = share[c];
        end
    end

    real t, pages, lo, hi, w, dt, gap_ns;
    int  n, hot;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            t = real'(cfg_start_mc) / 1000.0;
            n = 0; pages = 0.0; lo = t; hi = t; hot = 0;
            tj <= tj_in;
        end else if (!cfg_plant) tj <= tj_in;
        else begin
            dt = real'(cfg_dt_ns) * 1.0e-9;
            w  = real'(cfg_static_mw) / 1000.0;
            for (int c = 0; c < NCH; c++) if (cfg_want_ps != 0 && !severe[c] && ch_rst_n[c]) begin
                gap_ns = real'(cfg_want_ps) / 1000.0;
                if (real'(gap[c]) > gap_ns) gap_ns = real'(gap[c]);
                w     += real'(cfg_page_pj) * 1.0e-12 / (gap_ns * 1.0e-9);
                pages += dt / (gap_ns * 1.0e-9);
            end
            t += dt * (w - (t - real'(cfg_cool_mc) / 1000.0) / (real'(cfg_res_uk) * 1.0e-6)) / (real'(cfg_cap_uj) * 1.0e-6);
            if (clear) begin
                pages = 0.0; lo = t; hi = t; hot = 0;
            end
            if (t > 85.0) hot = hot + 1;
            if (t < lo) lo = t;
            if (t > hi) hi = t;
            n = n + 1;
            if (n >= int'(cfg_sensor)) begin
                n  = 0;
                tj <= t <= 0.0 ? 8'd0 : t >= 127.5 ? 8'd255 : 8'($rtoi(t * 2.0));
            end
        end
    always_ff @(posedge clk) begin
        temp_mc  <= 32'($rtoi(t * 1000.0));
        temp_min <= 32'($rtoi(lo * 1000.0));
        temp_max <= 32'($rtoi(hi * 1000.0));
        pages_m  <= 64'(longint'(pages * 1000.0));
        hot_n    <= 32'(hot);
    end

    /* verilator lint_off SYNCASYNCNET */
    a_he: assert property (@(posedge clk) disable iff (!rst_n) he_valid && !he_ready |=> he_valid && $stable(he_event))
        else $error("event changed before it was taken");
    /* verilator lint_on SYNCASYNCNET */
endmodule
`default_nettype wire
