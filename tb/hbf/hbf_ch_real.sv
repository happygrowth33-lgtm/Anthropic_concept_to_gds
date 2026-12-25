// hbf_ch_model with the real design inside: name, parameters and ports of tb/hbf_ch_model.sv,
// but the read path of the base die (rtl/hbf) in front of the core-die model. Every bench of the
// behavioural channel runs on it as it is.
//
// The link is the same token bucket: cfg_rate bytes per cycle over the four R ports, 192 for the
// 75%-efficient SG3 channel of table 2, round robin by beats.
//   cfg_retry_pm  pages per 1000 whose read level has moved, found again at stage 1..3
//   cfg_cecc_pm   raw bit error rate in 1e-5; from 4 corrected cells on a beat has status 0x5
//   cfg_stall_pm  cycles per 1000 in which the core dies take no command
// cfg_lat and cfg_shuffle have no counterpart: latency and order are those of the design.
`default_nettype none
module hbf_ch_model #(
    parameter int BANK_LG = 6,                  // planes per channel
    parameter int MEM_LG  = 14,
    parameter int WL_PAGES  = 8,
    parameter int BLK_WLS   = 232
) (
    input  wire                clk,
    input  wire                rst_n,
    input  wire  [15:0]        cfg_tr,
    input  wire  [15:0]        cfg_tr_blk, cfg_tr_wl,
    input  wire  [15:0]        cfg_lat,
    input  wire  [9:0]         cfg_rate,
    input  wire                cfg_shuffle,
    input  wire  [9:0]         cfg_retry_pm,
    input  wire  [9:0]         cfg_cecc_pm,
    input  wire  [9:0]         cfg_stall_pm,
    input  wire  [23:0]        cfg_bad_page,
    input  wire                cfg_use_mem,

    input  wire  [3:0]         ar_valid,
    output logic [3:0]         ar_ready,
    input  wire  [3:0][13:0]   ar_id,
    input  wire  [3:0][35:0]   ar_addr,
    input  wire  [3:0][7:0]    ar_len,
    input  wire  [3:0][8:0]    ar_user,
    output logic [3:0]         r_valid,
    input  wire  [3:0]         r_ready,
    output logic [3:0][13:0]   r_id,
    output logic [3:0][511:0]  r_data,
    output logic [3:0][8:0]    r_user,

    output logic [7:0]         viol,            // [3]: a command came back with "bad field" or "bad address"
    output logic [31:0]        senses,
    output logic [31:0]        opens,
    output logic [47:0]        sense_ns
);
    // Registers start with random contents, so nothing counts before the first reset.
    logic began, rst_i;
    initial began = 1'b0;
    always @(posedge clk or negedge rst_n) if (!rst_n) began <= 1'b1;
    assign rst_i = rst_n && began;

    localparam int NP = 1 << BANK_LG;
    logic [3:0]                 cr_valid, pass;
    logic [1:0]                 nc_valid, nc_ready, nd_valid, nd_free, nq_valid;
    logic [1:0][2:0]            nc_op, nc_lvl;
    logic [1:0][BANK_LG-1:0]    nc_plane, nd_plane;
    logic [1:0][22-BANK_LG:0]   nc_row;
    logic [1:0][4:0]            nd_beat;
    logic [1:0][1151:0]         nq_data;
    logic [NP-1:0]              np_data, np_idle;

    hbf_rd_core #(.PL_LG(BANK_LG), .SCR(0)) u_core (
        .clk, .rst_n(rst_i), .cfg_retry_host(1'b1), .cfg_max_lvl(3'd3), .cfg_cecc_thr(3'd4), .cfg_batch_wait('0), .cfg_thr_gap('0),
        .thr_severe(1'b0), .idle(),
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user,
        .r_valid(cr_valid), .r_ready(r_ready & pass), .r_id, .r_data, .r_resp(), .r_last(), .r_user,
        .lk_valid(), .lk_block(), .lk_retired(1'b0), .lk_over(1'b0), .lk_blank(1'b0),
        .ue_valid(), .ue_page(), .ue_retire('0),
        .pe_valid(), .pe_page(), .pe_lvl(), .pe_ncorr(), .pe_uecc(), .pe_erased(),
        .pw_page(), .pw_tag(), .pw_hit(1'b0), .pw_part(1'b0), .fw_valid(1'b0), .fw_ready(), .fw_tag('0), .fw_pair('0), .fw_there('0), .fw_data('0),
        .inv_valid(1'b0), .inv_page('0), .inv_block(1'b0), .wr_busy('0), .rd_pend(), .rd_lat(),
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .np_data, .np_idle,
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .bq_own(1'b0), .bq_sel('0), .bq_data());

    nand_model #(.PL_LG(BANK_LG), .MEM_LG(MEM_LG), .WL_PAGES(WL_PAGES), .BLK_WLS(BLK_WLS)) u_nand (
        .clk, .rst_n(rst_i), .cfg_tr, .cfg_tr_blk, .cfg_tr_wl, .cfg_tprog('0), .cfg_ters('0), .cfg_rber(32'(cfg_cecc_pm) * 32'd42950),
        .cfg_shift_pm(cfg_retry_pm), .cfg_shift_max(3'd3), .cfg_bad_page, .cfg_pfail_pm('0), .cfg_stall_pm, .cfg_use_mem,
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .np_data, .np_idle, .np_fail(),
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .ni_valid('0), .ni_plane('0), .ni_beat('0), .ni_data('0),
        .senses, .opens, .sense_ns);

    // ------------------------------------------------------------ the link
    int         credit, left;
    logic [1:0] rot, rot_nx;
    assign r_valid = cr_valid & pass;
    always_comb begin
        left   = credit + int'(cfg_rate) > 512 ? 512 : credit + int'(cfg_rate);
        pass   = '0;
        rot_nx = rot;
        for (int i = 0; i < 4; i++)
            if (cr_valid[2'(rot + 2'(i))] && left >= 64) begin
                pass[2'(rot + 2'(i))] = 1'b1;
                left  -= 64;
                rot_nx = 2'(rot + 2'(i) + 2'd1);
            end
    end
    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            credit <= 0;
            rot    <= '0;
            viol   <= '0;
        end else begin
            credit <= left + 64 * $countones(pass & ~r_ready);
            rot    <= rot_nx;
            for (int p = 0; p < 4; p++)
                if (r_valid[p] && r_ready[p] && r_user[p][5:2] inside {4'h1, 4'h3}) viol[3] <= 1'b1;
        end
endmodule
`default_nettype wire
