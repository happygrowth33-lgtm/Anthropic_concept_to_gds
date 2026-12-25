// hbf_csr_tmr: turns the timer registers (value and unit, 5.9.2.15) into cycles of the channel
// clock: 1, 2 or 4 ns, depending on the selected speed grade.
//
// It calculates all the time, one timer after the other, so that nothing has to tell it that a
// register has changed; a new value is there after 64 cycles at most. Results are rounded up and
// stop at the largest number that the user of the timer can count to:
//   limit      in steps of 1,024 cycles, up to 2**32 - 1 (73 minutes at 1 GHz); 0 only for value 0: no limit
//   wait_cyc   in cycles, up to 65,535; 0 for value 0
`default_nettype none
module hbf_csr_tmr (
    input  wire         clk,
    input  wire         rst_n,
    input  wire  [31:0] tmr0,                   // {value, unit}, unit 0..5: ns, us, ms, s, min, h
    input  wire  [31:0] tmr1,
    input  wire  [1:0]  grade,                  // 2**grade ns per cycle
    output logic [31:0] limit,
    output logic [15:0] wait_cyc
);
    localparam int TOP = 32 + 10 + 2;           // 2**32 steps of 1,024 cycles of 4 ns
    localparam int XW  = TOP + 10;              // and one more factor of 1,000

    typedef enum logic [2:0] {LOAD, TEST, PART, MULT, ROUND, ADD, SHIFT, STORE} st_t;
    st_t            st;
    logic           sel, by60;
    logic [1:0]     g, kilo, sixty;             // factors of 1,000 and of 60 still to go
    logic [XW-1:0]  x, t;
    logic [31:0]    src;
    logic           over;
    logic [3:0]     sh;                         // 2**sh ns per count
    assign src  = sel ? tmr1 : tmr0;
    assign over = x[XW-1:32] != '0;             // also if the calculation was cut short: 2**TOP / 2**12 = 2**32
    assign sh   = {!sel, 1'b0, !sel, 1'b0} + 4'(g);

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st       <= LOAD;
            sel      <= 1'b0;
            limit    <= '0;
            wait_cyc <= '0;
        end else
            case (st)
                LOAD:    st <= TEST;
                TEST:    st <= (kilo == '0 && sixty == '0) || x[XW-1:TOP] != '0 ? ROUND : PART;
                PART:    st <= MULT;
                MULT:    st <= TEST;
                ROUND:   st <= ADD;
                ADD:     st <= SHIFT;
                SHIFT:   st <= STORE;
                default: begin
                    if (!sel) limit    <= over ? '1 : x[31:0];
                    else      wait_cyc <= over || x[31:16] != '0 ? '1 : x[15:0];
                    sel <= !sel;
                    st  <= LOAD;
                end
            endcase
    always_ff @(posedge clk)
        case (st)
            LOAD: begin
                x     <= XW'(src[31:8]);
                kilo  <= src[2:0] >= 3'd3 ? 2'd3 : src[1:0];
                sixty <= src[2:0] == 3'd4 ? 2'd1 : src[2:0] == 3'd5 ? 2'd2 : 2'd0;
                g     <= grade;
            end
            TEST: by60 <= kilo == '0;
            // 1000 x = 1024 x - 24 x,  60 x = 64 x - 4 x
            PART: t <= by60 ? x << 2 : (x << 4) + (x << 3);
            MULT: begin
                x <= (by60 ? x << 6 : x << 10) - t;
                if (by60) sixty <= sixty - 1'b1;
                else      kilo  <= kilo - 1'b1;
            end
            ROUND: t <= (XW'(1) << sh) - 1'b1;
            ADD:   x <= x + t;
            SHIFT: x <= x >> sh;
            default: ;
        endcase
endmodule
`default_nettype wire
