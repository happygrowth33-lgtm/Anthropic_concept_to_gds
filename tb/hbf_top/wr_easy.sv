// The smallest write path that keeps the rules of rtl/hbf/hbf_wr_core.sv, with the same ports: one page per AXI port
// at a time, one program or erase in the whole channel at a time. For tests of everything around it (WR=easy).
`default_nettype none
/* verilator lint_off SYNCASYNCNET */
module hbf_wr_core
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int PL_LG  = 7,
    parameter int BLK_LG = 10,
    parameter int LB_W   = 6,
    parameter int UN_LG  = 6
) (
    input  wire                             clk,
    input  wire                             rst_n,
    output logic                            wr_idle,
    input  wire  [7:0]                      cfg_max_units,
    input  wire  [31:0]                     cfg_t_collect,
    input  wire  [7:0]                      cfg_max_prog,
    input  wire  [7:0]                      cfg_max_erase,
    input  wire                             cfg_severe,
    input  wire                             stop,
    input  wire                             flush,
    input  wire  [3:0]                      aw_valid,
    output logic [3:0]                      aw_ready,
    input  wire  [3:0][ID_W-1:0]            aw_id,
    input  wire  [3:0][ADDR_W-1:0]          aw_addr,
    input  wire  [3:0][7:0]                 aw_len,
    input  wire  [3:0][USER_W-1:0]          aw_user,
    input  wire  [3:0]                      w_valid,
    output logic [3:0]                      w_ready,
    input  wire  [3:0][511:0]               w_data,
    input  wire  [3:0]                      w_last,
    output logic [3:0]                      b_valid,
    input  wire  [3:0]                      b_ready,
    output logic [3:0][ID_W-1:0]            b_id,
    output logic [3:0][2:0]                 b_resp,
    output logic [3:0][USER_W-1:0]          b_user,
    input  wire                             pw_valid,
    input  wire  [PAGE_W-1:0]               pw_page,
    input  wire  [PL_LG:0]                  pw_tag,
    output logic                            pw_hit,
    output logic                            pw_part,
    output logic                            fw_valid,
    input  wire                             fw_ready,
    output logic [PL_LG:0]                  fw_tag,
    output logic [4:0]                      fw_pair,
    output logic [1:0]                      fw_there,
    output logic [1:0][511:0]               fw_data,
    output logic                            inv_valid,
    output logic [PAGE_W-1:0]               inv_page,
    output logic                            inv_block,
    output logic [(1<<PL_LG)-1:0]           wr_busy,
    input  wire  [(1<<PL_LG)-1:0]           rd_lat,
    output logic                            wb_valid,
    input  wire                             wb_ready,
    output logic [2:0]                      wb_op,
    output logic [LB_W+PL_LG-1:0]           wb_block,
    output logic [BLK_LG-1:0]               wb_page,
    input  wire                             wa_valid,
    input  wire  [3:0]                      wa_status,
    input  wire  [2:0]                      wa_info,
    input  wire  [PB_W-1:0]                 wa_phys,
    input  wire                             wa_erase,
    input  wire  [NEXT_W-1:0]               wa_next,
    input  wire                             er_valid,
    output logic                            er_ready,
    input  wire  [PL_LG-1:0]                er_plane,
    input  wire  [PB_W-1:0]                 er_phys,
    output logic                            ed_valid,
    output logic [PL_LG-1:0]                ed_plane,
    output logic                            ed_fail,
    input  wire                             ib_valid,
    output logic                            ib_ready,
    input  wire  [LB_W+PL_LG-1:0]           ib_block,
    input  wire                             lp_req,
    input  wire  [PL_LG-1:0]                lp_plane,
    output logic                            lp_gnt,
    output logic [1:0]                      wc_valid,
    input  wire  [1:0]                      wc_ready,
    output logic [1:0][2:0]                 wc_op,
    output logic [1:0][PL_LG-1:0]           wc_plane,
    output logic [1:0][PB_W+BLK_LG-1:0]     wc_row,
    output logic [1:0]                      wi_valid,
    output logic [1:0][PL_LG-1:0]           wi_plane,
    output logic [1:0][4:0]                 wi_beat,
    output logic [1:0][2*CW_W-1:0]          wi_data,
    input  wire  [(1<<PL_LG)-1:0]           np_idle,
    input  wire  [(1<<PL_LG)-1:0]           np_fail,
    output logic                            we_valid,
    input  wire                             we_ready,
    output event_t                          we_event,
    output logic [31:0]                     st_units,
    output logic [31:0]                     st_pages,
    output logic [31:0]                     st_erases
);
    typedef enum logic [2:0] {FREE, FILL, FULL, WORK, OVER} unit_t;
    unit_t                      st    [4];
    logic [PAGE_W-1:0]          page  [4];
    logic [63:0]                there [4];
    logic [511:0]               mem   [4][64];
    logic [ID_W-1:0]            cid   [4][64];
    logic [6:0]                 n_c   [4];      // commands taken
    logic [6:0]                 n_a   [4];      // answered
    logic [6:0]                 n_d   [4];      // whose data are complete
    logic [31:0]                age   [4];
    logic [3:0]                 stat  [4];
    logic [2:0]                 info  [4];
    logic [3:0]                 wbusy;          // a burst of data is on its way
    logic [5:0]                 wbt   [4];
    logic [5:0]                 watch [4];      // forwarded pages under way
    logic [11:0]                pause [4];      // not its turn yet, ask again later

    function automatic logic [LB_W+PL_LG-1:0] block_of(input logic [PAGE_W-1:0] pg);
        return {pg[PL_LG+BLK_LG +: LB_W], pg[PL_LG-1:0]};
    endfunction

    // ------------------------------------------------------------ host
    logic [3:0] taken;                          // another port has this block
    always_comb
        for (int p = 0; p < 4; p++) begin
            taken[p] = 1'b0;
            for (int o = 0; o < 4; o++)
                if (o != p && st[o] != FREE && page[o] == aw_addr[p][34:12]) taken[p] = 1'b1;
            aw_ready[p] = !wbusy[p] && (st[p] == FREE ? !taken[p] : st[p] == FILL && page[p] == aw_addr[p][34:12] && n_a[p] == 0);
            w_ready[p]  = wbusy[p];
            b_valid[p]  = st[p] == OVER && n_a[p] < n_d[p];
            b_id[p]     = cid[p][n_a[p][5:0]];
            b_resp[p]   = stat[p] == 4'd0 ? RESP_OKAY : RESP_SLVERR;
            b_user[p]   = {info[p], stat[p], 2'b00};
        end

    // ------------------------------------------------------------ one page after the other
    typedef enum logic [4:0] {IDLE, ASK, ASKW, PLANE, LAT, OPEN, OPENW, ERASE, ERW, LOAD, PROG, PRW, REP, REPW, INV, BACK, J_LAT, J_ERASE, J_ERW, I_INV, L_LAT, LEND} step_t;
    step_t                      s;
    logic [1:0]                 u;              // the unit
    logic [7:0]                 t;
    logic [PL_LG-1:0]           pl;
    logic [PB_W-1:0]            phys;
    logic                       bad;
    logic [LB_W+PL_LG-1:0]      ibq;
    wire  [LB_W+PL_LG-1:0]      ublk = block_of(page[u]);
    wire  [BLK_LG-1:0]          upg  = page[u][PL_LG +: BLK_LG];
    wire                        c    = pl[0];

    // data: scramble, encode, two words per cycle
    logic [5:0]                 ld;             // pairs sent
    logic [1:0]                 e_v, e_o;
    logic [1:0][4:0]            e_t;
    logic [1:0][CW_W-1:0]       e_c;
    for (genvar i = 0; i < 2; i++) begin : enc
        logic [511:0] pat;
        assign e_v[i] = s == LOAD && ld < 6'd32;
        hbf_scr u_scr (.pg(10'(upg)), .plane(8'(pl)), .beat({ld[4:0], 1'(i)}), .pat);
        bch_enc #(.TAG_W(5)) u_enc (.clk, .rst_n, .i_valid(e_v[i]), .i_tag(ld[4:0]), .i_data(mem[u][{ld[4:0], 1'(i)}] ^ pat),
                                    .o_valid(e_o[i]), .o_tag(e_t[i]), .o_code(e_c[i]));
    end
    always_comb
        for (int k = 0; k < 2; k++) begin
            wi_valid[k] = e_o[0] && 1'(k) == c;
            wi_plane[k] = pl;
            wi_beat[k]  = e_t[0];
            wi_data[k]  = {e_c[1], e_c[0]};
            wc_valid[k] = (s == ERASE || s == PROG || s == J_ERASE) && t == '0 && 1'(k) == c;
            wc_op[k]    = s == PROG ? OP_PROG : OP_ERASE;
            wc_plane[k] = pl;
            wc_row[k]   = {phys, s == PROG ? upg : '0};
        end
    assign wb_valid = s == ASK || s == OPEN || s == REP;
    assign wb_op    = s == ASK ? WB_ASK : s == OPEN ? WB_OPEN : bad ? (wi_none ? WB_ERFAIL : WB_FAIL) : WB_DONE;
    assign wb_block = ublk;
    assign wb_page  = upg;
    logic wi_none;                              // the erase has failed, nothing was loaded
    assign er_ready = s == IDLE && t == '0 && !ib_valid;
    assign lp_gnt   = s == LEND;
    assign ib_ready = s == I_INV && t == 8'd2;

    logic [3:0] left, others;
    always_comb begin
        left = '0; others = '0;
        for (int p = 0; p < 4; p++) left[p] = st[p] == FULL && pause[p] == '0 && watch[p] == '0;
        for (int p = 0; p < 4; p++) others[p] = st[p] inside {FILL, FULL} && 2'(p) != u && block_of(page[p]) == ublk && page[p] < page[u];
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            for (int p = 0; p < 4; p++) begin
                st[p] <= FREE; there[p] <= '0; n_c[p] <= '0; n_a[p] <= '0; n_d[p] <= '0; age[p] <= '0; stat[p] <= '0; info[p] <= '0;
                pause[p] <= '0; wbt[p] <= '0;
            end
            wbusy <= '0; s <= IDLE; u <= '0; t <= '0; wr_busy <= '0; inv_valid <= 1'b0; ed_valid <= 1'b0; ed_fail <= 1'b0; we_valid <= 1'b0;
            st_units <= '0; st_pages <= '0; st_erases <= '0; ld <= '0; bad <= 1'b0; wi_none <= 1'b0; inv_block <= 1'b0; phys <= '0; pl <= '0;
        end else begin
            inv_valid <= 1'b0;
            inv_block <= 1'b0;
            ed_valid  <= 1'b0;
            if (we_ready) we_valid <= 1'b0;
            for (int p = 0; p < 4; p++) begin
                if (pause[p] != '0) pause[p] <= pause[p] - 1'b1;
                if (aw_valid[p] && aw_ready[p]) begin
                    if (st[p] == FREE) begin
                        st[p]     <= FILL;
                        page[p]   <= aw_addr[p][34:12];
                        there[p]  <= '0;
                        age[p]    <= '0;
                        n_c[p]    <= 7'd1;
                        n_d[p]    <= '0;
                        n_a[p]    <= '0;
                        stat[p]   <= '0;
                        info[p]   <= '0;
                        cid[p][0] <= aw_id[p];
                        st_units  <= st_units + 1;
                        inv_valid <= 1'b1;
                        inv_page  <= aw_addr[p][34:12];
                    end else begin
                        n_c[p] <= n_c[p] + 1'b1;
                        cid[p][n_c[p][5:0]] <= aw_id[p];
                    end
                    wbusy[p] <= 1'b1;
                    wbt[p]   <= aw_addr[p][11:6];
                end
                if (w_valid[p] && w_ready[p]) begin
                    if (!flush) begin
                        mem[p][wbt[p]]   <= w_data[p];
                        there[p][wbt[p]] <= 1'b1;
                    end
                    wbt[p] <= wbt[p] + 1'b1;
                    if (w_last[p]) begin
                        wbusy[p] <= 1'b0;
                        n_d[p]   <= n_d[p] + 1'b1;
                    end
                end
                if (st[p] == FILL) begin
                    age[p] <= age[p] + 1;
                    if (&there[p] && !wbusy[p]) st[p] <= FULL;
                    else if ((stop || flush || (cfg_t_collect != '1 && age[p] > cfg_t_collect)) && !wbusy[p]) begin
                        st[p]   <= OVER;
                        stat[p] <= stop || flush ? 4'hD : 4'h5;
                        info[p] <= stop || flush ? 3'd3 : 3'd0;
                    end
                end
                if (st[p] == FULL && cfg_severe) begin
                    st[p]   <= OVER;
                    stat[p] <= ST_BLOCKED;
                    info[p] <= INF_SEVERE;
                end
                if (b_valid[p] && b_ready[p]) begin
                    n_a[p] <= n_a[p] + 1'b1;
                    if (n_a[p] + 7'd1 == n_c[p]) st[p] <= FREE;
                end
            end

            if (t != '0) t <= t - 1'b1;
            case (s)
                IDLE: if (t == '0) begin
                    if (ib_valid) begin
                        s   <= I_INV;
                        t   <= 8'd6;
                        ibq <= ib_block;
                    end else if (er_valid) begin
                        s    <= J_LAT;
                        pl   <= er_plane;
                        phys <= er_phys;
                        wr_busy[er_plane] <= 1'b1;
                        t    <= 8'd4;
                    end else if (lp_req) begin
                        s    <= L_LAT;
                        pl   <= lp_plane;
                        wr_busy[lp_plane] <= 1'b1;
                        t    <= 8'd4;
                    end else
                        for (int p = 0; p < 4; p++) if (left[p] && s == IDLE && !cfg_severe) begin
                            s     <= ASK;
                            u     <= 2'(p);
                        end
                end
                ASK:  if (wb_ready) s <= ASKW;
                ASKW: if (wa_valid) begin
                    if (wa_status != '0) begin
                        {st[u], stat[u], info[u]} <= {OVER, wa_status, wa_info};
                        s <= IDLE;
                    end else if (upg != '0 && wa_next != NEXT_W'(upg)) begin
                        if (others == '0 || wa_next > NEXT_W'(upg)) begin
                            {st[u], stat[u], info[u]} <= {OVER, wa_next > NEXT_W'(upg) ? 4'h2 : 4'h6, wa_next > NEXT_W'(upg) ? 3'd0 : 3'd1};
                        end else pause[u] <= 12'd200;
                        s <= IDLE;
                    end else begin
                        st[u] <= WORK;
                        pl    <= page[u][PL_LG-1:0];
                        s     <= PLANE;
                    end
                end
                PLANE: begin
                    wr_busy[pl] <= 1'b1;
                    t <= 8'd4;
                    s <= LAT;
                end
                LAT:  if (t == '0 && !rd_lat[pl] && np_idle[pl]) s <= OPEN;
                OPEN: if (wb_ready) s <= OPENW;
                OPENW: if (wa_valid) begin
                    phys <= wa_phys;
                    bad  <= 1'b0;
                    ld   <= '0;
                    wi_none <= 1'b0;
                    if (wa_status != '0) begin
                        {stat[u], info[u]} <= {wa_status, wa_info};
                        s <= INV;
                    end else s <= wa_erase ? ERASE : LOAD;
                end
                ERASE: if (t == '0 && wc_ready[c]) begin
                    s <= ERW;
                    t <= 8'd6;
                end
                ERW: if (t == '0 && np_idle[pl]) begin
                    st_erases <= st_erases + 1;
                    bad     <= np_fail[pl];
                    wi_none <= np_fail[pl];
                    s       <= np_fail[pl] ? REP : LOAD;
                end
                LOAD: begin
                    if (ld < 6'd32) ld <= ld + 1'b1;
                    else if (e_o == '0) begin
                        s <= PROG;
                        t <= 8'd2;
                    end
                end
                PROG: if (t == '0 && wc_ready[c]) begin
                    s <= PRW;
                    t <= 8'd6;
                end
                PRW: if (t == '0 && np_idle[pl]) begin
                    bad <= np_fail[pl];
                    if (!np_fail[pl]) st_pages <= st_pages + 1;
                    s   <= REP;
                    if (np_fail[pl]) begin
                        we_valid <= 1'b1;
                        we_event <= '{kind: EV_PROG, code: 4'd7, info: '0, lvl: '0, phys: phys, page: page[u]};
                        {stat[u], info[u]} <= {4'h7, 3'd0};
                    end
                end
                REP:  if (wb_ready) s <= REPW;
                REPW: if (wa_valid) begin
                    if (bad && wi_none) begin           // the erase failed: another block, or none
                        phys    <= wa_phys;
                        bad     <= 1'b0;
                        wi_none <= 1'b0;
                        if (wa_status != '0) begin
                            {stat[u], info[u]} <= {wa_status, wa_info};
                            s <= INV;
                        end else s <= wa_erase ? ERASE : LOAD;
                    end else s <= INV;
                end
                INV: begin
                    inv_valid <= 1'b1;
                    inv_page  <= page[u];
                    inv_block <= upg == '0;
                    t <= 8'd4;
                    s <= BACK;
                end
                BACK: if (t == '0) begin
                    wr_busy[pl] <= 1'b0;
                    if (watch[u] == '0) begin
                        st[u] <= OVER;
                        s     <= IDLE;
                        t     <= 8'd2;
                    end
                end
                J_LAT: if (t == '0 && !rd_lat[pl] && np_idle[pl]) s <= J_ERASE;
                J_ERASE: if (t == '0 && wc_ready[c]) begin
                    s <= J_ERW;
                    t <= 8'd6;
                end
                J_ERW: if (t == '0 && np_idle[pl]) begin
                    st_erases <= st_erases + 1;
                    ed_valid  <= 1'b1;
                    ed_plane  <= pl;
                    ed_fail   <= np_fail[pl];
                    wr_busy[pl] <= 1'b0;
                    s <= IDLE;
                    t <= 8'd2;
                end
                L_LAT: if (!lp_req) s <= LEND;
                       else if (t == '0 && !rd_lat[pl] && np_idle[pl]) s <= LEND;
                LEND: if (!lp_req) begin
                    wr_busy[pl] <= 1'b0;
                    s <= IDLE;
                    t <= 8'd2;
                end
                I_INV: begin
                    if (t == 8'd5) begin
                        inv_valid <= 1'b1;
                        inv_block <= 1'b1;
                        inv_page  <= '0;
                        inv_page[PL_LG+BLK_LG +: LB_W] <= ibq[LB_W+PL_LG-1:PL_LG];
                        inv_page[PL_LG-1:0]            <= ibq[PL_LG-1:0];
                        for (int p = 0; p < 4; p++) if (st[p] == FULL && block_of(page[p]) == ibq) {st[p], stat[p], info[p]} <= {OVER, 4'h6, 3'd1};
                    end
                    if (t == '0) s <= IDLE;
                end
                default: s <= IDLE;
            endcase
        end

    assign wr_idle = s == IDLE && t == '0 && st[0] == FREE && st[1] == FREE && st[2] == FREE && st[3] == FREE && !er_valid;

    // ------------------------------------------------------------ reads that meet a page of a write
    logic [PL_LG+2:0]   q [$];                  // {unit, buffer}
    logic [4:0]         pair;
    logic [3:0]         look;
    always_comb
        for (int p = 0; p < 4; p++) look[p] = st[p] inside {FILL, FULL, WORK} && page[p] == pw_page;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            q.delete();
            pw_hit <= 1'b0; pw_part <= 1'b0; fw_valid <= 1'b0; pair <= '0;
            for (int p = 0; p < 4; p++) watch[p] <= '0;
        end else begin
            pw_hit  <= pw_valid && look != '0;
            pw_part <= 1'b0;
            for (int p = 0; p < 4; p++) if (pw_valid && look[p] && there[p] != '0) begin
                pw_part <= 1'b1;
                q.push_back({2'(p), pw_tag});
                watch[p] <= watch[p] + 1'b1;
            end
            if (fw_valid && fw_ready) begin
                fw_valid <= 1'b0;
                pair     <= pair + 1'b1;
                if (&pair) begin
                    watch[q[0][PL_LG+2:PL_LG+1]] <= watch[q[0][PL_LG+2:PL_LG+1]] - 1'b1;
                    void'(q.pop_front());
                end
            end else if (!fw_valid && q.size() != 0) begin
                automatic logic [1:0] o = q[0][PL_LG+2:PL_LG+1];
                fw_valid <= 1'b1;
                fw_tag   <= q[0][PL_LG:0];
                fw_pair  <= pair;
                fw_there <= {there[o][{pair, 1'b1}], there[o][{pair, 1'b0}]};
                fw_data  <= {mem[o][{pair, 1'b1}], mem[o][{pair, 1'b0}]};
            end
        end
endmodule
`default_nettype wire
