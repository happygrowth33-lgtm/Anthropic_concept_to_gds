// Bench sequencer for the 24-expert table. The vector sigmoid processes
// one BF16 logit at a time. Rank ties favor the lower expert index.
// Hold logits and bias stable from start until done.
`default_nettype none
module route6 (
    input wire clk, rst_n, start,
    input wire [23:0][15:0] logits,
    input wire [23:0][23:0] biases,
    output logic done,
    output logic [5:0][31:0] result
);
    typedef struct packed {
        logic valid;
        logic signed [26:0] score;
        logic [4:0] expert;
        logic [13:0] w;
        logic [7:0] n;
    } candidate;
    typedef enum logic [2:0] {IDLE, SCORE, MINIMUM, SUM, DIVIDE} state_t;
    state_t state;
    logic [4:0] index;
    logic [2:0] age, slot;
    logic [7:0] base;
    logic [26:0] total;
    candidate best [6], next_best [6];
    wire [15:0] x = logits[index];
    wire neg;
    wire [7:0] n;
    wire [12:0] q;
    vec_sigmoid #(.MW(12)) sigmoid(.clk, .x(x[14:7]==0 ? 20'd0 : {x,4'b0}), .neg, .n, .q);
    wire [23:0] fraction = {q,11'd0} >> n;
    always_comb begin
        candidate item;
        item.valid = 1;
        item.expert = index;
        item.score = 27'($signed(biases[index])) * 27'd4 +
                     (neg ? 27'(fraction) : 27'd16777216 - 27'(fraction));
        item.w = neg ? 14'(q) : 14'd8192 - 14'(fraction[23:11]);
        item.n = neg ? n : 0;
        for (int i=0; i<6; i++) begin
            if (item.valid && (!best[i].valid || $signed(item.score)>$signed(best[i].score))) begin
                next_best[i] = item;
                item = best[i];
            end else next_best[i] = best[i];
        end
    end
    // Compute the BF16 ratio of the selected weight to the sum, rounding
    // the exact quotient to nearest with even ties, flushing subnormals.
    function automatic logic [15:0] gate(input logic [13:0] w, input logic [7:0] distance, input logic [26:0] den);
        logic [35:0] a, b, t, r;
        int exponent;
        a = 36'(w)<<10;
        b = 36'(den);
        exponent = 127-int'(distance);
        for (int j=0; j<28; j++) if (a<b) begin
            a = a<<1;
            exponent--;
        end
        if (a==0 || b==0 || exponent<=0) return 0;
        t = (a<<7)/b;
        r = (a<<7)%b;
        if ((r<<1)>b || ((r<<1)==b && t[0])) t++;
        return 16'(((exponent-1)<<7)+int'(t));
    endfunction
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            state <= IDLE;
            done <= 0;
            index <= 0;
            slot <= 0;
        end else begin
            done <= 0;
            case (state)
                IDLE: if (start) begin
                    state <= SCORE;
                    index <= 0;
                    age <= 0;
                    slot <= 0;
                    total <= 0;
                    base <= '1;
                    for (int i=0; i<6; i++) best[i] <= '0;
                end
                SCORE: if (age==4) begin
                    for (int i=0; i<6; i++) best[i] <= next_best[i];
                    age <= 0;
                    if (index==23) state <= MINIMUM;
                    else index <= index+1'b1;
                end else age <= age+1'b1;
                MINIMUM: begin
                    if (base > best[slot].n) base <= best[slot].n;
                    if (slot==5) begin state <= SUM; slot <= 0; end
                    else slot <= slot+1'b1;
                end
                SUM: begin
                    total <= total + ((27'(best[slot].w)<<10) >> (best[slot].n-base));
                    if (slot==5) begin state <= DIVIDE; slot <= 0; end
                    else slot <= slot+1'b1;
                end
                DIVIDE: begin
                    result[slot] <= {gate(best[slot].w,best[slot].n-base,total), 11'b0, best[slot].expert};
                    if (slot==5) begin state <= IDLE; done <= 1; end
                    else slot <= slot+1'b1;
                end
                default: state <= IDLE;
            endcase
        end
endmodule
`default_nettype wire
