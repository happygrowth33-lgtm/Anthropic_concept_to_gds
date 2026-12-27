// Small die, second plane. Eight mesh_nodes and the engine and controller
// sockets at x=0. The memory plane is idle. The peer models consume a
// multicast together after every selected receiver has seen exactly one copy.
`default_nettype none
module mini_mesh (
    input  wire clk, rst_n,
    input  wire tx_valid,
    output wire tx_ready,
    input  wire [633:0] tx,
    output wire delivered,
    output logic [633:0] packet,
    input  wire reply_valid,
    output wire reply_ready,
    input  wire [633:0] reply,
    input  wire [3:0] src,
    output wire rx_valid,
    output wire [633:0] rx,
    output logic [31:0] sent, received, copies,
    output wire idle
);
    // n = 2*y + x-1 at a router. Engine = 8, controller = 9.
    typedef struct packed {logic clk, v, cr; logic [633:0] d;} link_t;
    wire [3:0] oc[8], ov[8], cr[8];
    wire [3:0][633:0] od[8];
    wire link_t lo[8][4], li[8][4], west[2];
    wire [9:0] take, give, valid;
    wire [633:0] data[10];
    wire [1:0] up;
    // As in mesh_ctl/join.cpp, even ports without a neighbour need a
    // receive clock while reset is asserted to clear their synchronizers.
    wire link_t unused = {clk && !rst_n, 636'b0};
    for (genvar i = 0; i < 8; i++) begin : router
        localparam int X = 1 + i%2, Y = i/2;
        for (genvar j = 0; j < 4; j++)
            assign lo[i][j] = {oc[i][j], ov[i][j], cr[i][j], od[i][j]};
        if (Y > 0) assign li[i][0] = lo[i-2][1];
        else       assign li[i][0] = unused;
        if (Y < 3) assign li[i][1] = lo[i+2][0];
        else       assign li[i][1] = unused;
        if (X == 2) assign li[i][2] = lo[i-1][3];
        else if (Y%2 == 1) assign li[i][2] = west[Y/2];
        else assign li[i][2] = unused;
        if (X == 1) assign li[i][3] = lo[i+1][2];
        else        assign li[i][3] = unused;
        wire [3:0] ic, iv, credit;
        wire [3:0][633:0] idata;
        for (genvar j = 0; j < 4; j++)
            assign {ic[j], iv[j], credit[j], idata[j]} = li[i][j];
        mesh_node #(.MD(64), .SLICE(1024), .Y_MID(3), .TURN_N(0), .TURN_S(3)) u (
            .clk, .rst_ni(rst_n), .x_i(4'(X)), .y_i(5'(Y)), .die_i(1'b0),
            .mi_valid(1'b0), .mi_d('0), .m_li_clk({4{unused.clk}}), .m_li_v('0), .m_li_cr('0), .m_li_d('0),
            .si_valid(give[i]), .si_ready(take[i]), .si_d(reply), .so_valid(valid[i]), .so_d(data[i]),
            .s_lo_clk(oc[i]), .s_lo_v(ov[i]), .s_lo_cr(cr[i]), .s_lo_d(od[i]),
            .s_li_clk(ic), .s_li_v(iv), .s_li_cr(credit), .s_li_d(idata), .start('0));
    end
    for (genvar j = 0; j < 2; j++) begin : socket
        localparam int I = 2 + 4*j;
        mesh_end #(.SLICE(1024)) u (
            .clk, .rst_ni(rst_n), .rst_no(up[j]),
            .i_valid(give[8+j]), .i_ready(take[8+j]), .i_d(j == 1 ? tx : reply),
            .o_valid(valid[8+j]), .o_ready(1'b1), .o_d(data[8+j]),
            .lo_clk(west[j].clk), .lo_v(west[j].v), .lo_cr(west[j].cr), .lo_d(west[j].d),
            .li_clk(lo[I][2].clk), .li_v(lo[I][2].v), .li_cr(lo[I][2].cr), .li_d(lo[I][2].d), .start('0));
    end

    // Limit the test driver to one outstanding controller multicast and one
    // reply. No packet is presented to a consumer until it leaves the RTL.
    logic [8:0] pending;
    logic [633:0] original, expected;
    logic busy;
    wire [8:0] arrived = valid[8:0];
    wire [8:0] targets;
    for (genvar i = 0; i < 8; i++)
        assign targets[i] = tx[576+1+i%2] && tx[586+i/2];
    assign targets[8] = tx[576] && tx[587];
    assign give[9] = up[1] && tx_valid && pending == 0;
    assign tx_ready = up[1] && take[9] && pending == 0;
    assign delivered = pending != 0 && pending == arrived;
    always_comb begin
        packet = '0;
        for (int i = 0; i < 9; i++) if (arrived[i]) packet = data[i];
        // Routers narrow the masks at each fork. Restore them for the group.
        packet[602:576] = original[602:576];
    end
    assign give[8:0] = reply_valid && !busy ? 9'b1 << src : '0;
    assign reply_ready = !busy && take[src];
    assign rx_valid = valid[9];
    assign rx = data[9];
    assign idle = pending == 0 && !busy;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            pending <= '0;
            busy <= 1'b0;
            sent <= 0;
            copies <= 0;
            received <= 0;
        end else begin
            if (|(arrived & ~pending)) $fatal(1, "duplicate or misdirected packet %b pending %b", arrived, pending);
            for (int i = 0; i < 9; i++) if (arrived[i]) begin
                if ({data[i][633:603],data[i][575:0]} !== {original[633:603],original[575:0]})
                    $fatal(1, "changed packet at peer %0d", i);
                if (!data[i][576+(i == 8 ? 0 : 1+i%2)] || !data[i][586+(i == 8 ? 1 : i/2)])
                    $fatal(1, "bad mask at peer %0d", i);
            end
            copies <= copies + $countones(arrived);
            if (tx_valid && tx_ready) begin
                if (targets == 0 || tx[603]) $fatal(1, "invalid controller target %h", tx[603:576]);
                pending <= targets;
                original <= tx;
                sent <= sent + 1;
            end else pending <= pending & ~arrived;
            if (reply_valid && src > 8) $fatal(1, "missing reply source for kind %d", reply[633:630]);
            if (reply_valid && reply_ready) begin
                expected <= reply;
                busy <= 1'b1;
            end
            if (rx_valid) begin
                if (!busy || rx !== expected) $fatal(1, "unexpected or altered reply from mesh");
                busy <= 1'b0;
                received <= received + 1;
            end
        end
    end
endmodule
`default_nettype wire
