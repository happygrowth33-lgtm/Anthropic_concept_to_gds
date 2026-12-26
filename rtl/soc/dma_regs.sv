// dma_regs: how the controller gives copy commands to the DMA of up to 32 flash channels, and hears of them (registers: docs/design/ctl.md).
//
// Runs in the clock of the strips; reg_cdc stands before it. One command register for all channels: GO names the channels that get the command, each takes
// it by its own handshake. A channel has at most DQ commands that the program has not heard of, and a place for the answer of each, so no answer gets lost.
// Errors of single pages go into one queue; what does not fit is remembered per channel (LOST), and dn_err of the command says it anyway.
// Every 16 channels (one stack of flash) have one window: a time that runs down. While it is open copies may take the whole flash.
`default_nettype none
module dma_regs #(
    parameter int NC = 32,                      // channels, 16 for each window
    parameter int DQ = 4,                       // commands per channel
    parameter int EQ_LG = 4,                    // places of the queue for errors
    localparam int NW = (NC + 15) / 16,
    localparam int NC_LG = $clog2(NC)
) (
    input  wire                 clk,
    input  wire                 rst_n,

    input  wire                 reg_valid,
    output logic                reg_ready,
    input  wire                 reg_write,
    input  wire  [19:0]         reg_addr,
    input  wire  [31:0]         reg_wdata,
    input  wire  [3:0]          reg_strb,
    output logic [31:0]         reg_rdata,
    output logic                irq,

    // to and from the DMA of each channel
    output logic [NC-1:0]       cp_valid,
    input  wire  [NC-1:0]       cp_ready,
    output logic [75:0]         cp_d,           // the same for all: {tag 8, win 1, list 1, write 1, page 22, lane 2, word 25, count 16}
    input  wire  [NC-1:0]       dn_valid,       // pulses, always taken
    input  wire  [NC-1:0][7:0]  dn_tag,
    input  wire  [NC-1:0][3:0]  dn_err,
    input  wire  [NC-1:0]       er_valid,
    input  wire  [NC-1:0][21:0] er_page,
    input  wire  [NC-1:0][1:0]  er_lane,
    input  wire  [NC-1:0][3:0]  er_code,
    output logic [NW-1:0]       win_open,
    output logic [NW-1:0][15:0] win_close_in,   // units of 64 cycles, rounded down; all ones: at least so long
    output logic [7:0]          share,
    // settings for all channels, see chan_port; quiet while commands are under way
    output logic [15:0]         cfg_t_prog,
    output logic [15:0]         cfg_t_erase,
    output logic [15:0]         cfg_t_read,
    output logic [7:0]          cfg_open,
    output logic [24:0]         cfg_lo,
    output logic [24:0]         cfg_hi,
    output logic [7:0]          cfg_erases      // pages 0 under way at a time in one channel: more would wait in the base die behind the end of the window
);
`ifndef SYNTHESIS
    logic armed;                                    // assertions count from the first reset on, not on the random values before it
    /* verilator lint_off SYNCASYNCNET */
    initial armed = 1'b0;
    always @(negedge rst_n) armed <= 1'b1;
    /* verilator lint_on SYNCASYNCNET */
