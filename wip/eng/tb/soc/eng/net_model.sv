// net_model: the network as an engine adapter sees it, at its port of the second plane, with the limits of docs/design/soc.md 5.5. It only reacts; whether the words are right is said by
// ref_adapter.py, from the log.
//   <work>/send.txt   a packet per line: <sender> <place> <counter> <value> <pause> <word, hex>
//        sender     0 controller, 1 + 8 die + x - 1 a vector tile, 20 others; the packets of a sender stay in order, those of different senders mix by chance
//        place      0 none, 1 choices (4 per sender), 2, 3, 4 records of queue 0, 1, 2 (4, 4, 1)
//        counter    the packet waits until the adapter has added so much to this counter (copies for the own die; 0: does not wait), then `pause` cycles. Counter 62: marks of choices that the
//                   adapter has taken; counter 61: answers of registers that it has given. A second condition stands above the first: counter + 64 other counter, value + 65536 other value
//   <work>/log.txt    <cycle> <O|I> <word, hex>     O: left the adapter, I: came to it
// The ACK of a word of a collector comes +lat0 .. +lat1 cycles after its last quarter (own die), +far0 .. +far1 from the other die, so in any order.
`default_nettype none
module net_model import soc_rec_pkg::*; #(
    parameter int W = 634
) (
    input  wire          clk,
    input  wire          rst_n,
    input  var   longint now,
    input  wire          my_die,
    input  wire          si_valid,              // the adapter puts a word into the network
    output logic         si_ready,
    input  wire  [W-1:0] si_d,
    output logic         so_valid,              // a word out of the network
    input  wire          so_ready,
    output logic [W-1:0] so_d,
    output logic         done,                  // everything sent, acknowledged, and `adds` ADD packets seen; then a while of silence
    output longint       n_hwq, n_in, n_wait    // pieces of 64 bytes; packets that came to the adapter; cycles in which it did not take one
);
    localparam int H = 576;
    localparam int LIM [5] = '{1 << 30, 4, 4, 4, 1};
    typedef struct {int place, counter, value, pause; logic [W-1:0] d;} pk_t;
    typedef struct {longint t; logic [W-1:0] d;} ak_t;
    pk_t         q [24][$];
    ak_t         ack [$];
    int          used [24][5];
    longint      ready_at [24];                 // the head may go from this cycle on; -1: its condition is not met yet
    logic [15:0] cnt [2][64];
    logic [3:0]  mask [int];                    // quarters of a word of a collector: {die, y, x, place}
    int          busy, gap, lat0, lat1, far0, far1, adds, n_add, stall_len, quiet;
    longint      last;
    int          fl;
    bit          brief;                         // +brief=1: a long run; the log has no activations and no numbers of sums
    string       dir;
    function automatic int arg(input string n, input int d);
        automatic int v;
        arg = $value$plusargs({n, "=%d"}, v) ? v : d;
    endfunction
    function automatic logic [W-1:0] mk_ack(input logic [9:0] xm, input logic [16:0] ym, input logic far, input int place, input int what, input int x, input int y, input int queue);
        automatic logic [24:0] a = '0;
        mk_ack = '0;
        a[A_ACK_PLACE_LSB +: A_ACK_PLACE_W] = 8'(place);
        a[A_ACK_WHAT_LSB +: A_ACK_WHAT_W]   = 2'(what);
        a[A_ACK_Y_LSB +: A_ACK_Y_W]         = 5'(y);
        a[A_ACK_X_LSB +: A_ACK_X_W]         = 4'(x);
        a[A_ACK_QUEUE_LSB +: A_ACK_QUEUE_W] = 3'(queue);
        mk_ack[H+HDR_XM_LSB +: HDR_XM_W]     = xm;
        mk_ack[H+HDR_YM_LSB +: HDR_YM_W]     = ym;
        mk_ack[H+HDR_FAR_LSB]                = far;
        mk_ack[H+HDR_ADDR_LSB +: HDR_ADDR_W] = a;
        mk_ack[H+HDR_KIND_LSB +: HDR_KIND_W] = 4'(KIND_ACK);
    endfunction
    function automatic int place_no(input logic [9:0] m);
        place_no = -1;
        for (int i = 0; i < 10; i++) if (m[i]) place_no = i;
    endfunction
    function automatic int row_no(input logic [16:0] m);
        row_no = -1;
        for (int i = 0; i < 17; i++) if (m[i]) row_no = i;
    endfunction
    initial begin
        automatic int f, s, a, b, c, p;
        automatic logic [W-1:0] d;
        if (!$value$plusargs("work=%s", dir)) dir = ".";
        brief = arg("brief", 0) != 0;
        busy = arg("obusy", 0); gap = arg("igap", 0); lat0 = arg("lat0", 160); lat1 = arg("lat1", 380); far0 = arg("far0", 300); far1 = arg("far1", 380); adds = arg("adds", 0); stall_len = arg("ostall", 8); quiet = arg("quiet", 1500);
        f = $fopen({dir, "/send.txt"}, "r");
        if (f != 0) begin
            while ($fscanf(f, "%d %d %d %d %d %h", s, a, b, c, p, d) == 6) q[s].push_back('{a, b, c, p, d});
            $fclose(f);
        end
        fl = $fopen({dir, "/log.txt"}, "w");
    end
    final $fclose(fl);
    int off = 0;
    logic [W-1:0] was;
    logic         held = 1'b0;
    always @(posedge clk) if (!rst_n) begin
        si_ready <= 1'b0; so_valid <= 1'b0; done <= 1'b0; n_add = 0; n_hwq <= 0; n_in <= 0; n_wait <= 0; last = 0; held <= 1'b0;
        for (int s = 0; s < 24; s++) begin ready_at[s] = -1; for (int i = 0; i < 5; i++) used[s][i] = 0; end
        for (int c = 0; c < 64; c++) begin cnt[0][c] = '0; cnt[1][c] = '0; end
    end else begin
        // ---- from the adapter
        if (off > 0) off--;
        else if (busy > 0 && $urandom_range(999) < busy) off = $urandom_range(stall_len) + 1;
        si_ready <= off == 0;
        if (held && !(si_valid && si_d === was)) $fdisplay(fl, "%0d V a word changes or goes away before it was taken", now);
        held <= si_valid && !si_ready;
        was  <= si_d;
        if (si_valid && si_ready) begin
            automatic logic [57:0] h  = si_d[H +: 58];
            automatic logic [24:0] a  = h[HDR_ADDR_LSB +: HDR_ADDR_W];
            automatic logic [63:0] x  = si_d[512 +: 64];
            automatic logic        fr = h[HDR_FAR_LSB];
            automatic int          px = place_no(h[HDR_XM_LSB +: HDR_XM_W]), py = row_no(h[HDR_YM_LSB +: HDR_YM_W]);
            $fdisplay(fl, "%0d O %h", now, brief && int'(h[HDR_KIND_LSB +: HDR_KIND_W]) == KIND_HWQ ? si_d & {{(W-512){1'b1}}, 512'd0} : si_d);
            last = now;
            case (int'(h[HDR_KIND_LSB +: HDR_KIND_W]))
                KIND_HWQ: begin
                    automatic int k = {fr, 5'(py), 4'(px), x[X_HWQ_CPLACE_LSB +: X_HWQ_CPLACE_W]};
                    n_hwq <= n_hwq + 1;
                    if (!mask.exists(k)) mask[k] = '0;
                    mask[k][x[X_HWQ_QUARTER_LSB +: 2]] = 1'b1;
                    if (mask[k] == '1 || x[X_HWQ_SINGLE_LSB]) begin
                        mask[k] = '0;
                        ack.push_back('{now + longint'(fr ? $urandom_range(far1, far0) : $urandom_range(lat1, lat0)),
                            mk_ack(10'(1 << x[X_HWQ_X_LSB +: X_HWQ_X_W]), 17'(1 << x[X_HWQ_Y_LSB +: X_HWQ_Y_W]), x[X_HWQ_FAR_LSB], int'(x[X_HWQ_CPLACE_LSB +: X_HWQ_CPLACE_W]), 0, px, py, int'(fr))});     // queue = 1: the port stands in the other die
                    end
                end
                KIND_ADD: begin
                    n_add++;
                    cnt[fr][a[A_ADD_COUNTER_LSB +: A_ADD_COUNTER_W]] += 16'(a[A_ADD_VALUE_LSB +: A_ADD_VALUE_W]);
                end
                KIND_ACK: begin
                    automatic int qu = int'(a[A_ACK_QUEUE_LSB +: A_ACK_QUEUE_W]);
                    if (qu == 3) used[1 + 8 * int'(fr ^ my_die) + px - 1][1]--;
                    else if (qu < 3) used[0][2 + qu]--;
                end
                KIND_REC: ack.push_back('{now + longint'($urandom_range(lat1, lat0)), mk_ack(10'(1 << EX), 17'(1 << EY), 1'b0, 0, 2, px, py, 0)});      // an event: the controller takes it
                KIND_REG: begin cnt[0][61]++; cnt[1][61]++; end
                default: ;
            endcase
        end
        // ---- to the adapter
        if (so_valid && !so_ready) n_wait <= n_wait + 1;
        if (so_valid && so_ready) begin
            if (!brief || int'(so_d[H+HDR_KIND_LSB +: HDR_KIND_W]) != KIND_ACT) $fdisplay(fl, "%0d I %h", now, so_d);
            n_in <= n_in + 1;
            last = now;
            if (int'(so_d[H+HDR_KIND_LSB +: HDR_KIND_W]) == KIND_CHO) begin
                automatic logic m = 1'b0;
                for (int i = 0; i < 8; i++) m |= so_d[64*i + F_CHO_CHOICE_LAST_LSB];
                if (m) begin cnt[0][62]++; cnt[1][62]++; end
            end
        end
        if (!so_valid || so_ready) begin
            automatic int can [$];
            so_valid <= 1'b0;
            for (int s = 0; s < 24; s++) if (q[s].size() != 0) begin
                if (ready_at[s] < 0) begin
                    automatic logic [15:0] c1 = cnt[s > 8 && s < 17 ? !my_die : s > 0 && s < 9 ? my_die : 1'b0][q[s][0].counter % 64], c2 = cnt[s > 8 && s < 17 ? !my_die : s > 0 && s < 9 ? my_die : 1'b0][q[s][0].counter / 64];
                    if ((q[s][0].counter % 64 == 0 || signed'(16'(c1 - 16'(q[s][0].value & 65535))) >= 0) && (q[s][0].counter / 64 == 0 || signed'(16'(c2 - 16'(q[s][0].value >> 16))) >= 0)) ready_at[s] = now + longint'(q[s][0].pause);
                end
                if (ready_at[s] >= 0 && now >= ready_at[s] && used[s][q[s][0].place] < LIM[q[s][0].place]) can.push_back(s);
            end
            if (gap == 0 || $urandom_range(999) >= gap) begin
                automatic int due = -1, n = 0;
                for (int i = 0; i < ack.size(); i++) if (ack[i].t <= now) begin n++; if ($urandom_range(n - 1) == 0) due = i; end
                if (due >= 0 && (can.size() == 0 || $urandom_range(1) == 0)) begin
                    so_valid <= 1'b1;
                    so_d     <= ack[due].d;
                    ack.delete(due);
                end else if (can.size() != 0) begin
                    automatic int s = can[$urandom_range(can.size() - 1)];
                    so_valid <= 1'b1;
                    so_d     <= q[s][0].d;
                    used[s][q[s][0].place]++;
                    void'(q[s].pop_front());
                    ready_at[s] = -1;
                end
            end
        end
        begin
            automatic int n = ack.size();
            for (int s = 0; s < 24; s++) n += q[s].size();
            done <= n == 0 && !so_valid && n_add >= adds && now - last > longint'(quiet);
        end
    end
    int EX, EY;                                 // where the engine stands
    initial begin EX = arg("ex", 0); EY = arg("ey", 1); end
    task automatic show();
        automatic int n = 0;
        for (int s = 0; s < 24; s++) if (q[s].size() != 0) $display("  sender %0d: %0d packets left, the next one is kind %0d, place %0d (%0d used), waits for counter %0d (%0d) >= %0d", s, q[s].size(), q[s][0].d[H+HDR_KIND_LSB +: 4], q[s][0].place, used[s][q[s][0].place], q[s][0].counter, cnt[0][q[s][0].counter % 64], q[s][0].value);
        $display("  ACKs on their way %0d, ADD packets %0d of %0d, pieces of sums %0d", ack.size(), n_add, adds, n_hwq);
    endtask
endmodule
`default_nettype wire
