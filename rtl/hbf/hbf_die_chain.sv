// hbf_die_chain: hbf_pins as it is built on the die: STAGES macros hbf_die_pins one below the other for each of the two core-die
// channels. Ports and behaviour are those of hbf_pins, but for clock and reset, which come once per channel.
`default_nettype none
module hbf_die_chain #(
    parameter int PL_LG  = 7,                   // 2**PL_LG planes, plane p on core-die channel p[0]
    parameter int ROW_W  = 17,
    parameter int DAT_W  = 1152,
    parameter int STAGES = 4                    // 0: wires only
) (
    input  wire  [1:0]                      clk,                // from the strip, together with its data, for each channel
    input  wire  [1:0]                      rst_n,

    input  wire  [1:0]                      l_nc_valid,
    output logic [1:0]                      l_nc_ready,
    input  wire  [1:0][2:0]                 l_nc_op,
    input  wire  [1:0][PL_LG-1:0]           l_nc_plane,
    input  wire  [1:0][ROW_W-1:0]           l_nc_row,
    input  wire  [1:0][2:0]                 l_nc_lvl,
    output logic [1:0]                      l_nr_ready,
    output logic [(1<<PL_LG)-1:0]           l_np_data,
    output logic [(1<<PL_LG)-1:0]           l_np_idle,
    output logic [(1<<PL_LG)-1:0]           l_np_fail,
    input  wire  [1:0]                      l_nd_valid,
    input  wire  [1:0][PL_LG-1:0]           l_nd_plane,
    input  wire  [1:0][4:0]                 l_nd_beat,
    input  wire  [1:0]                      l_nd_free,
    output logic [1:0]                      l_nq_valid,
    output logic [1:0][DAT_W-1:0]           l_nq_data,
    input  wire  [1:0]                      l_ni_valid,
    input  wire  [1:0][PL_LG-1:0]           l_ni_plane,
    input  wire  [1:0][4:0]                 l_ni_beat,
    input  wire  [1:0][DAT_W-1:0]           l_ni_data,

    output logic [1:0]                      nc_valid,
    input  wire  [1:0]                      nc_ready,
    output logic [1:0][2:0]                 nc_op,
    output logic [1:0][PL_LG-1:0]           nc_plane,
    output logic [1:0][ROW_W-1:0]           nc_row,
    output logic [1:0][2:0]                 nc_lvl,
    input  wire  [1:0]                      nr_ready,
    input  wire  [(1<<PL_LG)-1:0]           np_data,
    input  wire  [(1<<PL_LG)-1:0]           np_idle,
    input  wire  [(1<<PL_LG)-1:0]           np_fail,
    output logic [1:0]                      nd_valid,
    output logic [1:0][PL_LG-1:0]           nd_plane,
    output logic [1:0][4:0]                 nd_beat,
    output logic [1:0]                      nd_free,
    input  wire  [1:0]                      nq_valid,
    input  wire  [1:0][DAT_W-1:0]           nq_data,
    output logic [1:0]                      ni_valid,
    output logic [1:0][PL_LG-1:0]           ni_plane,
    output logic [1:0][4:0]                 ni_beat,
    output logic [1:0][DAT_W-1:0]           ni_data
);
    localparam int NP  = 1 << (PL_LG - 1);
    localparam int C_W = 3 + PL_LG + ROW_W + 3;
    localparam int T_W = PL_LG + 5;

    for (genvar c = 0; c < 2; c++) begin : ch
        wire  [STAGES:0]            ck, rn;
        logic [STAGES:0]            cv, cr, nr, dv, qv, iv;
        logic [STAGES:0][C_W-1:0]   cd;
        logic [STAGES:0][NP-1:0]    pd, pi, pf;
        logic [STAGES:0][T_W:0]     dd;
        logic [STAGES:0][T_W-1:0]   it;
        logic [STAGES:0][DAT_W-1:0] qd, id;
        assign ck[0] = clk[c];
        assign rn[0] = rst_n[c];
        assign cv[0] = l_nc_valid[c];
        assign cd[0] = {l_nc_op[c], l_nc_plane[c], l_nc_row[c], l_nc_lvl[c]};
        assign dv[0] = l_nd_valid[c];
        assign dd[0] = {l_nd_plane[c], l_nd_beat[c], l_nd_free[c]};
        assign iv[0] = l_ni_valid[c];
        assign it[0] = {l_ni_plane[c], l_ni_beat[c]};
        assign id[0] = l_ni_data[c];
        assign l_nc_ready[c] = cr[0];
        assign l_nr_ready[c] = nr[0];
        assign l_nq_valid[c] = qv[0];
        assign l_nq_data[c]  = qd[0];

        assign nc_valid[c] = cv[STAGES];
        assign {nc_op[c], nc_plane[c], nc_row[c], nc_lvl[c]} = cd[STAGES];
        assign nd_valid[c] = dv[STAGES];
        assign {nd_plane[c], nd_beat[c], nd_free[c]} = dd[STAGES];
        assign ni_valid[c] = iv[STAGES];
        assign {ni_plane[c], ni_beat[c]} = it[STAGES];
        assign ni_data[c]  = id[STAGES];
        assign cr[STAGES]  = nc_ready[c];
        assign nr[STAGES]  = nr_ready[c];
        assign qv[STAGES]  = nq_valid[c];
        assign qd[STAGES]  = nq_data[c];
        for (genvar k = 0; k < NP; k++) begin : plane
            assign pd[STAGES][k] = np_data[2*k+c];
            assign pi[STAGES][k] = np_idle[2*k+c];
            assign pf[STAGES][k] = np_fail[2*k+c];
            assign l_np_data[2*k+c] = pd[0][k];
            assign l_np_idle[2*k+c] = pi[0][k];
            assign l_np_fail[2*k+c] = pf[0][k];
        end
        for (genvar s = 0; s < STAGES; s++) begin : step
            hbf_die_pins #(.PL_LG(PL_LG), .ROW_W(ROW_W), .DAT_W(DAT_W)) u (
                .clk(ck[s]), .rst_n(rn[s]), .clk_o(ck[s+1]), .rst_n_o(rn[s+1]),
                .u_nc_valid(cv[s]), .u_nc_ready(cr[s]), .u_nc(cd[s]), .u_nr_ready(nr[s]), .u_np_data(pd[s]), .u_np_idle(pi[s]), .u_np_fail(pf[s]),
                .u_nd_valid(dv[s]), .u_nd(dd[s]), .u_nq_valid(qv[s]), .u_nq_data(qd[s]), .u_ni_valid(iv[s]), .u_ni(it[s]), .u_ni_data(id[s]),
                .d_nc_valid(cv[s+1]), .d_nc_ready(cr[s+1]), .d_nc(cd[s+1]), .d_nr_ready(nr[s+1]), .d_np_data(pd[s+1]), .d_np_idle(pi[s+1]), .d_np_fail(pf[s+1]),
                .d_nd_valid(dv[s+1]), .d_nd(dd[s+1]), .d_nq_valid(qv[s+1]), .d_nq_data(qd[s+1]), .d_ni_valid(iv[s+1]), .d_ni(it[s+1]), .d_ni_data(id[s+1]));
        end
    end
endmodule
`default_nettype wire
