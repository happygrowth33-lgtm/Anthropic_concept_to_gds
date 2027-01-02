// A simple memory with the name and the ports of hbm_ctrl_ram (EASY=1 in run.py): what the node and its link can do when HBM is no limit (R11), and small builds of the full width.
// It keeps the promises of hbm_ctrl and no more: a read sees the writes taken before it or with it, perhaps later ones; blocks come back in any order, each in one piece.
// One word per cycle and direction. +easy_busy=0..255: share of the cycles in which nothing is taken; +easy_rate=0..256: share of the cycles in which a word of a block comes.
`default_nettype none
module hbm_ctrl_ram import hbm_pkg::*, hbm4_pkg::init_cell, hbm4_pkg::word_key; #(
    parameter int N_PC  = 8,
    parameter int A_W   = 25,
    parameter int N_SID = 3,
    parameter int WB_LG = 7,
    parameter int RB_LG = 4,
    parameter int TAG_W = 5,
    localparam int DW   = 256 * N_PC
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire hbm_cfg_t       cfg,
    input  wire                 hw_valid,
    output logic                hw_ready,
    input  wire [A_W-1:0]       hw_addr,
    input  wire [DW-1:0]        hw_data,
    input  wire                 hr_valid,
    output logic                hr_ready,
    input  wire [A_W-1:0]       hr_addr,
    output logic                hd_valid,
    output logic [DW-1:0]       hd_data,
    input  wire                 kr_valid,
    output logic                kr_ready,
    input  wire [A_W-5:0]       kr_addr,
    input  wire [TAG_W-1:0]     kr_tag,
    output logic                kd_valid,
    output logic                kd_last,
    output logic [TAG_W-1:0]    kd_tag,
    output logic [DW-1:0]       kd_data,
`ifdef HBM_PIECES
    input  wire [15:0]          kr_mask,
    output logic [3:0]          kd_word,
`endif
    input  wire [2:0]           ph_nck,
    output logic                ph_col_v,
    output logic [1:0]          ph_col_p,
    output logic                ph_col_wr,
    output logic                ph_col_ap,
    output logic [PB_W-1:0]     ph_col_pb,
    output logic [COL_W-1:0]    ph_col_col,
    output logic [1:0]          ph_col_m,
    output logic                ph_row_v,
    output row_op_e             ph_row_op,
    output logic                ph_row_lane,
    output logic [PB_W-1:0]     ph_row_pb,
    output logic [ROW_W-1:0]    ph_row_row,
    output logic                ph_wd_v,
    output logic [2*DW-1:0]     ph_wd,
    input  wire                 ph_rd_v,
    input  wire [2*DW-1:0]      ph_rd,
    output hbm_stat_t           stat
);
    localparam int LAT = 60, NR = 48;
    assign {ph_col_v, ph_col_p, ph_col_wr, ph_col_ap, ph_col_pb, ph_col_col, ph_col_m, ph_row_v, ph_row_lane, ph_row_pb, ph_row_row, ph_wd_v, ph_wd} = '0;
    assign ph_row_op = row_op_e'(0);
    assign stat      = '0;
    int busy, rate, now;
    initial begin
        if ($value$plusargs("easy_busy=%d", busy) == 0) busy = 0;
        if ($value$plusargs("easy_rate=%d", rate) == 0) rate = 256;
    end

    logic [DW-1:0] mem [int];
    function automatic logic [DW-1:0] word(input logic [A_W-1:0] a);
        logic [DW-1:0] d;
        if (mem.exists(int'(a)) != 0) return mem[int'(a)];
        for (int i = 0; i < N_PC; i++) d[256*i +: 256] = init_cell(0, word_key(int'(a), N_SID));
        return d;
    endfunction

    // port R: in order
    int             hq_due  [$];
    logic [DW-1:0]  hq_d    [$];
    // port K
    logic [NR-1:0]          v, early;
    logic [A_W-5:0]         block [NR];
    logic [TAG_W-1:0]       tag   [NR];
    logic [15:0]            left  [NR];
    int                     due   [NR];
    logic [15:0][DW-1:0]    old   [NR];
    int                     cur, n;             // request that gives its words, -1: none; requests that are open
    logic                   up;
    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {hw_ready, hr_ready, kr_ready, hd_valid, kd_valid, kd_last} <= '0;
            v   = '0;
            cur = -1;
            n   = 0;
            now = 0;
            hq_due.delete();
            hq_d.delete();
        end else begin
            now++;
            if (hw_valid && hw_ready) mem[int'(hw_addr)] = hw_data;
            if (hr_valid && hr_ready) begin
                hq_due.push_back(now + LAT);
                hq_d.push_back(word(hr_addr));
            end
            hd_valid <= hq_due.size() != 0 && hq_due[0] <= now;
            if (hq_due.size() != 0 && hq_due[0] <= now) begin
                hd_data <= hq_d[0];
                void'(hq_due.pop_front());
                void'(hq_d.pop_front());
            end
            if (kr_valid && kr_ready) begin
                int s;
                s = 0;
                while (v[s]) s++;
                v[s]     = 1'b1;
                early[s] = 1'($urandom);        // the oldest contents that are allowed, or those at the time when the word comes
                block[s] = kr_addr;
                tag[s]   = kr_tag;
`ifdef HBM_PIECES
                left[s]  = kr_mask;
`else
                left[s]  = '1;
`endif
                due[s]   = now + LAT + int'($urandom & 63);
                if (early[s]) for (int i = 0; i < 16; i++) old[s][i] = word({kr_addr, 4'(i)});
                n++;
            end
            if (cur < 0) begin
                int k;
                k = int'($urandom % NR);
                for (int i = 0; i < NR && cur < 0; i++) if (v[(k + i) % NR] && due[(k + i) % NR] <= now) cur = (k + i) % NR;
            end
            kd_valid <= 1'b0;
            if (cur >= 0 && int'($urandom & 255) < rate) begin
                int w;
                w = 0;
                while (!left[cur][w]) w++;
                left[cur][w] = 1'b0;
                kd_valid <= 1'b1;
                kd_last  <= left[cur] == '0;
                kd_tag   <= tag[cur];
                kd_data  <= early[cur] ? old[cur][w] : word({block[cur], 4'(w)});
`ifdef HBM_PIECES
                kd_word  <= 4'(w);
`endif
                if (left[cur] == '0) begin
                    v[cur] = 1'b0;
                    cur    = -1;
                    n--;
                end
            end
            up = int'($urandom & 255) >= busy;
            hw_ready <= up;                     // the others only together with it, as in hbm_ctrl
            hr_ready <= up && int'($urandom & 255) >= busy;
            kr_ready <= up && int'($urandom & 255) >= busy && n < NR - 2;
        end
endmodule
`default_nettype wire
