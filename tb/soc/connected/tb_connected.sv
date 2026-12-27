`timescale 1ns/1ps
`default_nettype none

// Test-only crossing. Two registered slots in each direction, no combinational
// path from a destination to a source. The MSB of both packet types is valid.
module crossing #(parameter int W = 1) (
    input wire clk, rst_n,
    input wire [W-1:0] src,
    output wire ready,
    output wire [W-1:0] dst,
    input wire take
);
    logic [W-2:0] buf_q [2];
    logic [1:0] used;
    logic rd, wr;
    assign ready = used < 2;
    assign dst = {used != 0, buf_q[rd]};
    wire push = src[W-1] && ready, pop = dst[W-1] && take;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {used, rd, wr} <= '0;
        else begin
            if (push) begin buf_q[wr] <= src[W-2:0]; wr <= !wr; end
            if (pop) rd <= !rd;
            used <= used + 2'(push) - 2'(pop);
        end
endmodule

// Check after the return crossing, by ID. Reference images are in original
// engine address order, independent of the stack allocation.
module watch_channel #(parameter int D = 0, C = 0) (
    input wire clk, rst_n,
    input connected_pkg::req_t [3:0] req,
    input wire [3:0] take,
    input connected_pkg::rsp_t [3:0] rsp,
    input wire [3:0] accept,
    output logic [3:0][31:0] pages, beats
);
    logic [511:0] expected [1<<18];
    int size;
    initial begin
        automatic string path;
        if (!$value$plusargs("work=%s", path)) $fatal;
        if (!$value$plusargs($sformatf("size%0d=%%d", D), size)) $fatal;
        $readmemh($sformatf("%s/core%0d/ref%0d.hex", path, D, C), expected);
    end
    for (genvar p = 0; p < 4; p++) begin
        int next_word [int];
        always @(posedge clk) if (!rst_n) begin
            pages[p] <= '0;
            beats[p] <= '0;
        end else begin
            if (req[p].valid && take[p]) begin
                automatic int id = int'(req[p].id);
                if (req[p].len != 63 || req[p].addr[13:0] != (p << 12) ||
                    req[p].addr[35:12] >= size || next_word.exists(id))
                    $fatal(1, "invalid request d%0d c%0d p%0d %h", D, C, p, req[p]);
                next_word[id] = int'(req[p].addr >> 6);
                pages[p] <= pages[p] + 1;
            end
            if (rsp[p].valid && accept[p]) begin
                automatic int id = int'(rsp[p].id);
                automatic int a;
                if (!next_word.exists(id)) $fatal(1, "unsolicited response");
                a = next_word[id];
                if (rsp[p].data !== expected[a] || rsp[p].resp != 0 || rsp[p].last != (&a[5:0]))
                    $fatal(1, "d%0d c%0d lane%0d word=%h resp=%d last=%d got=%h want=%h",
                           D, C, p, a, rsp[p].resp, rsp[p].last, rsp[p].data, expected[a]);
                if (rsp[p].last) next_word.delete(id);
                else next_word[id] = a + 1;
                beats[p] <= beats[p] + 1;
            end
        end
    end
endmodule

module tb_connected;
    import connected_pkg::*;
    logic clk = 0, rst_n = 1;
    always #0.5 clk = !clk;
    initial begin #0.1 rst_n = 0; #60 rst_n = 1; end

    wire [3:0] opened;
    wire [1:0] online = opened[1:0] & opened[3:2];
    wire req_t [1:0][1:0][3:0] req, stack_req;
    wire rsp_t [1:0][1:0][3:0] rsp, stack_rsp;
    wire [1:0][1:0][3:0] take, accept, stack_take, stack_accept;
    wire [1:0][1:0][3:0][31:0] pages, beats;

    tb_ctl #(.MINI(1), .SLOW_LIMITS(1), .WD_START(1<<26)) cpu0();
    tb_ctl #(.MINI(1), .SLOW_LIMITS(1), .WD_START(1<<26)) cpu1();
    tb_eng #(.CORE(0)) eng0 (.clk, .rst_n, .online, .req(req[0]), .take(take[0]), .rsp(rsp[0]), .accept(accept[0]));
    tb_eng #(.CORE(1)) eng1 (.clk, .rst_n, .online, .req(req[1]), .take(take[1]), .rsp(rsp[1]), .accept(accept[1]));

    for (genvar d = 0; d < 2; d++) begin : die
        for (genvar c = 0; c < 2; c++) begin : channel
            connected_stack #(.ID(2*d+c)) hbf (
                .clk, .opened(opened[2*d+c]), .req(stack_req[d][c]), .take(stack_take[d][c]),
                .rsp(stack_rsp[d][c]), .accept(stack_accept[d][c]));
            watch_channel #(.D(d), .C(c)) check_reads (
                .clk, .rst_n, .req(req[d][c]), .take(take[d][c]), .rsp(rsp[d][c]), .accept(accept[d][c]),
                .pages(pages[d][c]), .beats(beats[d][c]));
            for (genvar p = 0; p < 4; p++) begin : lane
                if (p % 2 == 0) begin : near_side
                    assign stack_req[d][c][p] = req[d][c][p];
                    assign take[d][c][p] = stack_take[d][c][p];
                    assign rsp[d][c][p] = stack_rsp[d][c][p];
                    assign stack_accept[d][c][p] = accept[d][c][p];
                end else begin : far_side
                    crossing #(.W($bits(req_t))) ar (
                        .clk, .rst_n, .src(req[d][c][p]), .ready(take[d][c][p]),
                        .dst(stack_req[1-d][c][p]), .take(stack_take[1-d][c][p]));
                    crossing #(.W($bits(rsp_t))) r (
                        .clk, .rst_n, .src(stack_rsp[1-d][c][p]), .ready(stack_accept[1-d][c][p]),
                        .dst(rsp[d][c][p]), .take(accept[d][c][p]));
                end
            end
        end
    end
endmodule
`default_nettype wire
