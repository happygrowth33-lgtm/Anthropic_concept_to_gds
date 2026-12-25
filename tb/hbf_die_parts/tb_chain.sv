// tb_chain: hbf_die_chain (macros one below the other, clock and reset handed on) against hbf_pins, random traffic with holes,
// commands that are held back, and resets in the middle. Every output is compared in every cycle; for the first ten cycles
// after a reset, in which nothing moves on the real wires, only that no plane looks ready too early. What goes down leaves the
// chain with the falling edge, a cycle before hbf_pins has it; it is compared a cycle later.
//   GATES: the routed netlist hbf_die_pins_gl takes the place of hbf_die_pins (tb/hbf_die_parts/run.sh)
`timescale 1ps/1ps
`default_nettype none
module tb_chain #(parameter int STAGES = 4);
    localparam int PL_LG = 7, ROW_W = 17, DAT_W = 1152, NP = 1 << PL_LG;
    logic clk = 1'b0, rst_n = 1'b0;
    always #500 clk = !clk;

    logic [1:0]              l_nc_valid, l_nd_valid, l_nd_free, l_ni_valid, nc_ready, nr_ready, nq_valid;
    logic [1:0][2:0]         l_nc_op, l_nc_lvl;
    logic [1:0][PL_LG-1:0]   l_nc_plane, l_nd_plane, l_ni_plane;
    logic [1:0][ROW_W-1:0]   l_nc_row;
    logic [1:0][4:0]         l_nd_beat, l_ni_beat;
    logic [1:0][DAT_W-1:0]   l_ni_data, nq_data;
    logic [NP-1:0]           np_data, np_idle, np_fail;

    typedef struct packed {
        logic [1:0] nc_ready, nr_ready;
        logic [NP-1:0] np_data, np_idle, np_fail;
        logic [1:0] nq_valid;
        logic [1:0] nc_valid, nd_valid, ni_valid;
    } ctl_t;
    typedef struct packed {
        logic [1:0][DAT_W-1:0] nq_data;
        logic [1:0][2:0] nc_op; logic [1:0][PL_LG-1:0] nc_plane; logic [1:0][ROW_W-1:0] nc_row; logic [1:0][2:0] nc_lvl;
        logic [1:0][PL_LG-1:0] nd_plane; logic [1:0][4:0] nd_beat; logic [1:0] nd_free;
        logic [1:0][PL_LG-1:0] ni_plane; logic [1:0][4:0] ni_beat; logic [1:0][DAT_W-1:0] ni_data;
    } dat_t;
    ctl_t c [3];                                // 0 hbf_pins, 2 the chain, 1 the chain with what goes down a cycle later
    dat_t d [3];
    ctl_t c_q;
    dat_t d_q;
    always_ff @(posedge clk) begin c_q <= c[2]; d_q <= d[2]; end
    always_comb begin
        c[1] = c[2]; {c[1].nd_valid, c[1].ni_valid} = {c_q.nd_valid, c_q.ni_valid};
        d[1] = d[2]; {d[1].nd_plane, d[1].nd_beat, d[1].nd_free} = {d_q.nd_plane, d_q.nd_beat, d_q.nd_free};
        {d[1].ni_plane, d[1].ni_beat, d[1].ni_data} = {d_q.ni_plane, d_q.ni_beat, d_q.ni_data};
    end
