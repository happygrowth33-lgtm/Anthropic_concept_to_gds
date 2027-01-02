// die_pkg: what the Verilog side of the bench calls in C++ (die.cpp): the watchers of the sockets, the nodes that replay the reference, the bytes of HBM.
`default_nettype none
package die_pkg;
    // every packet at every socket: out = 1 from the network into the node
    import "DPI-C" context function void die_see_mem(input int x, input int y, input int out, input bit [2115:0] d);
    import "DPI-C" context function void die_see_sec(input int x, input int y, input int out, input bit [633:0] d);
    // one cycle of a node of nodes.h: what the network has given and taken, then what it offers
    import "DPI-C" context function void die_tick(input int x, input int y, input bit on, input bit mo_v, input bit [2115:0] mo_d, input bit so_v, input bit [633:0] so_d,
        input bit mi_gone, input bit si_gone, output bit mi_v, output bit [2115:0] mi_d, output bit si_v, output bit [633:0] si_d);
    // memory of a port: word number a, 256 bits of pseudo-channel i; -> 0: there is no such word
    import "DPI-C" context function int die_cell(input int p, input int i, input int a, output bit [255:0] d);
    import "DPI-C" context function void die_left(input int p, input int i, input int a, input bit [255:0] d);
    // word a of flash channel c, {page of the lane, lane 2, beat 6} -> 0: behind the last page
    import "DPI-C" context function int die_page(input int c, input int a, output bit [511:0] d);
endpackage

// die_node: a node that replays the reference, behind the socket of the network
module die_node import die_pkg::*; (
    input  wire             clk,
    input  wire             rst_n,
    input  wire  [3:0]      x,
    input  wire  [4:0]      y,
    output logic            mi_valid,
    input  wire             mi_ready,
    output logic [2115:0]   mi_d,
    input  wire             mo_valid,
    input  wire  [2115:0]   mo_d,
    output logic            si_valid,
    input  wire             si_ready,
    output logic [633:0]    si_d,
    input  wire             so_valid,
    input  wire  [633:0]    so_d
);
    bit          v0, v1;
    bit [2115:0] d0;
    bit [633:0]  d1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {mi_valid, si_valid} <= '0;
        else begin
            die_tick(int'(x), int'(y), 1'b1, mo_valid, mo_d, so_valid, so_d, mi_valid && mi_ready, si_valid && si_ready, v0, d0, v1, d1);
            mi_valid <= v0;
            si_valid <= v1;
            mi_d     <= d0;
            si_d     <= d1;
        end
endmodule

// watchers, bound to the two modules of the network that carry a socket
module die_watch_node import die_pkg::*; (
    input wire clk, rst_n, input wire [3:0] x, input wire [4:0] y,
    input wire mi_valid, mi_ready, input wire [2115:0] mi_d, input wire mo_valid, input wire [2115:0] mo_d,
    input wire si_valid, si_ready, input wire [633:0] si_d, input wire so_valid, input wire [633:0] so_d
);
    always @(posedge clk) if (rst_n) begin
        if (mi_valid && mi_ready) die_see_mem(int'(x), int'(y), 0, mi_d);
        if (mo_valid)             die_see_mem(int'(x), int'(y), 1, mo_d);
        if (si_valid && si_ready) die_see_sec(int'(x), int'(y), 0, si_d);
        if (so_valid)             die_see_sec(int'(x), int'(y), 1, so_d);
    end
endmodule
module die_watch_end import die_pkg::*; (
    input wire clk, rst_n, input wire i_valid, i_ready, input wire [633:0] i_d, input wire o_valid, o_ready, input wire [633:0] o_d
);
    int    y;                                       // the row stands in the name of the generate block g_end[y]
    string s;
    initial begin
        s = $sformatf("%m");
        y = -1;
        for (int i = 0; i + 7 < s.len(); i++) if (s.substr(i, i + 5) == "g_end[") y = int'(s[i + 6]) - 48;
    end
    always @(posedge clk) if (rst_n) begin
        if (i_valid && i_ready) die_see_sec(0, y, 0, i_d);
        if (o_valid && o_ready) die_see_sec(0, y, 1, o_d);
    end
endmodule
bind mesh_node die_watch_node u_die_watch (.clk, .rst_n(rst_no), .x, .y, .mi_valid, .mi_ready, .mi_d, .mo_valid, .mo_d, .si_valid, .si_ready, .si_d, .so_valid, .so_d);
bind mesh_end  die_watch_end  u_die_watch (.clk, .rst_n(rst_no), .i_valid, .i_ready, .i_d, .o_valid, .o_ready, .o_d);
`default_nettype wire
