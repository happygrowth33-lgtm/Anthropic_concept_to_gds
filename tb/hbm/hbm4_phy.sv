// hbm4_phy: PHY between the controller and N_PC device models (simulation only).
//
// The controller clock is 1 GHz, the device clock RATE/4 MHz: num/den device clocks per cycle on
// average. Cycle n holds the device clocks floor(n x num/den) up to the next such value, so two
// commands d cycles apart are never closer than floor(d x num/den). Commands and data pass a
// fixed delay in each direction; everything else is only sorting into device clocks:
//   the two pseudo-channels of a channel share the command pins. The even one gets its command in
//   the clock that the controller chose, the odd one a clock later (columns) or two (rows, since
//   an activate takes 1.5 clocks)
//   write data go out WL after their command, read data return when all bursts of a pair are in
`default_nettype none
module hbm4_phy
    import hbm_pkg::*, hbm4_pkg::*, hbm4_cfg_pkg::*;
#(
    parameter int N_PC   = 8,
    parameter int RATE   = 9375,
    parameter int PRESET = 0,
    parameter int PH     = 4,
    localparam int DW    = 256 * N_PC
) (
    input  wire                             clk,
    input  wire                             rst_n,

    output logic [2:0]                      ph_nck,
    input  wire                             ph_col_v,
    input  wire [1:0]                       ph_col_p,
    input  wire                             ph_col_wr,
    input  wire                             ph_col_ap,
    input  wire [PB_W-1:0]                  ph_col_pb,
    input  wire [COL_W-1:0]                 ph_col_col,
    input  wire [1:0]                       ph_col_m,
    input  wire                             ph_row_v,
    input  row_op_e                         ph_row_op,
    input  wire                             ph_row_lane,
    input  wire [PB_W-1:0]                  ph_row_pb,
    input  wire [ROW_W-1:0]                 ph_row_row,
    input  wire                             ph_wd_v,
    input  wire [2*DW-1:0]                  ph_wd,
    output logic                            ph_rd_v,
    output logic [2*DW-1:0]                 ph_rd,

    output logic [2:0]                      n_ck,
    output row_cmd_t [N_PC-1:0][PH-1:0]     row,
    output col_cmd_t [N_PC-1:0][PH-1:0]     col,
    output logic [N_PC-1:0][PH-1:0]         wd_valid,
    output logic [N_PC-1:0][PH-1:0][255:0]  wd_data,
    input  wire  [N_PC-1:0][PH-1:0]         rd_valid,
    input  wire  [N_PC-1:0][PH-1:0][255:0]  rd_data,

    output logic [31:0]                     n_err       // pins used twice, or write data too late
);
    hbm4_dev_t T;
    initial T = hbm4_dev(run_rate(RATE), run_preset(PRESET));
    localparam int SL = 64;                             // device clocks that can be planned ahead
    localparam int D  = PHY_CMD;
    localparam int RD_WAIT = PHY_RD - 1;

    typedef struct { bit v; bit w; int n; } wslot_t;    // write data: which word of which pair
    typedef struct { longint due; logic [1:0] m; } rpend_t;

    row_cmd_t       rs [2][SL];
    col_cmd_t       cs [2][SL];
    wslot_t         ws [2][SL];
    bit             rpin [SL], cpin [SL];
    logic [2*DW-1:0] wdat [16];
    int             w_cmd, w_dat;                       // write pairs announced, arrived
    int             acc;
    logic [2:0]     nq [D+3];                           // clocks per cycle; nq[2] belongs to the commands seen now
    longint         ck_ctl, ck_dev;                     // device clock at the start of the cycle, controller and device side
    longint         ck_out;                             // the device has shown everything before this clock
    rpend_t         rp [$];
    logic [255:0]   rf [N_PC][$];
    logic [2*DW-1:0] rq [$];
    longint         rt [$];
    longint         cyc;

    function automatic int slot(input longint x);
        return int'(x % longint'(SL));
    endfunction

    // Two commands on the same pins in the same clock
    function automatic void pin(ref bit p [SL], input longint x);
        if (p[slot(x)]) n_err = n_err + 1;
        p[slot(x)] = 1'b1;
    endfunction

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            for (int g = 0; g < 2; g++)
                for (int i = 0; i < SL; i++) begin
                    rs[g][i] = '0;
                    cs[g][i] = '0;
                    ws[g][i] = '{1'b0, 1'b0, 0};
                    rpin[i]  = 1'b0;
                    cpin[i]  = 1'b0;
                end
            for (int i = 0; i < D + 3; i++) nq[i] = '0;
            for (int i = 0; i < N_PC; i++) rf[i].delete();
            rp.delete(); rq.delete(); rt.delete();
            w_cmd = 0; w_dat = 0; acc = 0; ck_ctl = 0; ck_dev = 0; ck_out = 0; cyc = 0;
            n_err = 0;
            ph_nck <= '0; ph_rd_v <= 1'b0; n_ck <= '0;
            row <= '0; col <= '0; wd_valid <= '0;
        end else begin
            cyc = cyc + 1;
            // ---- commands into device clocks
            if (ph_row_v)
                for (int g = 0; g < 2; g++) begin
                    longint x;
                    x = ck_ctl + longint'(2 * g);
                    pin(rpin, x);
                    if (ph_row_op == ROW_ACT) pin(rpin, x + 1);
                    rs[g][slot(x)] = '{v: 1'b1, op: ph_row_op == ROW_ACT ? C_ACT : ph_row_op == ROW_PRE ? C_PRE : C_REFPB,
                                            sid: ph_row_pb[BA_W +: 2], bg: ph_row_lane, ba: ph_row_pb[BA_W-1:0], row: ph_row_row};
                end
            if (ph_col_v) begin
                for (int g = 0; g < 2; g++)
                    for (int w = 0; w < 2; w++)
                        if (ph_col_m[w]) begin
                            longint x;
                            int     o;
                            o = int'(ph_col_p) + 2 * w + g;
                            x = ck_ctl + longint'(o);
                            pin(cpin, x);
                            cs[g][slot(x)] = '{v: 1'b1, wr: ph_col_wr, ap: ph_col_ap, sid: ph_col_pb[BA_W +: 2], bg: 1'(w),
                                                    ba: ph_col_pb[BA_W-1:0], col: ph_col_col};
                            if (ph_col_wr) ws[g][slot(x + longint'(T.WL))] = '{1'b1, 1'(w), w_cmd};
                        end
                if (ph_col_wr) w_cmd = w_cmd + 1;
                else begin
                    int o;
                    o = int'(ph_col_p) + 3 + T.RL + T.BL;       // last burst of the odd pseudo-channel
                    rp.push_back('{due: ck_ctl + longint'(o), m: ph_col_m});
                end
            end
            if (ph_wd_v) begin
                wdat[w_dat % 16] = ph_wd;
                w_dat = w_dat + 1;
            end
            ck_ctl = ck_ctl + longint'(nq[2]);

            // ---- the device gets the clocks of the cycle D cycles ago
            n_ck     <= nq[D+1];
            wd_valid <= '0;
            for (int e = 0; e < PH; e++) begin
                int s;
                s = slot(ck_dev + longint'(e));
                for (int i = 0; i < N_PC; i++) begin
                    row[i][e] <= '0;
                    col[i][e] <= '0;
                end
                if (e < int'(nq[D+1])) begin
                    for (int i = 0; i < N_PC; i++) begin
                        row[i][e] <= rs[i % 2][s];
                        col[i][e] <= cs[i % 2][s];
                        if (ws[i % 2][s].v) begin
                            wd_valid[i][e] <= 1'b1;
                            wd_data[i][e]  <= wdat[ws[i % 2][s].n % 16][(ws[i % 2][s].w ? DW : 0) + 256 * i +: 256];
                            if (ws[i % 2][s].n >= w_dat) n_err = n_err + 1;
                        end
                    end
                    for (int g = 0; g < 2; g++) begin
                        rs[g][s] = '0;
                        cs[g][s] = '0;
                        ws[g][s].v = 1'b0;
                    end
                    rpin[s] = 1'b0;
                    cpin[s] = 1'b0;
                end
            end
            ck_dev = ck_dev + longint'(nq[D+1]);

            // ---- read data
            for (int i = 0; i < N_PC; i++)
                for (int e = 0; e < PH; e++) if (rd_valid[i][e]) rf[i].push_back(rd_data[i][e]);
            if (rp.size() != 0 && rp[0].due < ck_out) begin
                logic [2*DW-1:0] pair;
                pair = '0;
                for (int i = 0; i < N_PC; i++)
                    for (int w = 0; w < 2; w++)
                        if (rp[0].m[w]) begin
                            if (rf[i].size() == 0) n_err = n_err + 1;
                            else pair[(w * DW + 256 * i) +: 256] = rf[i].pop_front();
                        end
                rq.push_back(pair);
                rt.push_back(cyc + longint'(RD_WAIT));
                void'(rp.pop_front());
            end
            ck_out = ck_dev - longint'(nq[D+1]);        // clocks handed over now show their data in the next cycle but one
            ph_rd_v <= 1'b0;
            if (rt.size() != 0 && rt[0] <= cyc) begin
                ph_rd_v <= 1'b1;
                ph_rd   <= rq.pop_front();
                void'(rt.pop_front());
            end

            // ---- clock ratio, announced two cycles ahead
            for (int i = D + 2; i > 0; i--) nq[i] = nq[i-1];
            acc    = acc + T.num;
            nq[0]  = 3'(acc / T.den);
            acc    = acc % T.den;
            ph_nck <= nq[0];
        end
endmodule
`default_nettype wire