`define PORTS(k) \
        .l_nc_valid, .l_nc_ready(c[k].nc_ready), .l_nc_op, .l_nc_plane, .l_nc_row, .l_nc_lvl, .l_nr_ready(c[k].nr_ready), \
        .l_np_data(c[k].np_data), .l_np_idle(c[k].np_idle), .l_np_fail(c[k].np_fail), .l_nd_valid, .l_nd_plane, .l_nd_beat, .l_nd_free, \
        .l_nq_valid(c[k].nq_valid), .l_nq_data(d[k].nq_data), .l_ni_valid, .l_ni_plane, .l_ni_beat, .l_ni_data, \
        .nc_valid(c[k].nc_valid), .nc_ready, .nc_op(d[k].nc_op), .nc_plane(d[k].nc_plane), .nc_row(d[k].nc_row), .nc_lvl(d[k].nc_lvl), \
        .nr_ready, .np_data, .np_idle, .np_fail, .nd_valid(c[k].nd_valid), .nd_plane(d[k].nd_plane), .nd_beat(d[k].nd_beat), \
        .nd_free(d[k].nd_free), .nq_valid, .nq_data, .ni_valid(c[k].ni_valid), .ni_plane(d[k].ni_plane), .ni_beat(d[k].ni_beat), .ni_data(d[k].ni_data)
    hbf_pins      #(.PL_LG(PL_LG), .ROW_W(ROW_W), .DAT_W(DAT_W), .STAGES(STAGES)) u_gold  (.clk, .rst_n, `PORTS(0));
    hbf_die_chain #(.PL_LG(PL_LG), .ROW_W(ROW_W), .DAT_W(DAT_W), .STAGES(STAGES)) u_chain (.clk({2{clk}}), .rst_n({2{rst_n}}), `PORTS(2));

    function automatic logic [DAT_W-1:0] rnd(); for (int i = 0; i < DAT_W / 32; i++) rnd[32*i +: 32] = $urandom(); endfunction
    int cycle = 0, since = 0, bad = 0, resets = 0, cmds = 0, words = 0, pm = 500;
    always @(posedge clk) begin
        cycle <= cycle + 1;
        if (cycle % 500 == 0) pm <= $urandom_range(50, 1000);                   // share of the cycles with traffic
        since <= rst_n ? since + 1 : 0;
        if (cycle < 5 || cycle % 3000 > 2990) rst_n <= 1'b0;
        else begin
            if (!rst_n) resets <= resets + 1;
            rst_n <= 1'b1;
        end
        for (int i = 0; i < 2; i++) begin
            if (!l_nc_valid[i] || c[0].nc_ready[i]) begin                       // a command stands until it is taken
                l_nc_valid[i] <= rst_n && since > 10 && $urandom_range(999) < pm;
                {l_nc_op[i], l_nc_plane[i], l_nc_row[i], l_nc_lvl[i]} <= 30'($urandom());
            end
            nc_ready[i]   <= $urandom_range(999) < 1050 - pm;
            l_nd_valid[i] <= since > 10 && $urandom_range(999) < pm; {l_nd_plane[i], l_nd_beat[i], l_nd_free[i]} <= 13'($urandom());
            l_ni_valid[i] <= since > 10 && $urandom_range(999) < pm; {l_ni_plane[i], l_ni_beat[i]} <= 12'($urandom()); l_ni_data[i] <= rnd();
            nq_valid[i]   <= since > 10 && $urandom_range(999) < pm; nq_data[i] <= rnd();
        end
        nr_ready <= 2'($urandom());
        np_data <= NP'(rnd()); np_idle <= NP'(rnd()); np_fail <= NP'(rnd());
        if (!rst_n) {l_nc_valid, l_nd_valid, l_ni_valid, nq_valid} <= '0;

        if (rst_n) begin
            if (since < 10) begin if ((c[1] & ~c[0]) != '0) begin bad <= bad + 1; $display("%0d: early after reset", cycle); end end
            else begin
                if (c[0] !== c[1]) begin bad <= bad + 1; if (bad < 10) $display("%0d: control differs, %h", cycle, c[0] ^ c[1]); end
                for (int i = 0; i < 2; i++) begin
                    if (c[0].nc_valid[i] && {d[0].nc_op[i], d[0].nc_plane[i], d[0].nc_row[i], d[0].nc_lvl[i]} !== {d[1].nc_op[i], d[1].nc_plane[i], d[1].nc_row[i], d[1].nc_lvl[i]}
                        || c[0].nd_valid[i] && {d[0].nd_plane[i], d[0].nd_beat[i], d[0].nd_free[i]} !== {d[1].nd_plane[i], d[1].nd_beat[i], d[1].nd_free[i]}
                        || c[0].ni_valid[i] && {d[0].ni_plane[i], d[0].ni_beat[i], d[0].ni_data[i]} !== {d[1].ni_plane[i], d[1].ni_beat[i], d[1].ni_data[i]}
                        || c[0].nq_valid[i] && d[0].nq_data[i] !== d[1].nq_data[i]) begin
                        bad <= bad + 1; if (bad < 10) $display("%0d: data of channel %0d differ", cycle, i);
                    end
                    cmds  <= cmds + 32'(c[0].nc_valid[i] && nc_ready[i]);
                end
                words <= words + $countones({c[0].nq_valid, c[0].ni_valid});
            end
        end
        if (cycle == 30000) begin
            $display("%s: %0d differences in %0d cycles, %0d resets, %0d commands, %0d data words", bad != 0 || cmds < 1000 || resets < 9 ? "FAILED" : "passed",
                     bad, cycle, resets, cmds, words);
            $finish;
        end
    end
endmodule
`ifdef GATES
module hbf_die_pins #(parameter int PL_LG = 7, parameter int ROW_W = 17, parameter int DAT_W = 1152) (
    input wire clk, rst_n, output wire clk_o, rst_n_o,
    input wire u_nc_valid, output wire u_nc_ready, input wire [29:0] u_nc, output wire u_nr_ready, output wire [63:0] u_np_data, u_np_idle, u_np_fail,
    input wire u_nd_valid, input wire [12:0] u_nd, output wire u_nq_valid, output wire [1151:0] u_nq_data, input wire u_ni_valid, input wire [11:0] u_ni,
    input wire [1151:0] u_ni_data,
    output wire d_nc_valid, input wire d_nc_ready, output wire [29:0] d_nc, input wire d_nr_ready, input wire [63:0] d_np_data, d_np_idle, d_np_fail,
    output wire d_nd_valid, output wire [12:0] d_nd, input wire d_nq_valid, input wire [1151:0] d_nq_data, output wire d_ni_valid, output wire [11:0] d_ni,
    output wire [1151:0] d_ni_data);
    hbf_die_pins_gl u (.*);
endmodule
`endif
`default_nettype wire
