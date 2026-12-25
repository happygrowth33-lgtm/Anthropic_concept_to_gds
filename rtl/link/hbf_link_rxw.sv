// hbf_link_rxw: finds the write data in the flits and hands them to the ports.
//
// A beat of write data is a message of 14 granules, it may start anywhere in a flit
// and run into the next one. The other die may send up to 3.4 of them per flit, the
// base die writes one per cycle for all ports together, so the granules wait as they
// came: 16 lanes of three granules, each a FIFO of its own that keeps only what
// belongs to write data. 14 granules in a row touch 5 or 6 lanes, each once, and all
// messages before have left: the granules of the next message are always at the heads
// of its lanes, also when it runs on into the next flit. A lane is ready when the
// message's last granules have arrived.
//
//   heads of the 16 lanes -> keep the 14, fold 48 places into 16 -> turn -> one FIFO per port
//
// The credits limit the messages on the way, so no FIFO here can run over.
`default_nettype none
module hbf_link_rxw #(
    parameter int BEATS = 12                    // per port that the other die may have on the way
) (
    input  wire                 clk,
    input  wire                 rst_n,

    // one flit
    input  wire  [47:0][39:0]   gran,
    input  wire  [15:0]         lane_we,        // the lane holds granules of write data
    input  wire  [15:0]         lane_two,       // of two messages
    input  wire  [3:0]          at_v,           // a message starts in granules 14z .. 14z + 13,
    input  wire  [3:0][3:0]     at,             // here
    input  wire                 commit,         // the flit is good

    // bursts whose address is on offer or gone
    input  wire  [3:0]          aw_new,
    input  wire  [3:0][7:0]     aw_len,
    output logic [3:0]          aw_stop,

    output logic [3:0]          w_valid,
    input  wire  [3:0]          w_ready,
    output logic [3:0][511:0]   w_data,
    output logic [3:0]          w_last,
    output logic [3:0]          w_free,         // the place of a beat is free again
    output logic                pending
);
    localparam int LG   = $clog2(4 * BEATS);
    localparam int LG_P = $clog2(BEATS);
    localparam int M    = 14;

    // --------------------------------------------------------- lanes
    logic [15:0]       hv, two, pop;
    logic [47:0][39:0] hg;
    for (genvar i = 0; i < 16; i++) begin : lane
        hbf_link_fifo #(.AW(LG), .DW(121)) u_fifo (.clk, .rst_n, .we(lane_we[i]), .push(lane_we[i] && commit),
            .din({lane_two[i], gran[3*i +: 3]}), .valid(hv[i]), .pop(pop[i]), .dout({two[i], hg[3*i +: 3]}), .stop(1'b0), .fetch());
    end

    // where the messages start, one entry per flit that has any
    logic            rec_valid, rec_pop;
    logic [3:0]      rec_v, done, left, first;
    logic [3:0][3:0] rec_at;
    hbf_link_fifo #(.AW(LG), .DW(20)) u_rec (.clk, .rst_n, .we(|at_v), .push(|at_v && commit), .din({at_v, at}),
        .valid(rec_valid), .pop(rec_pop), .dout({rec_v, rec_at}), .stop(1'b0), .fetch());

    // --------------------------------------------------------- the next message
    logic        mv, take, go;
    logic [47:0] start, keep, n_keep;
    logic [15:0] need, n_need;                  // lanes
    logic [15:0] end_l, n_end;                  // the lane of the last granule
    logic [3:0]  turn, n_turn;
    assign left    = rec_v & ~done;
    assign first   = left & (~left + 1'b1);
    assign take    = rec_valid && (!mv || go);
    assign rec_pop = take && left == first;
    always_comb begin
        for (int g = 0; g < 48; g++) start[g] = first[g / M] && rec_at[g / M] == 4'(g % M);
        n_keep = '0; n_need = '0; n_end = '0; n_turn = '0;
        for (int g = 0; g < 48; g++) begin
            for (int i = 0; i < M; i++) begin
                n_keep[(g + i) % 48]        |= start[g];
                n_need[((g + i) % 48) / 3]  |= start[g];
            end
            n_end[((g + M - 1) % 48) / 3]   |= start[g];
            n_turn                          |= {4{start[g]}} & 4'(g);
        end
    end
    assign go  = mv && &(hv | ~need);
    assign pop = go ? need & ~(end_l & two) : '0;       // a lane with the start of the next message stays
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            mv   <= 1'b0;
            done <= '0;
        end else begin
            if (!mv || go)  mv   <= rec_valid;
            if (rec_pop)    done <= '0;
            else if (take)  done <= done | first;
        end
    always_ff @(posedge clk) if (take) begin
        keep  <= n_keep;
        need  <= n_need;
        end_l <= n_end;
        turn  <= n_turn;
    end

    // --------------------------------------------------------- fold, turn
    logic              fv, yv;
    logic [15:0][39:0] fold, n_fold;
    logic [3:0]        fturn;
    logic [69:0][7:0]  msg;                     // byte 0 first
    logic [1:0]        yp;
    logic [511:0]      yd;
    function automatic logic [69:0][7:0] turned(input logic [15:0][39:0] a, input logic [3:0] n);
        for (int b = 0; b < 4; b++) begin
            automatic logic [15:0][39:0] x = a;
            for (int i = 0; i < 16; i++) a[i] = n[b] ? x[(i + (1 << b)) % 16] : x[i];
        end
        return a[M-1:0];
    endfunction
    always_comb begin
        n_fold = '0;
        for (int g = 0; g < 48; g++) n_fold[g % 16] |= {40{keep[g]}} & hg[g];
    end
    assign msg = turned(fold, fturn);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {fv, yv} <= '0;
        else        {fv, yv} <= {go, fv};
    always_ff @(posedge clk) begin
        if (go) begin
            fold  <= n_fold;
            fturn <= turn;
        end
        if (fv) begin
            yp <= msg[0][3:2];
            for (int k = 0; k < 64; k++) yd[8*k +: 8] <= msg[66 - k];
        end
    end

    // --------------------------------------------------------- the ports
    logic [3:0] sv;
    for (genvar p = 0; p < 4; p++) begin : port
        logic            push, hs;
        logic [7:0][7:0] len;                   // of the bursts to come
        logic [3:0]      wp, rp;
        logic [7:0]      beat;
        assign push       = yv && yp == 2'(p);
        assign w_valid[p] = sv[p] && wp != rp;
        assign w_last[p]  = beat == len[rp[2:0]];
        assign hs         = w_valid[p] && w_ready[p];
        hbf_link_fifo #(.AW(LG_P), .DW(512)) u_fifo (.clk, .rst_n, .we(push), .push, .din(yd),
            .valid(sv[p]), .pop(hs), .dout(w_data[p]), .stop(1'b0), .fetch(w_free[p]));
        // an address leaves its FIFO in one cycle, is counted in the next one and seen here one later
        assign aw_stop[p] = 4'(wp - rp) >= 4'd6;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                wp   <= '0;
                rp   <= '0;
                beat <= '0;
            end else begin
                if (aw_new[p]) wp <= wp + 1'b1;
                if (hs) begin
                    beat <= w_last[p] ? '0 : beat + 1'b1;
                    if (w_last[p]) rp <= rp + 1'b1;
                end
            end
        always_ff @(posedge clk) if (aw_new[p]) len[wp[2:0]] <= aw_len[p];
    end
    assign pending = |hv || rec_valid || mv || fv || yv || |sv;
endmodule
`default_nettype wire
