// tb_dma_regs: the registers of the copy commands behind their clock crossing, with a stand-in for the DMA of every channel.
//   bus       one access at a time, given by Python (m_go), held until ready like the controller does it; a_half, b_half: half periods of the two clocks in ps
//   channel   takes commands when it likes (p_ready), works at up to four of them at a time in any order, reports errors of pages and then the end; everything goes into logs
`timescale 1ps/1ps
`default_nettype none
module tb_dma_regs #(
    parameter int NC = 32
) ();
`ifdef FAULTS
    initial if (!$value$plusargs("fault=%d", tb_fault::f)) tb_fault::f = 0;     // mutate.py
`endif
    localparam int NW = (NC + 15) / 16, NL = 32768;
    logic a_clk = 1'b0, b_clk = 1'b0, a_rst_n = 1'b0, b_rst_n = 1'b0;
    int   a_half = 1000, b_half = 500;
    always #(a_half) a_clk = ~a_clk;
    initial begin #(137); forever #(b_half) b_clk = ~b_clk; end
    logic [63:0] cyc = '0;
    always @(posedge b_clk) cyc <= cyc + 1;

    // ------------------------------------------------------------ register bus
    logic        m_go = 1'b0, m_done = 1'b0, m_we = 1'b0;
    logic [23:0] m_addr = '0;
    logic [31:0] m_wdata = '0, m_rdata = '0;
    logic [3:0]  m_strb = '1;
    logic        v = 1'b0, rdy, ph_v, ph_rdy, ph_we;
    logic [23:0] ph_a;
    logic [31:0] ph_d, ph_q, rd;
    logic [3:0]  ph_s;
    logic        m_was = 1'b0;
    int          e_bus = 0;
    longint      e_bus_t = 0;                    // when, for the message
    logic        a_armed = 1'b0;                 // a clock edge has seen the reset: before it the registers hold anything
    always @(posedge a_clk) begin
        if (v && rdy) begin v <= 1'b0; m_rdata <= rd; m_done <= !m_done; end
        else if (!v && m_go != m_was && a_rst_n) begin v <= 1'b1; m_was <= m_go; end
        if (!a_rst_n) a_armed <= 1'b1;
        if (a_armed && rdy && !v) begin e_bus++; e_bus_t = $time; end
    end
    reg_cdc u_cdc (.a_clk, .a_rst_n, .a_valid(v), .a_ready(rdy), .a_write(m_we), .a_addr(v ? m_addr : 24'($urandom)), .a_wdata(v ? m_wdata : $urandom), .a_strb(m_strb), .a_rdata(rd),
        .b_clk, .b_rst_n, .b_valid(ph_v), .b_ready(ph_rdy), .b_write(ph_we), .b_addr(ph_a), .b_wdata(ph_d), .b_strb(ph_s), .b_rdata(ph_q));

    // ------------------------------------------------------------ the block
    logic                irq;
    logic [NC-1:0]       cp_valid, cp_ready = '0, dn_valid = '0, er_valid = '0;
    logic [75:0]         cp_d;
    logic [NC-1:0][7:0]  dn_tag;
    logic [NC-1:0][3:0]  dn_err, er_code;
    logic [NC-1:0][21:0] er_page;
    logic [NC-1:0][1:0]  er_lane;
    logic [NW-1:0]       win_open;
    logic [NW-1:0][15:0] win_close_in;
    logic [7:0]          share, cfg_open, cfg_erases;
    logic [15:0]         cfg_t_prog, cfg_t_erase, cfg_t_read;
    logic [24:0]         cfg_lo, cfg_hi;
    dma_regs #(.NC(NC)) dut (.clk(b_clk), .rst_n(b_rst_n), .reg_valid(ph_v), .reg_ready(ph_rdy), .reg_write(ph_we), .reg_addr(ph_a[19:0]), .reg_wdata(ph_d), .reg_strb(ph_s), .reg_rdata(ph_q), .irq,
        .cp_valid, .cp_ready, .cp_d, .dn_valid, .dn_tag, .dn_err, .er_valid, .er_page, .er_lane, .er_code, .win_open, .win_close_in, .share,
        .cfg_t_prog, .cfg_t_erase, .cfg_t_read, .cfg_open, .cfg_lo, .cfg_hi, .cfg_erases);

    // ------------------------------------------------------------ channels
    int          p_ready = 200, t_lo = 5, t_hi = 300, p_err = 40, burst = 3;       // chance of ready (of 256), time of a command, chance of a page with an error (of 256), at most so many
    logic        stop = 1'b0;                                                   // nobody answers
    logic [87:0] cp_log [0:NL-1];                                               // {channel 8, cp_d 76}
    logic [19:0] dn_log [0:NL-1];                                               // {channel 8, tag, err}
    logic [35:0] er_log [0:NL-1];                                               // {channel 8, code, lane, page}
    logic [31:0] cp_n = '0, dn_n = '0, er_n = '0;
    int          e_hold = 0;
    typedef struct {logic [75:0] d; logic [63:0] t; int bad;} job_t;
    job_t        q [NC][$];
    logic [NC-1:0] was = '0;
    logic [75:0]   was_d;
    always @(posedge b_clk) begin
        automatic int cn = 0, dn = 0, en = 0;
        cp_ready <= '0;
        dn_valid <= '0;
        er_valid <= '0;
        for (int c = 0; c < NC; c++) begin
            cp_ready[c] <= $urandom_range(255) < p_ready;
            dn_tag[c]   <= 8'($urandom);
            dn_err[c]   <= 4'($urandom);
            er_page[c]  <= 22'($urandom);
            er_lane[c]  <= 2'($urandom);
            er_code[c]  <= 4'($urandom);
        end
        if (!b_rst_n) begin
            for (int c = 0; c < NC; c++) q[c].delete();
            was <= '0;
        end else begin
            for (int c = 0; c < NC; c++) begin
                if (was[c] && !(cp_valid[c] && cp_d == was_d)) e_hold++;
                if (cp_valid[c] && cp_ready[c]) begin
                    automatic job_t j;
                    j.d = cp_d; j.t = cyc + 64'($urandom_range(t_hi, t_lo)); j.bad = 0;
                    q[c].push_back(j);
                    cp_log[(cp_n + cn) % NL] <= {8'(c), 4'd0, cp_d};
                    cn++;
                end else if (!stop && q[c].size() != 0) begin
                    automatic int k = $urandom_range(q[c].size() - 1);
                    if (q[c][k].t <= cyc) begin
                        if (q[c][k].bad < burst && $urandom_range(255) < p_err) begin
                            automatic logic [27:0] e = {4'($urandom_range(15, 1)), 24'($urandom)};
                            q[c][k].bad++;
                            er_valid[c] <= 1'b1;
                            {er_code[c], er_lane[c], er_page[c]} <= e;
                            er_log[(er_n + en) % NL] <= {8'(c), e};
                            en++;
                        end else begin
                            automatic logic [3:0] x = q[c][k].bad != 0 ? 4'd1 : $urandom_range(15) == 0 ? 4'd2 : 4'd0;
                            dn_valid[c] <= 1'b1;
                            {dn_tag[c], dn_err[c]} <= {q[c][k].d[75:68], x};
                            dn_log[(dn_n + dn) % NL] <= {8'(c), q[c][k].d[75:68], x};
                            dn++;
                            q[c].delete(k);
                        end
                    end
                end
            end
            was <= cp_valid & ~cp_ready;
        end
        was_d <= cp_d;
        cp_n  <= cp_n + cn;
        dn_n  <= dn_n + dn;
        er_n  <= er_n + en;
    end

    // ------------------------------------------------------------ windows: how long they are open, and what they promise
    logic [63:0] op_t [0:NW-1], cl_t [0:NW-1];          // cycle in which the window opened last, and shut last
    int          e_win = 0;
    logic [NW-1:0]       wo = '0;
    logic [NW-1:0][15:0] wc = '0;
    logic [31:0]         ge = '0;                       // edges of the interrupt
    logic                iw = 1'b0;
    logic                armed = 1'b0;                  // the registers have seen a reset: before it they hold anything
    always @(posedge b_clk) begin
        if (!b_rst_n) armed <= 1'b1;
        for (int w = 0; w < NW; w++) begin
            if (win_open[w] && !wo[w]) op_t[w] <= cyc;
            if (!win_open[w] && wo[w]) cl_t[w] <= cyc;
            if (armed && !win_open[w] && win_close_in[w] != '0) e_win++;
        end
        wo <= win_open;
        wc <= win_close_in;
        iw <= irq;
        if (irq && !iw) ge <= ge + 1;
    end
endmodule
`default_nettype wire
