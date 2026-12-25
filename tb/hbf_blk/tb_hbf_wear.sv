// Wear of a channel after very many rewrites: page 0 of the blocks in +seq=<file> ({block, plane}, one per line, hexadecimal)
// is opened and reported as done, one after the other, as fast as hbf_blk answers. Then the erase counters are read out
// of its tables, the way hbf_boot does it, into +out=<file>: one line per physical block, plane by plane.
`default_nettype none
module tb_hbf_wear
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 4,
    parameter int BLK_LG = 3,
    parameter int LB_W   = 6,
    parameter int SPARES = 4,
    parameter int N_MAX  = 1 << 17
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire  [1:0]  wls,
    input  wire  [31:0] n,                      // rewrites
    output logic        done,
    output logic [31:0] erases,                 // answers with wa_erase
    output logic [31:0] errors                  // answers that were not 0
);
    localparam int NP = 1 << PL_LG, NB = 1 << LB_W, NX = NB + SPARES;
    logic [LB_W+PL_LG-1:0] seq [N_MAX];
    int                    out;
    string                 fn;
    logic began, rst_i;
    initial began = 1'b0;
    always @(posedge clk or negedge rst_n) if (!rst_n) began <= 1'b1;
    assign rst_i = rst_n && began;

    typedef enum logic [2:0] {LOAD, WALK, OPEN, OPENED, DONE, GONE, DUMP, END} st_t;
    st_t                    st;
    logic                   sel, tb_ready, tb_rvalid, walk_done, wb_ready, wa_valid, wa_erase;
    logic [6:0]             blk;                // of the table that is written or read
    logic [PL_LG-1:0]       pl;
    logic [39:0]            tb_rdata;
    logic [3:0]             wa_status;
    logic [31:0]            k, got;
    map_t                   fresh_m;
    phy_t                   fresh_p;
    always_comb begin
        fresh_m       = '0;
        fresh_m.blank = 1'b1;
        fresh_m.phys  = blk;
        fresh_p       = '0;
        fresh_p.state = blk == 7'(NX) ? PB_TABLE : PB_FREE;
    end
    wire last = blk == 7'(sel ? NX : NB - 1);

    always_ff @(posedge clk or negedge rst_i)
        if (!rst_i) begin
            st     <= LOAD;
            sel    <= 1'b0;
            blk    <= '0;
            pl     <= '0;
            k      <= '0;
            got    <= '0;
            erases <= '0;
            errors <= '0;
            done   <= 1'b0;
        end else begin
            case (st)
                LOAD: if (tb_ready) begin
                    blk <= last ? '0 : blk + 1'b1;
                    if (last) pl <= pl + 1'b1;
                    if (last && pl == '1) begin
                        sel <= !sel;
                        if (sel) begin
                            st <= WALK;
                            if ($value$plusargs("seq=%s", fn)) $readmemh(fn, seq);
                            if ($value$plusargs("out=%s", fn)) out <= $fopen(fn, "w");
                        end
                    end
                end
                WALK: if (walk_done) st <= OPEN;
                OPEN: if (wb_ready) st <= OPENED;
                OPENED: if (wa_valid) begin
                    erases <= erases + 32'(wa_erase);
                    errors <= errors + 32'(wa_status != 0);
                    st     <= DONE;
                end
                DONE: if (wb_ready) st <= GONE;
                GONE: if (wa_valid) begin
                    errors <= errors + 32'(wa_status != 0);
                    k      <= k + 1'b1;
                    sel    <= 1'b1;
                    st     <= k + 1'b1 == n ? DUMP : OPEN;
                end
                DUMP: if (tb_ready) begin
                    blk <= last ? '0 : blk + 1'b1;
                    if (last) pl <= pl + 1'b1;
                    if (last && pl == '1) st <= END;
                end
                default: ;
            endcase
            if (tb_rvalid) begin
                $fwrite(out, "%0d\n", tb_rdata[35:20]);
                got <= got + 1'b1;
                if (got + 1'b1 == 32'(NP * (NX + 1))) begin
                    $fclose(out);
                    done <= 1'b1;
                end
            end
        end

    hbf_blk #(.PL_LG(PL_LG), .BLK_LG(BLK_LG), .LB_W(LB_W), .SPARES(SPARES)) dut (
        .clk, .rst_n(rst_i), .idle(), .cfg_wls(wls), .cfg_keep(1'b0), .cfg_rd_limit('1), .cfg_lost_limit(2'd2),
        .lk_valid(1'b0), .lk_block('0), .lk_retired(), .lk_over(), .lk_blank(), .ue_valid('0), .ue_page('0), .ue_retire(),
        .mp_valid('0), .mp_block('0), .mp_page('0), .mr_phys(), .ev_valid('0), .ev_ready(), .ev_block('0), .ev_phys('0),
        .wb_valid(st inside {OPEN, DONE}), .wb_ready, .wb_op(st == OPEN ? WB_OPEN : WB_DONE), .wb_block(seq[k[$clog2(N_MAX)-1:0]]), .wb_page('0),
        .wa_valid, .wa_status, .wa_info(), .wa_phys(), .wa_erase, .wa_next(),
        .er_valid(), .er_ready(1'b1), .er_plane(), .er_phys(), .ed_valid(1'b0), .ed_plane('0), .ed_fail(1'b0),
        .ib_valid(), .ib_ready(1'b1), .ib_block(),
        .ad_valid(1'b0), .ad_ready(), .ad_op('0), .ad_a('0), .ad_b('0), .ad_zones('0), .ad_done(), .ad_dop(), .ad_status(), .ad_busy(), .ad_left(),
        .ad_stop(1'b0), .bm_req(1'b0), .bm_idx('0), .bm_ack(), .bm_data(), .bq_req(1'b0), .bq_block('0), .bq_ack(), .bq_map(), .bq_phy(),
        .own(st inside {LOAD, WALK, DUMP, END}), .tb_valid(st inside {LOAD, DUMP}), .tb_ready, .tb_we(st == LOAD), .tb_sel(sel),
        .tb_addr({sel ? blk : 7'(blk[LB_W-1:0]), pl}[LB_W+PL_LG:0]), .tb_wdata(sel ? fresh_p : 40'(fresh_m)), .tb_rvalid, .tb_rdata,
        .walk(st == WALK), .walk_done, .tab_dirty(), .lv_valid(), .lv_ready(1'b1), .lv_event(),
        .st_pec_sum(), .st_pec_max(), .st_avg(), .st_retired(), .st_bad(), .st_spare_min());
endmodule
`default_nettype wire
