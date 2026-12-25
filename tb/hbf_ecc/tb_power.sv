// tb_power: read traffic through the finished netlist of a layout, for power_layout.py. Random data, encoded by the RTL, each of
// the 576 cells wrong with probability P32 / 2^32 (+p32=), three words in four cycles (+idle: none). The simulator counts how
// often every net of the netlist changes (SAIF); the answers are compared with what was encoded, so the netlist is seen to work.
`default_nettype none
module tb_power
    import bch_code_pkg::*;
;
    localparam int TW = 7;
    logic               clk = 1'b0, rst_n = 1'b1;
    always #500 clk = ~clk;                      // 1 GHz

    function automatic logic [63:0] mix(logic [63:0] s);
        logic [63:0] z;
        z = (s ^ (s >> 30)) * 64'hbf58476d1ce4e5b9;
        z = (z ^ (z >> 27)) * 64'h94d049bb133111eb;
        return z ^ (z >> 31);
    endfunction

    int unsigned        p32 = 0, cycles = 2000;
    bit                 idle = 1'b0;
    int                 cyc = 0, words = 0, dirty = 0, good = 0, bad = 0;
    logic [63:0]        s = 64'd1;
    logic               e_v = 1'b0, eo_v, d_v = 1'b0, o_v, o_uecc, o_erased;
    logic [TW-1:0]      e_tag = '0, eo_tag, d_tag = '0, o_tag;
    logic [K-1:0]       e_data = '0, o_data;
    logic [CW-1:0]      eo_code, d_code = '0;
    logic [2:0]         o_ncorr;
    logic [K-1:0]       sent [1 << TW];
    int                 wrong [1 << TW];

    bch_enc #(.TAG_W(TW)) u_enc (.clk, .rst_n, .i_valid(e_v), .i_tag(e_tag), .i_data(e_data), .o_valid(eo_v), .o_tag(eo_tag), .o_code(eo_code));
    hbf_ecc_dec_gl u_gl (.clk, .rst_n, .v(d_v), .tag(d_tag), .code(d_code), .o_v, .o_tag, .o_data, .o_ncorr, .o_uecc, .o_erased);

    always @(posedge clk) begin
        cyc <= cyc + 1;
        rst_n <= !(cyc inside {[2:5]});
        e_v <= 1'b0;
        if (cyc > 8 && !idle && cyc % 4 != 3) begin
            logic [63:0] x;
            x = s;
            for (int i = 0; i < K / 64; i++) begin
                x = x + 64'h9e3779b97f4a7c15;
                e_data[64*i +: 64] <= mix(x);
            end
            s <= x;
            e_v <= 1'b1;
            e_tag <= e_tag + 1'b1;
        end
        if (e_v) sent[e_tag] <= e_data;
        d_v <= eo_v;
        if (eo_v) begin
            logic [CW-1:0] e;
            for (int i = 0; i < CW; i++) e[i] = $urandom() < p32;
            d_code <= eo_code ^ e;
            d_tag <= eo_tag;
            wrong[eo_tag] <= $countones(e[N:0]);
            words <= words + 1;
            dirty <= dirty + int'(e[N-1:0] != '0);
        end
        if (o_v) begin
            if (wrong[o_tag] <= T ? (o_data == sent[o_tag] && int'(o_ncorr) == wrong[o_tag] && !o_uecc && !o_erased) : o_uecc) good <= good + 1;
            else bad <= bad + 1;
        end
        if (cyc == int'(cycles)) begin
            $display("tb_power: %0d cycles, %0d words, %0d dirty, %0d right, %0d wrong", cyc, words, dirty, good, bad);
            $finish;
        end
    end

    initial begin
        string f;
        void'($value$plusargs("p32=%d", p32));
        void'($value$plusargs("cycles=%d", cycles));
        idle = $test$plusargs("idle") != 0;
        if ($value$plusargs("saif=%s", f)) begin
            $dumpfile(f);
            $dumpvars(0, u_gl);
        end
    end
endmodule
`default_nettype wire
