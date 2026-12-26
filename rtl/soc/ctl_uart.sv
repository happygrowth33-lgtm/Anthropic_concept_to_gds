// ctl_uart: serial line, 8 bits, no parity, one stop bit, with 16 places on the way out and 8 on the way in. It never makes the processor wait: a byte
// that finds no place is lost and its bit in STATE stands until it is cleared.
//   0x0 DATA  w byte to send;  r [7:0] oldest byte received, [31] it is valid (reading takes it out)
//   0x4 STATE r [0] a byte has come, [1] room for one more to send, [2] everything has been sent;  [8] byte lost on the way in, [9] on the way out,
//             [10] a stop bit was wrong: these stay until a 1 is written
//   0x8 DIV   cycles per bit, at least 4        0xC IRQ [0] interrupt while a byte has come, [1] while there is room
`default_nettype none
module ctl_uart #(
    parameter int DIV = 4340
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         sel,
    input  wire         we,
    input  wire  [3:0]  be,
    input  wire  [11:0] a,
    input  wire  [31:0] d,
    output logic        ok,
    output logic [31:0] q,
    input  wire         rx,
    output logic        tx,
    output logic        irq
);
    logic [15:0] div, t_cnt, r_cnt;
    logic [7:0]  tf [16], rf [8];
    logic [4:0]  t_n;
    logic [3:0]  r_n, t_w, t_r, t_bit, r_bit, bad;
    logic [2:0]  r_w, r_r;
    logic [8:0]  t_sh;
    logic [7:0]  r_sh;
    logic [1:0]  on;
    logic        put, got, pop, line, r_on, r_end;
    assign put  = sel && we && be[0] && a[11:2] == 10'd0;
    assign pop  = sel && !we && a[11:2] == 10'd0 && r_n != '0;
    assign got  = t_bit == '0 && t_n != '0;                              // the next byte goes out
    assign irq  = (on[0] && r_n != '0) || (on[1] && !t_n[4]);
    assign tx   = t_sh[0];
    assign r_end = r_on && r_cnt == '0;
    ctl_sync u_rx (.clk, .rst_n, .d(!rx), .q(line));                     // the idle line reads 0 here, so that a reset does not look like a start bit
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            div  <= 16'(DIV);
            t_sh <= '1;
            {t_cnt, r_cnt, t_n, r_n, t_w, t_r, t_bit, r_bit, r_w, r_r, on, r_on, bad} <= '0;
        end else begin
            if (sel && we && be == '1 && a[11:2] == 10'd2) div <= d[15:0];
            if (sel && we && be == '1 && a[11:2] == 10'd3) on  <= d[1:0];
            // out: t_bit counts start bit, 8 bits, stop bit down from 10
            t_n <= t_n + 5'(put && !t_n[4]) - 5'(got);
            if (put && !t_n[4]) t_w <= t_w + 1'b1;
            if (got) begin
                t_r   <= t_r + 1'b1;
                t_sh  <= {tf[t_r], 1'b0};
                t_bit <= 4'd10;
                t_cnt <= div - 1'b1;
            end else if (t_bit != '0) begin
                t_cnt <= t_cnt == '0 ? div - 1'b1 : t_cnt - 1'b1;
                if (t_cnt == '0) {t_sh, t_bit} <= {1'b1, t_sh[8:1], t_bit - 1'b1};
            end
            // in: the first look half a bit after the edge, then one per bit
            if (!r_on) begin
                if (line) {r_on, r_bit, r_cnt} <= {1'b1, 4'd0, 16'(div >> 1)};
            end else begin
                r_cnt <= r_end ? div - 1'b1 : r_cnt - 1'b1;
                if (r_end) begin
                    r_bit <= r_bit + 1'b1;
                    if ((r_bit == '0 && !line) || r_bit == 4'd9) r_on <= 1'b0;
                end
            end
            r_n <= r_n + 4'(r_end && r_bit == 4'd9 && !line && !r_n[3]) - 4'(pop);
            if (r_end && r_bit == 4'd9 && !line && !r_n[3]) r_w <= r_w + 1'b1;
            if (pop) r_r <= r_r + 1'b1;
            bad[2:0] <= (bad[2:0] & ~(sel && we && be == '1 && a[11:2] == 10'd1 ? d[10:8] : 3'd0))
                        | {r_end && r_bit == 4'd9 && line, put && t_n[4], r_end && r_bit == 4'd9 && !line && r_n[3]};
        end
    always_ff @(posedge clk) begin
        if (put && !t_n[4]) tf[t_w] <= d[7:0];
        if (r_end && r_bit != '0 && r_bit != 4'd9) r_sh <= {!line, r_sh[7:1]};
        if (r_end && r_bit == 4'd9 && !line && !r_n[3]) rf[r_w] <= r_sh;
    end
    always_comb begin
        ok = !we || be == '1 || (be[0] && a[11:2] == 10'd0);
        q  = '0;
        unique case (a[11:2])
            10'd0:   q  = {r_n != '0, 23'd0, r_n != '0 ? rf[r_r] : 8'd0};
            10'd1:   q  = {21'd0, bad[2:0], 5'd0, t_n == '0 && t_bit == '0, !t_n[4], r_n != '0};
            10'd2:   q  = {16'd0, div};
            10'd3:   q  = {30'd0, on};
            default: ok = 1'b0;
        endcase
    end
endmodule
`default_nettype wire
