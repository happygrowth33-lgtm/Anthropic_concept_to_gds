// chan_dma_ctx: one command of the DMA at work: checks its place in HBM, walks through its list, shows the run of pages whose turn it is and gives the
// answer when everything that was started has ended. There are four, one for each kind {write, win}, so that a command that waits for its window
// holds up nobody else.
//
// When the link is lost (cut) a command stops where it stands: nothing more of it starts, and when everything that was started has been told it says once that
// it was cut (status 14, with the page that would have been next; without meaning if a list stood between two items). If nothing was left to start it ends as
// always. A command that has waited since before the loss (tk_old) ends at once in the same way.
//
// A run lies in the flash from {page, lane} on, the lane counts first. gb: word in HBM of lane 0 of the group that comes next, also if the run begins
// in the middle of a group; so page p of lane q stands at gb + 16 q, and with groups = 1 beat b of all four lanes at gb + b.
`default_nettype none
module chan_dma_ctx #(
    parameter int A_W = 25
) (
    input  wire              clk,
    input  wire              rst_n,
    input  wire              write,             // constant
    input  wire  [A_W-1:0]   cfg_lo, cfg_hi,
    // command
    output logic             idle,
    input  wire              tk_v,
    input  wire  [7:0]       tk_tag,
    input  wire              tk_list,
    input  wire  [21:0]      tk_page,
    input  wire  [1:0]       tk_lane,
    input  wire  [A_W-1:0]   tk_word,
    input  wire  [15:0]      tk_count,
    input  wire              tk_old,            // the link was lost while it waited
    // the run
    output logic             ru_v,
    output logic [21:0]      ru_page,
    output logic [1:0]       ru_lane,
    output logic [15:0]      ru_left,           // pages
    output logic [A_W-1:0]   ru_gb,
    output logic             ru_grp,
    input  wire              ad_v,              // something was started: a page (write) or ad_g groups
    input  wire  [3:0]       ad_g,
    input  wire              dec,               // one of them has ended
    input  wire              bad,               // a page has failed
    input  wire              cut,               // the link is lost; long enough for every step of this circuit, and nothing is started (ad_v) meanwhile
    // list: a word of it from HBM into the buffer, an item out of the buffer
    output logic             lr_v,
    output logic [A_W-1:0]   lr_a,
    input  wire              lr_r,
    input  wire              lr_here,
    output logic             ir_v,
    output logic [4:0]       ir_i,
    input  wire              ir_r,              // the item stands at it_d one cycle later
    input  wire  [63:0]      it_d,
    // an item that is refused, or the end of a command that was cut
    output logic             rf_v,
    output logic [21:0]      rf_page,
    output logic [1:0]       rf_lane,
    output logic             rf_lost,           // the second
    input  wire              rf_r,
    // answer
    output logic             fi_v,
    output logic [7:0]       fi_tag,
    output logic [1:0]       fi_err,            // {refused, pages have failed}
    input  wire              fi_r
);
    typedef enum logic [3:0] {IDLE, SUM, CHECK, RUN, REFUSE, L_CHECK, L_READ, L_WAIT, I_READ, I_GET, I_LOOK, DRAIN, TELL, ANSWER} st_t;
    st_t             st;
    logic            list, first;               // first: nothing of the list was seen yet
    logic [15:0]     items;                     // that may still come
    logic [A_W-1:0]  lw, word;
    logic [4:0]      li;
    logic [7:0]      out;                       // started and not ended
    logic [A_W+1:0]  top;                       // first word behind the run
    logic            low;
    logic [63:0]     it;
    logic            l_end, i_last;
    logic [2:0]      skip;                      // pages of the first group that are not wanted
    logic            cut_, leave;               // it was cut before everything had started; this step can be left at once
    assign idle    = st == IDLE;
    assign ru_v    = st == RUN && ru_left != '0;
    assign lr_v    = st == L_READ;
    assign lr_a    = lw;
    assign ir_v    = st == I_READ;
    assign ir_i    = li;
    assign rf_v    = st == REFUSE || st == TELL;
    assign rf_lost = st == TELL;
    assign rf_page = ru_page;
    assign rf_lane = ru_lane;
    assign fi_v    = st == ANSWER;
    assign l_end   = it == '1;
    assign i_last  = items == 16'd1;
    assign skip    = {1'b0, ru_lane};
    assign leave   = st == SUM || st == CHECK || st == RUN && ru_left != '0 || st == L_CHECK || st == L_READ && !lr_r || st == I_READ || st == I_GET || st == I_LOOK;
    wire   [15:0]    n_ad = write ? 16'd1 : 16'({ad_g, 2'b00}) - 16'(skip);      // pages that this step covers
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st     <= IDLE;
            out    <= '0;
            fi_err <= '0;
            cut_   <= 1'b0;
        end else begin
            out <= out + 8'(ad_v) - 8'(dec);
            if (bad) fi_err[0] <= 1'b1;
            if (st == IDLE)                             cut_ <= tk_v && tk_old;
            else if (cut && (leave || st == L_WAIT))    cut_ <= 1'b1;        // a word of the list that is on its way has to come first
            if ((cut || cut_) && leave) st <= DRAIN;
            else unique case (st)
                IDLE:    if (tk_v) begin
                             fi_err <= '0;
                             st     <= tk_old ? DRAIN : tk_count == '0 ? ANSWER : tk_list ? L_CHECK : SUM;
                         end
                SUM:     st <= CHECK;
                CHECK:   if (!low && top <= (A_W+2)'(cfg_hi) && !(ru_grp && (write || ru_lane != '0))) st <= RUN;
                         else if (list) st <= REFUSE;
                         else begin fi_err[1] <= 1'b1; st <= ANSWER; end
                RUN:     if (ru_left == '0) st <= !list || i_last ? DRAIN : li == '1 ? L_CHECK : I_READ;
                REFUSE:  if (rf_r) begin fi_err[0] <= 1'b1; st <= i_last ? DRAIN : li == '1 ? L_CHECK : I_READ; end
                L_CHECK: if (lw >= cfg_lo && lw < cfg_hi) st <= L_READ;
                         else begin fi_err[first] <= 1'b1; st <= DRAIN; end
                L_READ:  if (lr_r) st <= L_WAIT;
                L_WAIT:  if (lr_here) st <= I_READ;
                I_READ:  if (ir_r) st <= I_GET;
                I_GET:   st <= I_LOOK;
                I_LOOK:  st <= l_end ? DRAIN : SUM;
                DRAIN:   if (out == '0) st <= cut_ ? TELL : ANSWER;
                TELL:    if (rf_r) begin fi_err[0] <= 1'b1; st <= ANSWER; end
                default: if (fi_r) st <= IDLE;
            endcase
        end
    always_ff @(posedge clk) begin
        if (st == IDLE && tk_v) begin
            {fi_tag, list, items, first, lw, li} <= {tk_tag, tk_list, tk_count, 1'b1, tk_word, 5'd0};
            {ru_page, ru_lane, word, ru_left, ru_grp} <= {tk_page, tk_lane, tk_word, tk_count, 1'b0};
        end
        if (st == I_GET) it <= it_d;
        if (st == I_LOOK) begin
            {ru_page, ru_lane, word, ru_grp} <= {it[21:0], it[23:22], it[32 +: A_W], it[31]};
            ru_left <= it[31] ? 16'({it[30:24], 2'b00}) + 16'd4 : 16'(it[30:24]) + 16'd1;
        end
        if (st == SUM) begin
            top <= (A_W+2)'(word) + (A_W+2)'({ru_left, 4'd0});
            low <= word < cfg_lo;
        end
        if (st == CHECK) ru_gb <= ru_grp ? word : word - A_W'({ru_lane, 4'd0});
        // on to the next item
        if ((st == RUN && ru_left == '0 || st == REFUSE && rf_r) && list) begin
            items <= items - 1'b1;
            li    <= li + 1'b1;
            if (li == '1) lw <= lw + 1'b1;
        end
        if (st == L_READ) first <= 1'b0;
        if (ad_v) begin
            ru_left <= ru_left <= n_ad ? '0 : ru_left - n_ad;
            if (write) {ru_page, ru_lane} <= {ru_page, ru_lane} + 24'd1;
            else       {ru_page, ru_lane} <= {ru_page + 22'(ad_g), 2'd0};
            if (!write || ru_lane == '1) ru_gb <= ru_gb + (write ? A_W'(64) : A_W'({ad_g, 6'd0}));
        end
    end
endmodule
`default_nettype wire
