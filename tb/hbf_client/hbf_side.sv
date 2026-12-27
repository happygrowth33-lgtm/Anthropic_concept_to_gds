// hbf_side: everything behind the four AXI ports of one HBF channel, as the NPU sees it. One port list, three insides,
// chosen with a define when the bench is built:
//   SIDE_MODEL  the behavioural channel tb/hbf_ch_model.sv, as in tb/tb_m4.sv
//   SIDE_READ   the read path of the base die (hbf_rd_core with its decoders) and tb/hbf/nand_model.sv
//   SIDE_CHAN   the complete channel hbf_channel, a stand-in for the always-on part of the die, tb/hbf_boot/nand_full.sv
//
// The link is the same in all three: cfg_rate bytes per cycle over the four R ports together, 192 for the channel of
// table 2 (256 GB/s, 75 % efficient). SIDE_CHAN has the same share once more for the W ports.
`default_nettype none
/* verilator lint_off SYNCASYNCNET */
module hbf_side #(
    parameter int PL_LG  = 7,                   // planes, log2
    parameter int MEM_LG = 17,                  // 64-byte words of the +mem= file, contents of the array at the start
    parameter int BLK_LG = 10,                  // pages of a block; from here on only for the complete channel
    parameter int LB_W   = 6,
    parameter int SPARES = 4,
    parameter int STAGES = 4,
    parameter bit EXPLICIT_RESET = 1'b0        // caller drives power and reset high then low before the first clock
) (
    input  wire                 clk,
    input  wire                 pwr_n,          // power of base die and core dies (SIDE_CHAN)
    input  wire                 rst_n,
    // core dies
    input  wire  [15:0]         cfg_tr, cfg_tr_blk, cfg_tr_wl,
    input  wire  [31:0]         cfg_tprog, cfg_ters,
    input  wire  [31:0]         cfg_rber,       // raw errors per 2**32 cells
    input  wire  [9:0]          cfg_shift_pm,   // pages per 1000 whose read level has moved
    input  wire  [9:0]          cfg_stall_pm,   // cycles per 1000 in which the core dies take no command
    input  wire  [9:0]          cfg_pfail_pm,   // programs and erases per 1000 that fail
    input  wire                 bk_valid,       // back door of nand_full
    input  wire  [2:0]          bk_op,
    input  wire  [31:0]         bk_page,
    input  wire  [31:0]         bk_data,
    // link
    input  wire  [15:0]         cfg_lat,        // SIDE_MODEL only: the others have the latency of the design
    input  wire  [9:0]          cfg_rate,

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
    output logic [3:0][8:0]     b_user,

    // registers through the sideband
    input  wire                 sb_valid,
    output logic                sb_ack,
    input  wire                 sb_we,
    input  wire                 sb_mmio,
    input  wire  [19:0]         sb_addr,
    input  wire  [31:0]         sb_wdata,
    output logic [31:0]         sb_rdata,
    output logic                sb_err,
    output logic                irq,
    input  wire  [7:0]          tj,             // hottest sensor, 0.5 C per step

    output logic                run,            // flash commands are served
    output logic [31:0]         senses, opens,
    output logic [47:0]         sense_ns
);
    // Registers start with random contents, so nothing counts before the first reset.
    logic began;
    // A testbench that creates the falling edge itself must pass it through.
    initial began = EXPLICIT_RESET;
    logic [3:0] rv, r_pass;
    logic       rst_i;
    assign r_valid = rv & r_pass;

`ifdef SIDE_MODEL
    // ------------------------------------------------------------ behavioural channel, with the link inside
    logic [7:0] viol;
    assign rst_i = rst_n;
    hbf_ch_model #(.BANK_LG(PL_LG), .MEM_LG(MEM_LG)) u_ch (
        .clk, .rst_n, .cfg_tr, .cfg_tr_blk, .cfg_tr_wl, .cfg_lat, .cfg_rate, .cfg_shuffle(1'b1), .cfg_retry_pm(cfg_shift_pm), .cfg_cecc_pm('0),
        .cfg_stall_pm, .cfg_bad_page('1), .cfg_use_mem(1'b1),
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid(rv), .r_ready, .r_id, .r_data, .r_user,
        .viol, .senses, .opens, .sense_ns);
    a_rules: assert property (@(posedge clk) disable iff (!rst_n) viol == '0) else $error("the reader broke a rule: %b", viol);
    assign r_pass = '1;
    assign r_last = '0;                         // this model has none
    assign run    = 1'b1;
`endif

`ifdef SIDE_READ
    // ------------------------------------------------------------ the read path alone
    localparam int NP = 1 << PL_LG;
    logic [1:0]                 nc_valid, nc_ready, nd_valid, nd_free, nq_valid;
    logic [1:0][2:0]            nc_op, nc_lvl;
    logic [1:0][PL_LG-1:0]      nc_plane, nd_plane;
    logic [1:0][22-PL_LG:0]     nc_row;
    logic [1:0][4:0]            nd_beat;
    logic [1:0][1151:0]         nq_data;
    logic [NP-1:0]              np_data, np_idle;
    always @(posedge clk or negedge rst_n) if (!rst_n) began <= 1'b1;
    assign rst_i = rst_n && began;
    assign run   = 1'b1;
    hbf_rd_core #(.PL_LG(PL_LG), .SCR(0)) u_core (
        .clk, .rst_n(rst_i), .cfg_retry_host(1'b1), .cfg_max_lvl(3'd3), .cfg_cecc_thr(3'd5), .cfg_batch_wait('0), .cfg_thr_gap('0),
        .thr_severe(1'b0), .idle(),
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user,
        .r_valid(rv), .r_ready(r_ready & r_pass), .r_id, .r_data, .r_resp(), .r_last, .r_user,
        .lk_valid(), .lk_block(), .lk_retired(1'b0), .lk_over(1'b0), .lk_blank(1'b0),
        .ue_valid(), .ue_page(), .ue_retire('0),
        .pe_valid(), .pe_page(), .pe_lvl(), .pe_ncorr(), .pe_uecc(), .pe_erased(),
        .pw_page(), .pw_tag(), .pw_hit(1'b0), .pw_part(1'b0), .fw_valid(1'b0), .fw_ready(), .fw_tag('0), .fw_pair('0), .fw_there('0), .fw_data('0),
        .inv_valid(1'b0), .inv_page('0), .inv_block(1'b0), .wr_busy('0), .rd_pend(), .rd_lat(),
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .np_data, .np_idle,
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .bq_own(1'b0), .bq_sel('0), .bq_data());
    nand_model #(.PL_LG(PL_LG), .MEM_LG(MEM_LG)) u_nand (
        .clk, .rst_n(rst_i), .cfg_tr, .cfg_tr_blk, .cfg_tr_wl, .cfg_tprog('0), .cfg_ters('0), .cfg_rber,
        .cfg_shift_pm, .cfg_shift_max(3'd3), .cfg_bad_page('1), .cfg_pfail_pm('0), .cfg_stall_pm, .cfg_use_mem(1'b1),
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .np_data, .np_idle, .np_fail(),
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .ni_valid('0), .ni_plane('0), .ni_beat('0), .ni_data('0),
        .senses, .opens, .sense_ns);
`endif

`ifndef SIDE_CHAN
    // nobody writes, there are no registers
    assign aw_ready = '0;
    assign w_ready  = '0;
    assign b_valid  = '0;
    assign b_id     = '0;
    assign b_user   = '0;
    assign sb_ack   = 1'b0;
    assign sb_rdata = '0;
    assign sb_err   = 1'b0;
    assign irq      = 1'b0;
`else
    // ------------------------------------------------------------ the complete channel
    localparam int NP = 1 << PL_LG;
    logic                       pwr_i, cold, first, kept, tables_ok, ao_valid, ao_ack, ao_we;
    logic [3:0]                 ao_t, w_pass, wr_i;
    logic [11:0]                ao_addr;
    logic [31:0]                ao_wdata, ao_rdata, ao_mem [1024];
    logic [1:0]                 nc_valid, nc_ready, nr_ready, nd_valid, nd_free, nq_valid, ni_valid;
    logic [1:0][2:0]            nc_op, nc_lvl;
    logic [1:0][PL_LG-1:0]      nc_plane, nd_plane, ni_plane;
    logic [1:0][hbf_mgt_pkg::PB_W+BLK_LG-1:0] nc_row;
    logic [1:0][4:0]            nd_beat, ni_beat;
    logic [1:0][1151:0]         nq_data, ni_data;
    logic [NP-1:0]              np_data, np_idle, np_fail;
    always @(posedge clk or negedge pwr_n) if (!pwr_n) began <= 1'b1;
    assign pwr_i   = pwr_n && began;
    assign rst_i   = rst_n && pwr_i;
    assign w_ready = wr_i & w_pass;
    always_comb hbf_top_env::dark = !pwr_i;     // memories lose their contents without power

    // The block tables count as long as there was power since the channel has last had them ready. `first` is 1 from a loss of
    // the power until the channel has been out of its reset for 128 cycles, as in tb/hbf_top.
    logic [7:0]                 ran;
    always_ff @(posedge clk or negedge pwr_i)
        if (!pwr_i) begin
            kept <= 1'b0; cold <= 1'b1; ran <= '0; first <= 1'b1; ao_t <= '0; ao_ack <= 1'b0;
        end else begin
            if (!rst_i)         cold <= !kept;
            else if (tables_ok) kept <= 1'b1;
            if (!ran[7])        ran  <= rst_i ? ran + 8'd1 : '0;
            first  <= !ran[7];
            ao_t   <= ao_valid && !ao_ack ? ao_t + 4'd1 : '0;
            ao_ack <= ao_valid && !ao_ack && ao_t == 4'd9;
            if (ao_t == 4'd9 && ao_we) ao_mem[ao_addr[11:2]] <= ao_wdata;
            ao_rdata <= ao_mem[ao_addr[11:2]];
        end

    hbf_channel #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES), .STAGES(STAGES)) u_ch (
        .clk, .rst_n(rst_i), .cold, .first,
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user,
        .r_valid(rv), .r_ready(r_ready & r_pass), .r_id, .r_data, .r_resp(), .r_last, .r_user,
        .aw_valid, .aw_ready, .aw_id, .aw_addr, .aw_len, .aw_user, .w_valid(w_valid & w_pass), .w_ready(wr_i), .w_data, .w_last,
        .b_valid, .b_ready, .b_id, .b_resp(), .b_user, .irq,
        .ao_valid, .ao_ack, .ao_we, .ao_addr, .ao_wdata, .ao_rdata,
        .sb_valid, .sb_ack, .sb_we, .sb_mmio, .sb_addr, .sb_wdata, .sb_rdata, .sb_err,
        .rst_req(), .rst_type(), .tj, .cattrip(), .light(), .shutdown(), .run, .fatal(), .shst(), .tables_ok,
        .flush(1'b0), .flushing(), .lk_event_valid(1'b0), .lk_event_code('0), .lk_stat('0),
        .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .nr_ready, .np_data, .np_idle, .np_fail,
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .ni_valid, .ni_plane, .ni_beat, .ni_data, .pins_clk(), .pins_rst_n());

    nand_full #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .NBLK((1 << LB_W) + SPARES + 1)) u_nand (
        .clk, .rst_n(pwr_i), .cfg_tr, .cfg_tr_blk, .cfg_tr_wl, .cfg_tprog, .cfg_ters, .cfg_rber,
        .cfg_shift_pm, .cfg_shift_max(3'd3), .cfg_bad_page('1), .cfg_pfail_pm, .cfg_stall_pm, .cfg_use_mem(1'b0),
        .cfg_new(1'b1), .cfg_fbad_pm('0), .cfg_trst_up(32'd200), .cfg_trst(32'd200),
        .bk_valid, .bk_op, .bk_page(bk_page[hbf_mgt_pkg::PB_W+BLK_LG+PL_LG-1:0]), .bk_beat('0), .bk_data(1152'(bk_data)), .bk_q(), .bk_next(),
        .nr_ready, .nc_valid, .nc_ready, .nc_op, .nc_plane, .nc_row, .nc_lvl, .np_data, .np_idle, .np_fail,
        .nd_valid, .nd_plane, .nd_beat, .nd_free, .nq_valid, .nq_data, .ni_valid, .ni_plane, .ni_beat, .ni_data,
        .senses, .opens, .sense_ns);

    // what the core dies hold at the end goes to the file +keep=, for a simulation that starts from there with +image=
    string kfn;
    final if ($value$plusargs("keep=%s", kfn)) begin
        automatic int f = $fopen(kfn, "w");
        automatic int q;
        if (u_nand.store.first(q) != 0)
            do for (int k = 0; k < 32; k++) $fwrite(f, "%h %h %h\n", q, k, u_nand.store[q][k]);
            while (u_nand.store.next(q) != 0);
        $fclose(f);
    end

    link_rate u_w (.clk, .rst_n(rst_i), .cfg_rate, .valid(w_valid), .ready(wr_i), .pass(w_pass));
`endif

`ifndef SIDE_MODEL
    link_rate u_r (.clk, .rst_n(rst_i), .cfg_rate, .valid(rv), .ready(r_ready), .pass(r_pass));
`endif
endmodule

// link_rate: one direction of the link as a token bucket over four ports, round robin by beats of 64 bytes. A port may
// move a beat in a cycle in which its bit of `pass` is 1.
module link_rate (
    input  wire         clk,
    input  wire         rst_n,
    input  wire  [9:0]  cfg_rate,               // bytes per cycle
    input  wire  [3:0]  valid, ready,
    output logic [3:0]  pass
);
    int         credit, left;
    logic [1:0] rot, rot_nx;
    always_comb begin
        left   = credit + int'(cfg_rate) > 512 ? 512 : credit + int'(cfg_rate);
        pass   = '0;
        rot_nx = rot;
        for (int i = 0; i < 4; i++)
            if (valid[2'(rot + 2'(i))] && left >= 64) begin
                pass[2'(rot + 2'(i))] = 1'b1;
                left  -= 64;
                rot_nx = 2'(rot + 2'(i) + 2'd1);
            end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            credit <= 0;
            rot    <= '0;
        end else begin
            credit <= left + 64 * $countones(pass & ~ready);
            rot    <= rot_nx;
        end
endmodule
`default_nettype wire
