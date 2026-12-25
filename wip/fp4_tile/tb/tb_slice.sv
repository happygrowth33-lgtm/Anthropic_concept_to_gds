// Whole slice: weights come out of the HBF model's memory, results go to a file.
`default_nettype none
module tb_slice #(parameter int ROWS = 16, parameter int XA_W = 8, parameter int MEM_LG = 15,
                  parameter int BANK_LG = 4, parameter int SLOT_LG = 6) (   // per lane
    input  wire         clk,
    input  wire         rst_n,
    input  wire         cfg_burst, cfg_int4, cfg_shuffle,
    input  wire  [9:0]  cfg_din_blk,
    input  wire  [3:0]  cfg_unit_grps,
    input  wire  [7:0]  cfg_replay,
    input  wire  [6:0]  cfg_tok,
    input  wire  [15:0] cfg_tr, cfg_lat,
    input  wire  [9:0]  cfg_rate, cfg_retry_pm, cfg_stall_pm,
    input  wire         cmd_valid,
    output logic        cmd_ready,
    input  wire  [21:0] cmd_page,
    input  wire  [15:0] cmd_groups,
    input  wire  [6:0]  cmd_grp_pages,
    input  wire         x_we,
    input  wire  [$clog2(ROWS)-1:0] x_row,
    input  wire  [XA_W-1:0] x_addr,
    input  wire  [127:0] x_data,
    output logic [31:0] ny, nw, cycles, t_first, t_last,
    output logic [7:0]  viol,
    output logic [3:0]  ev_fatal
);
    logic [3:0] arv, arr, rv, rr, evr;
    logic [3:0][13:0] ari, rid;
    logic [3:0][35:0] ara;
    logic [3:0][7:0]  arl;
    logic [3:0][8:0]  aru, ru;
    logic [3:0][511:0] rd;
    logic yv, wb;
    logic [3:0][7:0][31:0] yd;
    logic [31:0] senses;

    hbf_ch_model #(.BANK_LG(BANK_LG+2), .MEM_LG(MEM_LG)) u_hbf (
        .clk, .rst_n, .cfg_tr, .cfg_tr_blk(16'd0), .cfg_tr_wl(16'd0), .cfg_lat, .cfg_rate, .cfg_shuffle, .cfg_retry_pm, .cfg_cecc_pm(10'd0), .cfg_stall_pm,
        .cfg_bad_page(24'hFFFFFF), .cfg_use_mem(1'b1),
        .ar_valid(arv), .ar_ready(arr), .ar_id(ari), .ar_addr(ara), .ar_len(arl), .ar_user(aru),
        .r_valid(rv), .r_ready(rr), .r_id(rid), .r_data(rd), .r_user(ru), .viol, .senses, .opens(), .sense_ns());

    npu_hbf_slice #(.ROWS(ROWS), .XA_W(XA_W), .BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG)) dut (
        .clk, .rst_n, .cfg_burst, .cfg_int4, .cfg_din_blk, .cfg_unit_grps, .cfg_replay, .cfg_tok,
        .cmd_valid, .cmd_ready, .cmd_page, .cmd_groups, .cmd_grp_pages((SLOT_LG+1)'(cmd_grp_pages)),
        .x_we, .x_row, .x_addr, .x_data,
        .ar_valid(arv), .ar_ready(arr), .ar_id(ari), .ar_addr(ara), .ar_len(arl), .ar_user(aru),
        .r_valid(rv), .r_ready(rr), .r_id(rid), .r_data(rd), .r_user(ru),
        .y_valid(yv), .y_data(yd), .ev_fatal, .ev_refresh(evr), .w_beat(wb));

    int fd;
    string fn;
    initial begin
        if (!$value$plusargs("y=%s", fn)) fn = "y.hex";
        fd = $fopen(fn, "w");
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            ny <= 0; nw <= 0; cycles <= 0; t_first <= 0; t_last <= 0;
        end else begin
            cycles <= cycles + 1;
            if (yv) begin
                $fdisplay(fd, "%0256h", yd);
                $fflush(fd);
                ny <= ny + 1;
            end
            if (wb) begin
                if (nw == 0) t_first <= cycles;
                t_last <= cycles;
                nw <= nw + 1;
            end
        end
endmodule
`default_nettype wire
