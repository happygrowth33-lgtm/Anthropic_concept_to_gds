// hbm_model: the part of an HBM stack that serves one HBF channel.
//
// 256-byte words, reads and writes share a token bucket (cfg_rate bytes per cycle),
// reads return in order after cfg_lat cycles. Banks, refresh and bus turnaround are
// not modelled one by one: cfg_rate is the bandwidth that is left after them.
// With cfg_stop_pm the whole channel stands still now and then, for up to 255 cycles, so
// that the answers do not always come in the same rhythm.
`default_nettype none
module hbm_model #(parameter int A_W = 15) (
    input  wire               clk,
    input  wire               rst_n,
    input  wire  [9:0]        cfg_rate,
    input  wire  [9:0]        cfg_lat,
    input  wire  [9:0]        cfg_stop_pm = 10'd0,      // chance per 1,000 cycles
    input  wire               w_valid,
    output logic              w_ready,
    input  wire  [A_W-1:0]    w_addr,
    input  wire  [2047:0]     w_data,
    input  wire               r_valid,
    output logic              r_ready,
    input  wire  [A_W-1:0]    r_addr,
    output logic              d_valid,
    output logic [2047:0]     d_data,
    output logic [31:0]       n_w, n_r
);
    logic [2047:0] mem [1 << A_W];
    logic [2047:0] dq [$];
    longint        tq [$];
    longint        now;
    int            credit, stop;
    // writes first: the flash stream must not wait
    assign w_ready = credit >= 256 && stop == 0;
    assign r_ready = credit >= (w_valid ? 512 : 256) && stop == 0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            credit = 0; stop = 0; now = 0; dq.delete(); tq.delete();
            d_valid <= 1'b0; n_w <= 0; n_r <= 0;
        end else begin
            now++;
            if (w_valid && w_ready) begin
                mem[w_addr] = w_data;
                credit -= 256; n_w <= n_w + 1;
            end
            if (r_valid && r_ready) begin
                dq.push_back(mem[r_addr]); tq.push_back(now + longint'(cfg_lat));
                credit -= 256; n_r <= n_r + 1;
            end
            credit = (credit + int'(cfg_rate) > 1024) ? 1024 : credit + int'(cfg_rate);
            d_valid <= 1'b0;
            if (tq.size() != 0 && tq[0] <= now && stop == 0) begin
                d_valid <= 1'b1;
                d_data  <= dq.pop_front();
                void'(tq.pop_front());
            end
            if (stop != 0) stop--;
            else if (cfg_stop_pm != 0 && $urandom_range(999) < 32'(cfg_stop_pm)) stop = int'($urandom_range(255, 1));
        end
endmodule
`default_nettype wire
