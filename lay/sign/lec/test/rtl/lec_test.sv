// Small block for flow/lec_rtl.py: everything the synthesis does to registers so that names and numbers no longer agree.
`default_nettype none
module lec_test #(parameter int TRAP = 0) (
    input  wire         clk, rst_n,
    input  wire         go, stop, sel, push, pop,
    input  wire  [2:0]  cmd,
    input  wire  [15:0] x,
    output logic [15:0] y,
    output logic [15:0] m,
    output logic [3:0]  s,
    output logic [3:0]  turn,
    output logic        half
);
    // a state machine called op beside registers whose names end in "op": the synthesis gives op one bit per state
    typedef enum logic [3:0] {IDLE, LOAD, WAIT, READ, SEND, HOLD, BACK, LAST, FAIL} op_t;
    op_t        op;
    logic [3:0] wb_op;
    logic       drop, stop_op;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) op <= IDLE;
        else case (op)
            IDLE: if (go)              op <= cmd == 3'd7 ? READ : LOAD;
            LOAD: if (cmd[0])          op <= WAIT;
            WAIT: if (stop)            op <= FAIL; else if (sel) op <= READ;
            READ:                      op <= SEND;
            SEND: if (cmd[1])          op <= HOLD;
            HOLD: if (!sel)            op <= BACK;
            BACK:                      op <= LAST;
            LAST: if (go || cmd[2])    op <= IDLE;
            FAIL: if (stop && sel)     op <= IDLE;
            default:                   op <= IDLE;
        endcase
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {wb_op, drop, stop_op} <= 6'b1010_1_0;
        else begin
            if (op == SEND || op == HOLD) wb_op <= wb_op ^ x[3:0];
            drop <= op == FAIL || (drop && op != IDLE); stop_op <= stop && op inside {WAIT, SEND, LAST};
        end

    // one length counter as in an error locator: at most 1, 3, 5, so its highest bits never become 1, which only the logic in front of it knows
    logic [3:0] len1, len2, len3;
    wire        d1 = x[3:0] != '0, d2 = x[7:4] != '0, d3 = x[11:8] != '0;
    always_ff @(posedge clk) begin
        len1 <= d1 ? 4'd1 : 4'd0;
        len2 <= d2 && len1 <= 4'd1 ? 4'd3 - len1 : len1;
        len3 <= d3 && len2 <= 4'd2 ? 4'd5 - len2 : len2;
    end

    // four entries of flip-flops in which some bits only ever get constants: the other bits are numbered anew; the read address has a register of
    // its own that the synthesis doubles
    logic [19:0] q [4];
    logic [1:0]  wp, rp, ra;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {wp, rp} <= '0;
        else begin if (push) wp <= wp + 2'd1; if (pop) rp <= rp + 2'd1; end
    always_ff @(posedge clk) begin
        if (push) q[wp] <= {x[15:9], 1'b0, x[8:3], 2'b00, x[2:0], 1'b1};
        if (pop || sel) ra <= rp;
    end
    assign m = q[ra][19:4] ^ {q[ra][3:0], 12'b0};

    // the same thing kept twice, a constant that runs down a chain, a clock edge that falls, a word behind an enable (clock gate)
    logic [15:0] word, a1, a2;
    logic [2:0]  c1, c2, c3;
    always_ff @(posedge clk) begin
        if (go) word <= x; if (go) a1 <= x + 16'd3; if (go) a2 <= 16'd3 + x;
        c1 <= {1'b0, x[1:0]}; c2 <= c1; c3 <= c2;
    end
    always_ff @(negedge clk or negedge rst_n) if (!rst_n) half <= 1'b1; else half <= sel;

    // One line that slang and Verilator read differently (found in hbf_link_rxq, 25 December): a cast keeps the sign of what it casts, so 2'(3) is -1,
    // and element -1 is x for slang, which throws the logic away without a word; Verilator takes element 3. Right is TRAP = 0.
    logic [3:0] four;
    always_ff @(posedge clk) begin
        four <= x[3:0];
        for (int i = 0; i < 4; i++) turn[i] <= TRAP != 0 ? four[2'(i + 2)] : four[(i + 2) % 4];
    end

    always_ff @(posedge clk) y <= (op == READ ? word : a1 ^ {a2[7:0], a2[15:8]}) + {len3, c3[2], c3, drop, stop_op, ra, wb_op};
    assign s = op;
endmodule
`default_nettype wire
