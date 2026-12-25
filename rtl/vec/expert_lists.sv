// expert_lists: for every expert of a stack the tokens that want it, in the order of the flash.
//
// Experts stream from flash in one fixed order, cfg_first .. cfg_last. The router delivers
// token by token; here every choice is hung onto the list of its expert. Once the last token
// of a batch is in, the lists come out expert by expert: a tile has ROWS rows, so an expert
// with more tokens takes several passes over its weights (t_more: the same weights again), and
// an expert that nobody wants takes one beat without a token (t_none: skip its weights).
//
// Lists are chains in memory: per expert {tokens, last entry, first entry}, per entry the next
// one and the gate. An entry's number is {token, slot}, so the token itself is not stored. Two
// banks: one batch fills while the one before is read. A tile's rows are in order of arrival.
`default_nettype none
module expert_lists #(
    parameter int EXPERTS = 384,
    parameter int TOK_W   = 10,                 // 2**TOK_W tokens in a batch at most
    parameter int ROWS    = 32,                 // rows of a tile, a power of two
    localparam int E_W    = $clog2(EXPERTS),
    localparam int I_W    = TOK_W + 2,          // number of an entry
    localparam int X_W    = 2*I_W + TOK_W + 1,
    localparam int R_W    = $clog2(ROWS)
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [E_W-1:0]      cfg_first,      // experts on this stack
    input  wire  [E_W-1:0]      cfg_last,
    // choices, all of a token together
    input  wire                 r_valid,
    output logic                r_ready,
    input  wire  [TOK_W-1:0]    r_token,
    input  wire  [1:0]          r_slot,
    input  wire  [E_W-1:0]      r_expert,
    input  wire  [15:0]         r_gate,
    input  wire                 r_last,         // last entry of the batch
    // lists
    output logic                t_valid,
    input  wire                 t_ready,
    output logic [E_W-1:0]      t_expert,
    output logic                t_none,         // nobody wants this expert
    output logic [R_W-1:0]      t_row,
    output logic [TOK_W-1:0]    t_token,
    output logic [15:0]         t_gate,
    output logic                t_last,         // last row of a pass
    output logic                t_more,         // with t_last: another pass of this expert follows
    output logic                t_end,          // last beat of the batch
    // expert table, {bank, expert} -> {tokens, last, first}
    output logic                x_we,
    output logic [E_W:0]        x_waddr,
    output logic [X_W-1:0]      x_wdata,
    output logic                x_re,
    output logic [E_W:0]        x_raddr,
    input  wire  [X_W-1:0]      x_rdata,
    // entries, {bank, entry} -> next one, gate
    output logic                n_we,
    output logic [I_W:0]        n_waddr,
    output logic [I_W-1:0]      n_wdata,
    output logic                g_we,
    output logic [I_W:0]        g_waddr,
    output logic [15:0]         g_wdata,
    output logic                e_re,           // both at once
    output logic [I_W:0]        e_raddr,
    input  wire  [I_W-1:0]      n_rdata,
    input  wire  [15:0]         g_rdata
);
    // ------------------------------------------------------- new entries, 4 cycles each
    typedef enum logic [2:0] {CLEAR, TAKE, LOOK, WAIT, HANG} fill_t;
    fill_t              fs;
    logic [1:0]         full;                   // bank holds a complete batch
    logic               fb, f_last, f_done, e_done, eb;
    logic               mine;                   // the expert lives on this stack
    logic [E_W:0]       sweep;
    logic [I_W-1:0]     f_id;
    logic [E_W-1:0]     f_e;
    logic [15:0]        f_gate;
    logic [TOK_W:0]     f_n;
    logic [I_W-1:0]     f_tail, f_head;
    assign r_ready = fs == TAKE && !full[fb];
    assign f_done  = fs == HANG || (fs == LOOK && !mine);
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            fs    <= CLEAR;
            sweep <= '0;
            fb    <= 1'b0;
            full  <= '0;
        end else begin
            case (fs)
                CLEAR: begin
                    sweep <= sweep + 1'b1;
                    if (sweep == '1) fs <= TAKE;
                end
                TAKE:    if (r_valid && r_ready) fs <= LOOK;
                LOOK:    fs <= mine ? WAIT : TAKE;
                WAIT:    fs <= HANG;
                default: fs <= TAKE;
            endcase
            if (f_done && f_last) begin
                full[fb] <= 1'b1;
                fb       <= !fb;
            end
            if (e_done) full[eb] <= 1'b0;
        end
    always_ff @(posedge clk) begin
        if (r_valid && r_ready) begin
            f_id   <= {r_token, r_slot};
            f_e    <= r_expert;
            mine   <= r_expert >= cfg_first && r_expert <= cfg_last;
            f_gate <= r_gate;
            f_last <= r_last;
        end
        if (fs == WAIT) {f_n, f_tail, f_head} <= x_rdata;
    end

    // ------------------------------------------------- lists, 2 cycles per token, 4 per expert
    typedef enum logic [2:0] {IDLE, ASK, GET, WIPE, NODE, SEND} send_t;
    send_t              es;
    logic [E_W-1:0]     e;
    logic [TOK_W:0]     left;
    logic [I_W-1:0]     id;
    logic [R_W-1:0]     row;
    logic               room, none, push, one, over, fill_rd, fill_wr;
    assign fill_rd = fs == LOOK && mine;
    assign fill_wr = fs == HANG || fs == CLEAR;
    assign none    = left == '0;
    assign one     = left == (TOK_W+1)'(1);
    assign push    = room && (es == SEND || (es == WIPE && !fill_wr && none));
    assign over    = push && (none || one);     // done with this expert
    assign e_done  = over && e == cfg_last;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            es <= IDLE;
            eb <= 1'b0;
        end else begin
            case (es)
                IDLE:    if (full[eb]) es <= ASK;
                ASK:     if (!fill_rd) es <= GET;
                GET:     es <= WIPE;
                WIPE:    if (!fill_wr && (!none || room)) es <= !none ? NODE : e_done ? IDLE : ASK;
                NODE:    es <= SEND;
                default: if (room) es <= !one ? NODE : e_done ? IDLE : ASK;
            endcase
            if (e_done) eb <= !eb;
        end
    always_ff @(posedge clk) begin
        if (es == IDLE) e <= cfg_first;
        else if (over)  e <= e + 1'b1;
        if (es == GET) begin
            left <= x_rdata[2*I_W +: TOK_W+1];
            id   <= x_rdata[I_W-1:0];
            row  <= '0;
        end else if (es == SEND && room) begin
            left <= left - 1'b1;
            id   <= n_rdata;
            row  <= row + 1'b1;
        end
    end
    vec_queue #(.W(E_W+R_W+TOK_W+20), .LG(2)) u_q (.clk, .rst_n, .room, .take(push), .put(push),
        .d({e, none, row, id[I_W-1:2], none ? 16'd0 : g_rdata, none || one || row == '1, !none && !one && row == '1, e_done}),
        .valid(t_valid), .ready(t_ready), .q({t_expert, t_none, t_row, t_token, t_gate, t_last, t_more, t_end}));

    // ------------------------------------------------------- memories: new entries go first
    assign x_re    = fill_rd || es == ASK;
    assign x_raddr = fill_rd ? {fb, f_e} : {eb, e};
    assign x_we    = fill_wr || es == WIPE;
    assign x_waddr = fs == CLEAR ? sweep : fs == HANG ? {fb, f_e} : {eb, e};
    assign x_wdata = fs == HANG ? {f_n + 1'b1, f_id, f_n == '0 ? f_id : f_head} : '0;
    assign n_we    = fs == HANG && f_n != '0;
    assign n_waddr = {fb, f_tail};
    assign n_wdata = f_id;
    assign g_we    = fs == HANG;
    assign g_waddr = {fb, f_id};
    assign g_wdata = f_gate;
    assign e_re    = es == NODE;
    assign e_raddr = {eb, id};

    if (ROWS < 2 || ROWS != 1 << R_W) begin : g_size
        $error("size not supported");
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_hold:  assert property (@(posedge clk) disable iff (!rst_n) r_valid && !r_ready |=> r_valid && $stable({r_token, r_slot, r_expert, r_gate, r_last}));
    a_range: assert property (@(posedge clk) disable iff (!rst_n) cfg_first <= cfg_last && (E_W+1)'(cfg_last) < (E_W+1)'(EXPERTS));
    logic begun;                                // a batch is partly in
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n)                  begun <= 1'b0;
        else if (r_valid && r_ready) begun <= !r_last;
    a_share: assert property (@(posedge clk) disable iff (!rst_n)
        begun || full != '0 || fs == LOOK || fs == WAIT || fs == HANG |-> $stable({cfg_first, cfg_last}));
    a_count: assert property (@(posedge clk) disable iff (!rst_n) fs == HANG |-> f_n < (TOK_W+1)'(1 << TOK_W));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
