// hbf_pins: registers on the long wires between the logic of a channel, which stands under its UCIe module at the edge
// of the die, and the vertical connections to the core dies in the middle, about 5 mm away.
//
// STAGES registers in each direction; l_* is the side of the logic, the other side goes to the pins. Commands have
// valid and ready at every stage. All the rest runs through without a stop, so signals that change together
// arrive together, and data can overtake a command that has to wait, never the other way round. State and data of the
// core dies come 2 * STAGES cycles later than without these registers. After a reset every plane looks busy.
`default_nettype none
module hbf_pins #(
    parameter int PL_LG  = 7,                   // 2**PL_LG planes, plane p on core-die channel p[0]
    parameter int ROW_W  = 17,
    parameter int DAT_W  = 1152,                // cells that go over a core-die channel in a cycle
    parameter int STAGES = 4                    // 0: wires only
) (
    input  wire                             clk,
    input  wire                             rst_n,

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
    localparam int NP  = 1 << PL_LG;
    localparam int C_W = 3 + PL_LG + ROW_W + 3;
    localparam int D_W = PL_LG + 5 + 1;
    localparam int I_W = PL_LG + 5 + DAT_W;

    // ------------------------------------------------------------ state of the planes and dies
    logic [STAGES:0][3*NP+1:0] st;
    assign st[0] = {np_data, np_idle, np_fail, nr_ready};
    assign {l_np_data, l_np_idle, l_np_fail, l_nr_ready} = st[STAGES];
    for (genvar s = 0; s < STAGES; s++) begin : state
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) st[s+1] <= '0;
            else        st[s+1] <= st[s];
    end

    for (genvar c = 0; c < 2; c++) begin : ch
        // -------------------------------------------------------- commands
        logic [STAGES:0]          cv, cr;
        logic [STAGES:0][C_W-1:0] cd;
        assign cv[0]         = l_nc_valid[c];
        assign cd[0]         = {l_nc_op[c], l_nc_plane[c], l_nc_row[c], l_nc_lvl[c]};
        assign l_nc_ready[c] = cr[0];
        assign nc_valid[c]   = cv[STAGES];
        assign cr[STAGES]    = nc_ready[c];
        assign {nc_op[c], nc_plane[c], nc_row[c], nc_lvl[c]} = cd[STAGES];
        for (genvar s = 0; s < STAGES; s++) begin : cmd
            hbf_fifo #(.W(C_W), .LG(1)) u_c (.clk, .rst_n, .i_valid(cv[s]), .i_ready(cr[s]), .i_data(cd[s]),
                                             .o_valid(cv[s+1]), .o_ready(cr[s+1]), .o_data(cd[s+1]));
        end

        // -------------------------------------------------------- requests for data, data in both directions
        logic [STAGES:0]            dv, iv, qv;
        logic [STAGES:0][D_W-1:0]   dd;
        logic [STAGES:0][I_W-1:0]   id;
        logic [STAGES:0][DAT_W-1:0] qd;
        assign {dv[0], dd[0]} = {l_nd_valid[c], l_nd_plane[c], l_nd_beat[c], l_nd_free[c]};
        assign {iv[0], id[0]} = {l_ni_valid[c], l_ni_plane[c], l_ni_beat[c], l_ni_data[c]};
        assign {qv[0], qd[0]} = {nq_valid[c], nq_data[c]};
        assign {nd_valid[c], nd_plane[c], nd_beat[c], nd_free[c]} = {dv[STAGES], dd[STAGES]};
        assign {ni_valid[c], ni_plane[c], ni_beat[c], ni_data[c]} = {iv[STAGES], id[STAGES]};
        assign {l_nq_valid[c], l_nq_data[c]} = {qv[STAGES], qd[STAGES]};
        for (genvar s = 0; s < STAGES; s++) begin : dat
            always_ff @(posedge clk or negedge rst_n)
                if (!rst_n) {dv[s+1], iv[s+1], qv[s+1]} <= '0;
                else        {dv[s+1], iv[s+1], qv[s+1]} <= {dv[s], iv[s], qv[s]};
            always_ff @(posedge clk) begin      // wires that nobody needs stand still
                if (dv[s]) dd[s+1] <= dd[s];
                if (iv[s]) id[s+1] <= id[s];
                if (qv[s]) qd[s+1] <= qd[s];
            end
        end
    end
endmodule
`default_nettype wire