`endif
    localparam int DQ_LG = $clog2(DQ);
    // ------------------------------------------------------------ register bus: decoded in one cycle, answered in the next
    logic        s1, s1_we, w_go;
    logic [4:0]  s1_a;
    logic        s1_hole;
    logic [31:0] s1_d;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {s1, s1_we, reg_ready} <= '0;
        else begin
            s1        <= reg_valid && !s1 && !reg_ready;
            s1_we     <= reg_valid && !s1 && !reg_ready && reg_write && reg_strb == '1 && reg_addr[19:7] == '0;
            reg_ready <= s1;
        end
    always_ff @(posedge clk) {s1_hole, s1_a, s1_d} <= {reg_addr[19:7] != '0 || reg_write, reg_addr[6:2], reg_wdata};

    // ------------------------------------------------------------ commands
    logic [75:0]            cmd, field;            // the command that the channels see; the fields as the program writes them
    logic [NC-1:0]          room, refused, waits, go;
    logic [NC-1:0][DQ_LG:0] open_n, wait_n;     // commands whose answer the program has not read; that the DMA has not answered
    logic                   cmd_free;
    logic [NC-1:0]          pop, heard, dn_v, er_v;
    logic [NC-1:0][27:0]    er_q, eh;           // errors: {code, lane, page}, as they come; the one that waits
    logic [NC-1:0]          eh_v, lost;
    assign w_go = s1_we && s1_a == 5'h08;
    assign go   = w_go && cmd_free ? s1_d[NC-1:0] & room : '0;
    assign cp_d = cmd;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {cp_valid, refused, open_n, wait_n, room, waits} <= '0;
            cmd_free <= 1'b0;
        end else begin
            cp_valid <= go | (cp_valid & ~cp_ready);
            cmd_free <= go == '0 && (cp_valid & ~cp_ready) == '0;
            refused  <= (refused & ~(s1_we && s1_a == 5'h09 ? s1_d[NC-1:0] : '0)) | (w_go ? s1_d[NC-1:0] & ~go : '0);
            for (int c = 0; c < NC; c++) begin
                automatic logic [DQ_LG:0] n = open_n[c] + (DQ_LG+1)'(go[c]) - (DQ_LG+1)'(heard[c]);
                open_n[c] <= n;
                room[c]   <= int'(n) < DQ;
                wait_n[c] <= wait_n[c] + (DQ_LG+1)'(go[c]) - (DQ_LG+1)'(dn_v[c]);
                waits[c]  <= wait_n[c] != '0;
            end
        end
    // A command may not change while a channel still has to take it: the fields for the next one wait in `field`, and GO is refused until then.
    always_ff @(posedge clk) begin
        if (w_go && cmd_free) cmd <= field;
        if (s1_we)
            unique case (s1_a)
                5'h05:   {field[67], field[66], field[65], field[64:43], field[42:41]} <= {s1_d[26:24], s1_d[21:0], s1_d[23:22]};
                5'h06:   field[40:16]               <= s1_d[24:0];
                5'h07:   {field[75:68], field[15:0]} <= s1_d[23:0];
                default: ;
            endcase
    end

    // ------------------------------------------------------------ answers: a place for each open command; a pointer walks over the channels
    logic [NC-1:0][11:0]            dn_q;
    logic [NC-1:0]                  dn_some;
    logic [NC-1:0][11:0]            dn_head;
    logic [NC_LG-1:0]               at, at_q;
    logic                           o_v, o_take, h_some;
    logic [11:0]                    h_head;
    logic [NC_LG+11:0]              o_d;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {dn_v, er_v} <= '0;
        else        {dn_v, er_v} <= {dn_valid, er_valid};
    for (genvar c = 0; c < NC; c++) begin : ch
        logic [DQ-1:0][11:0] f;
        logic [DQ_LG-1:0]    w, r;
        logic [DQ_LG:0]      n;
        always_ff @(posedge clk) begin
            dn_q[c] <= {dn_tag[c], dn_err[c]};
            if (dn_v[c]) f[w] <= dn_q[c];
        end
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {w, r, n} <= '0;
            else begin
                w <= w + DQ_LG'(dn_v[c]);
                r <= r + DQ_LG'(pop[c]);
                n <= n + (DQ_LG+1)'(dn_v[c]) - (DQ_LG+1)'(pop[c]);
            end
        assign dn_some[c] = n != '0;
        assign dn_head[c] = f[r];
        assign pop[c]     = h_some && !o_v && at_q == NC_LG'(c);
        assign heard[c]   = o_take && o_d[NC_LG+11:12] == NC_LG'(c);
    end
    // look at one channel per cycle, take what it has in the next one: 32 cycles for a round are short against any program
    assign o_take = s1 && !s1_hole && s1_a == 5'h0B && o_v;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {at, at_q, h_some, o_v} <= '0;
        else begin
            if (!h_some && !o_v) at <= int'(at) == NC - 1 ? '0 : at + 1'b1;
            at_q   <= at;
            h_some <= dn_some[at] && !eh_v[at] && !h_some && !o_v;    // errors go first: who reads err != 0 here finds them in the queue
            o_v    <= (h_some && !o_v) || (o_v && !o_take);
        end
    always_ff @(posedge clk) begin
        h_head <= dn_head[at];
        if (h_some && !o_v) o_d <= {at_q, h_head};
    end

    // ------------------------------------------------------------ errors: one place per channel, then a common queue
    logic [NC_LG-1:0]            et, et_q;
    logic                        t_v, eq_put, eq_pop, eq_v;
    logic [27:0]                 t_d;
    logic [(1 << EQ_LG)-1:0][NC_LG+27:0] eq;
    logic [EQ_LG-1:0]            eq_w, eq_r;
    logic [EQ_LG:0]              eq_n;
    logic [NC_LG+27:0]           eo;
    always_ff @(posedge clk)
        for (int c = 0; c < NC; c++) begin
            er_q[c] <= {er_code[c], er_lane[c], er_page[c]};
            if (er_v[c] && !eh_v[c]) eh[c] <= er_q[c];
        end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {eh_v, lost, et, et_q, t_v} <= '0;
        else begin
            for (int c = 0; c < NC; c++) begin
                eh_v[c] <= (eh_v[c] || er_v[c]) && !(t_v && eq_put && et_q == NC_LG'(c));
                if (er_v[c] && eh_v[c]) lost[c] <= 1'b1;
                else if (s1_we && s1_a == 5'h0E && s1_d[c]) lost[c] <= 1'b0;
            end
            et   <= int'(et) == NC - 1 ? '0 : et + 1'b1;
            et_q <= et;
            t_v  <= eh_v[et] && !(t_v && et_q == et);
        end
    always_ff @(posedge clk) t_d <= eh[et];
    assign eq_put = !eq_n[EQ_LG];
    assign eq_pop = s1 && !s1_hole && s1_a == 5'h0D && eq_v;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {eq_w, eq_r, eq_n, eq_v} <= '0;
        else begin
            eq_w <= eq_w + EQ_LG'(t_v && eq_put);
            eq_r <= eq_r + EQ_LG'(eq_pop);
            eq_n <= eq_n + (EQ_LG+1)'(t_v && eq_put) - (EQ_LG+1)'(eq_pop);
            eq_v <= eq_n != '0 && !eq_pop;
        end
    always_ff @(posedge clk) begin
        if (t_v && eq_put) eq[eq_w] <= {et_q, t_d};
        eo <= eq[eq_r];
    end

    // ------------------------------------------------------------ windows
    logic [NW-1:0][31:0] left;
    logic [NW-1:0]       w_set, shut;
    logic [3+NW-1:0]     irq_en, state;
    for (genvar w = 0; w < NW; w++) begin : win
        logic [31:0] next;
        assign w_set[w] = s1_we && s1_a == 5'h10 + 5'(w);
        assign next     = w_set[w] ? s1_d : left[w] == '0 ? '0 : left[w] - 1'b1;
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) {left[w], win_open[w], win_close_in[w], shut[w]} <= '0;
            else begin
                left[w]         <= next;
                win_open[w]     <= next != '0;
                win_close_in[w] <= next[31:22] != '0 ? '1 : next[21:6];
                shut[w]         <= (win_open[w] && next == '0) || (shut[w] && !(s1_we && s1_a == 5'h03 && s1_d[3+w]) && !w_set[w]);
            end
    end
    assign state = {shut, lost != '0, eq_v, o_v};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {irq, irq_en, share, cfg_lo, cfg_hi} <= '0;             // copies may touch no word of HBM until the program says which
            cfg_t_prog  <= 16'd1266;                                // 75 us, 4,000 cycles of way and one read of the flash
            cfg_t_erase <= 16'd46875;                               // 3 ms
            cfg_t_read  <= '0;
            cfg_open    <= 8'd64;
            cfg_erases  <= 8'd16;
        end else begin
            irq <= (state & irq_en) != '0;
            if (s1_we)
                unique case (s1_a)
                    5'h02:   irq_en      <= s1_d[3+NW-1:0];
                    5'h04:   share       <= s1_d[7:0];
                    5'h14:   cfg_t_prog  <= s1_d[15:0];
                    5'h15:   cfg_t_erase <= s1_d[15:0];
                    5'h16:   cfg_t_read  <= s1_d[15:0];
                    5'h17:   cfg_open    <= s1_d[7:0];
                    5'h18:   cfg_lo      <= s1_d[24:0];
                    5'h19:   cfg_hi      <= s1_d[24:0];
                    5'h1A:   cfg_erases  <= s1_d[7:0];
                    default: ;
                endcase
        end

    // ------------------------------------------------------------ reads
    always_ff @(posedge clk) begin
        reg_rdata <= '0;
        if (s1 && !s1_hole)
            unique case (s1_a)
                5'h00:   reg_rdata <= 32'h444D_4101;
                5'h01:   reg_rdata <= {16'd0, 8'(DQ), 8'(NC)};
                5'h02:   reg_rdata <= 32'(irq_en);
                5'h03:   reg_rdata <= 32'(state);
                5'h04:   reg_rdata <= 32'(share);
                5'h05:   reg_rdata <= {5'd0, field[67:65], field[42:41], field[64:43]};
                5'h06:   reg_rdata <= {7'd0, field[40:16]};
                5'h07:   reg_rdata <= {8'd0, field[75:68], field[15:0]};
                5'h08:   reg_rdata <= cmd_free ? 32'(room) : '0;
                5'h09:   reg_rdata <= 32'(refused);
                5'h0A:   reg_rdata <= 32'(waits);
                5'h0B:   reg_rdata <= o_v ? {1'b1, 10'd0, 5'(o_d[NC_LG+11:12]), 8'(o_d[11:4]), 4'd0, o_d[3:0]} : '0;
                5'h0C:   reg_rdata <= eq_v ? {1'b1, 7'd0, eo[23:0]} : '0;
                5'h0D:   reg_rdata <= eq_v ? {11'd0, 5'(eo[NC_LG+27:28]), 12'd0, eo[27:24]} : '0;
                5'h0E:   reg_rdata <= 32'(lost);
                5'h14:   reg_rdata <= 32'(cfg_t_prog);
                5'h15:   reg_rdata <= 32'(cfg_t_erase);
                5'h16:   reg_rdata <= 32'(cfg_t_read);
                5'h17:   reg_rdata <= 32'(cfg_open);
                5'h18:   reg_rdata <= 32'(cfg_lo);
                5'h19:   reg_rdata <= 32'(cfg_hi);
                5'h1A:   reg_rdata <= 32'(cfg_erases);
                default: for (int w = 0; w < NW; w++) if (s1_a == 5'h10 + 5'(w)) reg_rdata <= left[w];
            endcase
    end

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */           // assertions read the reset
    // Errors go first. An error of the next command may come in the very cycle in which an answer is chosen, so the check looks at that cycle.
    logic was_err;
    always_ff @(posedge clk) was_err <= eh_v[at];
    a_first: assert property (@(posedge clk) disable iff (!rst_n || !armed) h_some |-> !was_err);
    for (genvar c = 0; c < NC; c++) begin : chk
        a_hold:  assert property (@(posedge clk) disable iff (!rst_n || !armed) cp_valid[c] && !cp_ready[c] |=> cp_valid[c] && $stable(cp_d));
        a_asked: assert property (@(posedge clk) disable iff (!rst_n || !armed) dn_v[c] |-> wait_n[c] != '0);                 // an answer without a command
        a_most:  assert property (@(posedge clk) disable iff (!rst_n || !armed) int'(open_n[c]) <= DQ);
    end
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
