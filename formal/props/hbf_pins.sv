// hbf_pins: commands keep their order through all stages (stream.sv), everything else comes exactly STAGES cycles later,
// and a command never overtakes data: it is on its way for STAGES cycles at least.
`default_nettype none
module pins_props #(parameter int PL_LG = 1, parameter int ROW_W = 1, parameter int DAT_W = 1, parameter int STAGES = 4) (
    input wire clk, rst_n,
    input wire [1:0]                 l_nc_valid, l_nc_ready, nc_valid, nc_ready,
    input wire [1:0][2:0]            l_nc_op, nc_op, l_nc_lvl, nc_lvl,
    input wire [1:0][PL_LG-1:0]      l_nc_plane, nc_plane,
    input wire [1:0][ROW_W-1:0]      l_nc_row, nc_row,
    input wire [1:0]                 l_nd_valid, nd_valid, l_nd_free, nd_free, nq_valid, l_nq_valid, l_ni_valid, ni_valid,
    input wire [1:0][PL_LG-1:0]      l_nd_plane, nd_plane, l_ni_plane, ni_plane,
    input wire [1:0][4:0]            l_nd_beat, nd_beat, l_ni_beat, ni_beat,
    input wire [1:0][DAT_W-1:0]      l_ni_data, ni_data, nq_data, l_nq_data,
    input wire [(1<<PL_LG)-1:0]      np_data, np_idle, np_fail, l_np_data, l_np_idle, l_np_fail,
    input wire [1:0]                 nr_ready, l_nr_ready
);
    localparam int C_W = 3 + PL_LG + ROW_W + 3;
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    logic [2:0] age;                                    // cycles since the reset, up to 7
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) age <= '0;
        else if (age != '1) age <= age + 1'b1;

    for (genvar c = 0; c < 2; c++) begin : ch
        // ------------------------------------------------ commands
        logic [15:0]    held, ahead;
        logic           m_v;
        logic [C_W-1:0] m_d;
        logic [3:0]     way;                            // cycles that the marked command is on its way
        wire  [C_W-1:0] ci = {l_nc_op[c], l_nc_plane[c], l_nc_row[c], l_nc_lvl[c]}, co = {nc_op[c], nc_plane[c], nc_row[c], nc_lvl[c]};
        stream_check #(.W(C_W), .MAX(2 * STAGES)) u_s (
            .clk, .rst_n, .i_valid(l_nc_valid[c]), .i_ready(l_nc_ready[c]), .o_valid(nc_valid[c]), .o_ready(nc_ready[c]),
            .i_data(ci), .o_data(co), .held, .m_v, .ahead, .m_d);
        always_ff @(posedge clk) way <= !m_v ? 4'd1 : &way ? way : way + 1'b1;
        always @(posedge clk) if (seen && rst_n) begin
            a_behind: assert (!(m_v && ahead == '0 && nc_valid[c]) || way >= 4'(STAGES));
        end

        // ------------------------------------------------ the rest: a delay
        localparam int F_W = 1 + PL_LG + 5 + 1;
        localparam int I_W = 1 + PL_LG + 5 + DAT_W;
        logic [STAGES:0][F_W-1:0] f;
        logic [STAGES:0][I_W-1:0] i;
        logic [STAGES:0][DAT_W:0] q;
        assign f[0] = {l_nd_valid[c], l_nd_plane[c], l_nd_beat[c], l_nd_free[c]};
        assign i[0] = {l_ni_valid[c], l_ni_plane[c], l_ni_beat[c], l_ni_data[c]};
        assign q[0] = {nq_valid[c], nq_data[c]};
        always_ff @(posedge clk) for (int s = 0; s < STAGES; s++) {f[s+1], i[s+1], q[s+1]} <= {f[s], i[s], q[s]};
        always @(posedge clk) if (seen && rst_n && age >= 3'(STAGES)) begin
            a_ndv: assert (nd_valid[c] == f[STAGES][F_W-1]);
            a_nd:  assert (!nd_valid[c] || {nd_plane[c], nd_beat[c], nd_free[c]} == f[STAGES][F_W-2:0]);
            a_niv: assert (ni_valid[c] == i[STAGES][I_W-1]);
            a_ni:  assert (!ni_valid[c] || {ni_plane[c], ni_beat[c], ni_data[c]} == i[STAGES][I_W-2:0]);
            a_nqv: assert (l_nq_valid[c] == q[STAGES][DAT_W]);
            a_nq:  assert (!l_nq_valid[c] || l_nq_data[c] == q[STAGES][DAT_W-1:0]);
        end
    end
    // state of the planes: a delay, and "busy" for as long after a reset
    localparam int S_W = 3 * (1 << PL_LG) + 2;
    logic [STAGES:0][S_W-1:0] s;
    assign s[0] = {np_data, np_idle, np_fail, nr_ready};
    always_ff @(posedge clk) for (int n = 0; n < STAGES; n++) s[n+1] <= s[n];
    always @(posedge clk) if (seen && rst_n) begin
        a_state: assert ({l_np_data, l_np_idle, l_np_fail, l_nr_ready} == (age >= 3'(STAGES) ? s[STAGES] : '0));
    end
endmodule
bind hbf_pins pins_props #(.PL_LG(PL_LG), .ROW_W(ROW_W), .DAT_W(DAT_W), .STAGES(STAGES)) u_props (.*);

// Helps the induction: in which stage the marked command stands, and that every stage of a delay holds what it should.
module pins_help #(parameter int PL_LG = 1, parameter int ROW_W = 1, parameter int DAT_W = 1, parameter int STAGES = 4) (
    input wire clk, rst_n,
    input wire [STAGES:0][3*(1<<PL_LG)+1:0] st
);
    localparam int C_W = 3 + PL_LG + ROW_W + 3;
    localparam int D_W = PL_LG + 5 + 1;
    localparam int I_W = PL_LG + 5 + DAT_W;
    logic seen;
    initial seen = 1'b0;
    always_ff @(posedge clk) if (!rst_n) seen <= 1'b1;
    always @(posedge clk) if (!seen) r_reset: assume (!rst_n);
    wire [2:0] age = u_props.age;
    for (genvar c = 0; c < 2; c++) begin : hc
        wire [15:0]    ahead = u_props.ch[c].ahead;
        wire           m_v   = u_props.ch[c].m_v;
        wire [C_W-1:0] m_d   = u_props.ch[c].m_d;
        logic [STAGES:0][15:0] below;                   // commands in the stages behind this one
        assign below[STAGES] = '0;
        for (genvar s = STAGES - 1; s >= 0; s--) begin : hs
            wire [1:0]     n  = ch[c].cmd[s].u_c.wp - ch[c].cmd[s].u_c.rp;
            wire           r  = ch[c].cmd[s].u_c.rp[0];
            wire [C_W-1:0] d0 = r ? ch[c].cmd[s].u_c.mem[1] : ch[c].cmd[s].u_c.mem[0];
            wire [C_W-1:0] d1 = r ? ch[c].cmd[s].u_c.mem[0] : ch[c].cmd[s].u_c.mem[1];
            wire           in0 = m_v && n != 2'd0 && ahead == below[s+1], in1 = m_v && n == 2'd2 && ahead == below[s+1] + 16'd1;
            assign below[s] = below[s+1] + 16'(n);
            always @(posedge clk) if (seen && rst_n) begin
                h_n:   assert (n <= 2'd2);
                h_d:   assert ((!in0 || d0 == m_d) && (!in1 || d1 == m_d));
                h_way: assert (!(in0 || in1) || u_props.ch[c].way >= 4'(s + 1));
            end
        end
        always @(posedge clk) if (seen && rst_n) h_held: assert (below[0] == u_props.ch[c].held);
        for (genvar s = 1; s <= STAGES; s++) begin : hd
            always @(posedge clk) if (seen && rst_n && age >= 3'(s)) begin
                h_dd: assert (ch[c].dv[s] == u_props.ch[c].f[s][D_W] && (!ch[c].dv[s] || ch[c].dd[s] == u_props.ch[c].f[s][D_W-1:0]));
                h_id: assert (ch[c].iv[s] == u_props.ch[c].i[s][I_W] && (!ch[c].iv[s] || ch[c].id[s] == u_props.ch[c].i[s][I_W-1:0]));
                h_qd: assert (ch[c].qv[s] == u_props.ch[c].q[s][DAT_W] && (!ch[c].qv[s] || ch[c].qd[s] == u_props.ch[c].q[s][DAT_W-1:0]));
            end
        end
    end
    for (genvar s = 1; s <= STAGES; s++) begin : hst
        always @(posedge clk) if (seen && rst_n) h_st: assert (st[s] == (age >= 3'(s) ? u_props.s[s] : '0));
    end
endmodule
bind hbf_pins pins_help #(.PL_LG(PL_LG), .ROW_W(ROW_W), .DAT_W(DAT_W), .STAGES(STAGES)) u_help (.*);
`default_nettype wire
