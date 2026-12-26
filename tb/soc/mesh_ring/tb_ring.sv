// Rate of a link of 1,792 bits (ring link, near link): words of 2,048 bits come at a given mean rate and in several patterns, wait in a queue, go through
// beat_pack, a row of registers as wire, and beat_unpack. Counted: words that arrive in the window, longest queue. Every word is compared.
// Run: verilator --binary --timing --assert -O3 -Wno-fatal -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -CFLAGS -fcoroutines --top-module tb_ring -Mdir build/tb_ring
//        rtl/soc/beat_pack.sv tb/soc/mesh_ring/tb_ring.sv && build/tb_ring/Vtb_ring +verilator+seed+1
`default_nettype none
module tb_ring;
    localparam int W = 2048, SB = 6, WIRE = 16, N = 60000, START = 4000;
    logic clk = 0, rst_n = 0;
    always #0.5 clk = ~clk;
    // word n: 64 pieces of 32 bits, all different
    function automatic logic [W-1:0] word(input int n);
        for (int i = 0; i < 64; i++) word[i*32 +: 32] = 32'(n) * 32'h9E3779B1 ^ (32'(i) * 32'h85EBCA6B + 32'(n >> 3));
    endfunction
    int   put, got, sent, most, bad, t, begun;     // words that have come, that have arrived, that the packer has taken
    real  rate, sum;
    int   kind, burst, left;
    wire  i_valid = put != sent;
    wire  i_ready, o_valid, o_first, u_valid;
    wire [7*W/8-1:0] o_d;
    wire [SB-1:0] o_s, u_s;
    wire [W-1:0]  u_d;
    logic [W-1:0] i_d;
    assign i_d = word(sent);
    beat_pack #(.W(W), .SB(SB)) u_pack (.clk, .rst_n, .i_valid, .i_ready, .i_d, .i_s(6'(sent)), .o_valid, .o_ready(1'b1), .o_first, .o_d, .o_s);
    logic [WIRE-1:0] v, f;
    logic [WIRE-1:0][7*W/8-1:0] d;
    logic [WIRE-1:0][SB-1:0] s;
    always_ff @(posedge clk or negedge rst_n) if (!rst_n) v <= '0; else v <= {v[WIRE-2:0], o_valid};
    always_ff @(posedge clk) begin f <= {f[WIRE-2:0], o_first}; d <= {d[WIRE-2:0], o_d}; s <= {s[WIRE-2:0], o_s}; end
    beat_unpack #(.W(W), .SB(SB)) u_unpack (.clk, .rst_n, .i_valid(v[WIRE-1]), .i_first(f[WIRE-1]), .i_d(d[WIRE-1]), .i_s(s[WIRE-1]), .o_valid(u_valid), .o_d(u_d), .o_s(u_s));
    int beats;
    always_ff @(posedge clk) if (rst_n) begin
        t <= t + 1;
        // kind 0: spread evenly; 1: at random; 2: bursts of `burst` words without a gap, then a pause; 3: always a word
        case (kind)
            0: begin sum = sum + rate / 256.0; if (sum >= 1.0) begin sum = sum - 1.0; put <= put + 1; end end
            1: if (real'($urandom) / 4294967296.0 < rate / 256.0) put <= put + 1;
            2: begin
                sum = sum + rate / 256.0;
                if (left == 0 && sum >= real'(burst)) begin sum = sum - real'(burst); left = burst; end
                if (left != 0) begin left = left - 1; put <= put + 1; end
            end
            default: if (put - sent < 4) put <= put + 1;
        endcase
        if (i_valid && i_ready) sent <= sent + 1;
        if (put - sent > most) most <= put - sent;
        if (o_valid && t >= START) beats <= beats + 1;
        if (u_valid) begin
            if (u_d != word(got) || u_s != 6'(got)) bad <= bad + 1;
            got <= got + 1;
        end
    end
    task automatic run(input string name, input int k, input real r, input int b);
        int g0, p0;
        rst_n = 0; kind = k; rate = r; burst = b; sum = 0; left = 0;
        put = 0; got = 0; sent = 0; most = 0; bad = 0; t = 0; beats = 0;
        repeat (3) @(negedge clk);
        rst_n = 1;
        repeat (START) @(negedge clk);
        g0 = got; p0 = put;
        repeat (N) @(negedge clk);
        $display("LINK %s | offered %0.1f | came %0.1f | arrived %0.1f GB/s | beats in use %0.1f %% | longest queue %0d words | words %0d | wrong %0d",
                 name, r, 256.0 * real'(put - p0) / N, 256.0 * real'(got - g0) / N, 100.0 * real'(beats) / N, most, got, bad);
    endtask
    initial begin
        run("always a word", 3, 256.0, 1);
        run("evenly", 0, 192.0, 1);
        run("evenly", 0, 219.4, 1);
        run("at random", 1, 192.0, 1);
        run("at random", 1, 219.4, 1);
        run("pages of 4 KiB", 2, 192.0, 16);
        run("pages of 4 KiB", 2, 219.4, 16);
        run("groups of four pages", 2, 192.0, 64);
        run("groups of four pages", 2, 219.4, 64);
        run("blocks from HBM", 2, 200.0, 16);
        run("pieces of 512 bytes from HBM", 2, 200.0, 2);
        run("single words, each alone", 0, 120.0, 1);
        run("single words, each alone", 0, 128.0, 1);
        $finish;
    end
endmodule
`default_nettype wire
