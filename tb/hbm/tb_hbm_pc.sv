// Bench for the device model alone: replays a list of commands, one device clock per clk cycle.
`default_nettype none
module tb_hbm_pc
    import hbm4_pkg::*, hbm4_cfg_pkg::*;
#(parameter int RATE = 9375, parameter int PRESET = 0, parameter int N = 1 << 20) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          go,
    input  wire  [31:0]  n_cmd,
    output logic         done,
    output logic [31:0]  n_viol, first_rules,
    output logic [63:0]  first_ck,
    output stat_t        stat,
    output logic         rd_valid,
    output logic [255:0] rd_data
);
    // {clock[31:0], is_column, command[23:0]}, sorted by clock
    logic [56:0] list [N];
    string file;
    initial if ($value$plusargs("list=%s", file)) $readmemh(file, list);

    hbm4_dev_t dev;
    initial dev = hbm4_dev(run_rate(RATE), run_preset(PRESET));
    row_cmd_t row;
    col_cmd_t col;
    int       p, tail;
    longint   t;
    logic     wv [256];
    int       wn;
    logic     wd_v;
    logic [255:0] wd;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            p = 0; t = 0; row <= '0; col <= '0; done <= 1'b0; tail = 0; wn = 0; wd_v <= 1'b0;
            for (int i = 0; i < 256; i++) wv[i] = 1'b0;
        end else if (go) begin
            row <= '0;
            col <= '0;
            while (p < int'(n_cmd) && longint'(list[p][56:25]) == t) begin
                if (list[p][24]) begin
                    col <= col_cmd_t'(list[p][13:0]);
                    if (list[p][12]) wv[8'(t + longint'(dev.WL))] = 1'b1;
                end else row <= row_cmd_t'(list[p][23:0]);
                p++;
            end
            wd_v <= wv[8'(t)];
            if (wv[8'(t)]) begin
                wd <= {8{32'(wn)}};
                wn = wn + 1;
            end
            wv[8'(t)] = 1'b0;
            t++;
            if (p == int'(n_cmd)) tail++;
            done <= tail > 300;
        end

    hbm4_pc #(.RATE(RATE), .PRESET(PRESET), .PH(1), .LOUD(0)) dut (
        .clk, .rst_n, .n_ck({2'b0, go && t != 0}), .row(row), .col(col), .wd_valid(wd_v), .wd_data(wd),
        .rd_valid, .rd_data, .n_viol, .first_rules, .first_ck, .stat, .trace_on(tail < 280));
endmodule
`default_nettype wire
