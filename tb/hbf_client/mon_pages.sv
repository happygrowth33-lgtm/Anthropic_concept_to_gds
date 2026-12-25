// mon_pages: watches the four AXI ports of the weight reader from outside. One line per page goes to the file +pages=:
//   request  end  port  page  questions  worst
// request: cycle in which its first AR was taken; end: its last beat of the answer that was good; questions: how often it
// was asked for; worst: the last status that was not good (0 none, 6 read again, 2, 9, 10 not now, else lost).
// It also checks what the reader promises: at most two pages per plane at a time, one ID for one page.
`default_nettype none
module mon_pages #(
    parameter int PL_LG = 7
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 flush,
    input  wire  [3:0]          ar_valid, ar_ready,
    input  wire  [3:0][13:0]    ar_id,
    input  wire  [3:0][35:0]    ar_addr,
    input  wire  [3:0][7:0]     ar_len,
    input  wire  [3:0][8:0]     ar_user,
    input  wire  [3:0]          r_valid, r_ready,
    input  wire  [3:0][13:0]    r_id,
    input  wire  [3:0][8:0]     r_user,
    output logic [31:0]         n_cmd, n_page, n_beat,          // commands, good pages, beats
    output logic [31:0]         n_again, n_later, n_advice, n_lost,  // answers with 0x6; 0x2, 0x9, 0xA; pages with 0x5; the rest
    output logic [31:0]         now, t_first, t_last,           // cycles since the reset, of the first and the last beat
    output logic [15:0]         open, open_max,                 // commands under way
    output logic [47:0]         open_sum                        // summed over all cycles from the first beat to the last
);
    typedef struct {
        bit          busy, again;               // a command is under way; the page was asked for before and did not come
        int          t, tries, beats;
        logic [22:0] page;
        logic [3:0]  worst;                     // of this answer
        logic [3:0]  last;                      // of earlier ones
        bit          advice;
    } slot_t;
    slot_t       s [4][64];
    int          load [1 << PL_LG];             // pages under way per plane
    int          fd, n_open, c_cmd, c_page, c_beat, c_again, c_later, c_advice, c_lost;
    longint      sum;
    bit          flush_q;
    string       fn;
    initial begin
        if (!$value$plusargs("pages=%s", fn)) fn = "pages.log";
        fd = $fopen(fn, "w");
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            for (int p = 0; p < 4; p++) for (int i = 0; i < 64; i++) begin s[p][i].busy = 0; s[p][i].again = 0; end
            for (int i = 0; i < 1 << PL_LG; i++) load[i] = 0;
            {n_cmd, n_page, n_beat, n_again, n_later, n_advice, n_lost, now, t_first, t_last, open, open_max, open_sum} <= '0;
            {n_open, c_cmd, c_page, c_beat, c_again, c_later, c_advice, c_lost} = '0;
            sum = 0;
        end else begin
            now     <= now + 1;
            flush_q <= flush;
            if (flush && !flush_q) $fflush(fd);
            for (int p = 0; p < 4; p++) begin
                automatic int g = int'(r_id[p][11:6]);
                if (r_valid[p] && r_ready[p]) begin
                    c_beat++;
                    if (t_first == 0) t_first <= now;
                    t_last <= now;
                    assert (s[p][g].busy) else $error("mon_pages: data that nobody has asked for");
                    s[p][g].beats++;
                    if (!(r_user[p][5:2] inside {4'h0, 4'h5})) s[p][g].worst = r_user[p][5:2];
                    if (r_user[p][5:2] == 4'h5) s[p][g].advice = 1;
                    if (s[p][g].beats == 64) begin
                        s[p][g].busy = 0;
                        n_open--;
                        load[int'(s[p][g].page[PL_LG-1:0])]--;
                        if (s[p][g].worst == 4'h0) begin
                            $fwrite(fd, "%0d %0d %0d %0d %0d %0d\n", s[p][g].t, now, p, s[p][g].page, s[p][g].tries, s[p][g].last);
                            s[p][g].again = 0;
                            c_page++;
                            if (s[p][g].advice) c_advice++;
                        end else begin
                            s[p][g].last  = s[p][g].worst;
                            s[p][g].again = s[p][g].worst inside {4'h2, 4'h6, 4'h9, 4'hA};
                            if (s[p][g].worst == 4'h6) c_again++;
                            else if (s[p][g].again)    c_later++;
                            else begin
                                c_lost++;
                                $fwrite(fd, "%0d %0d %0d %0d %0d %0d\n", s[p][g].t, now, p, s[p][g].page, s[p][g].tries, s[p][g].last);
                            end
                        end
                    end
                end
            end
            for (int p = 0; p < 4; p++)
                if (ar_valid[p] && ar_ready[p]) begin
                    automatic int g = int'(ar_id[p][11:6]);
                    automatic logic [22:0] page = ar_addr[p][34:12];
                    assert (ar_id[p][13:12] == 2'(p) && ar_id[p][5:0] == '0 && ar_len[p] == 8'd63 && ar_user[p][1:0] == '0 && ar_addr[p][11:0] == '0)
                        else $error("mon_pages: not a command of the weight reader");
                    assert (!s[p][g].busy) else $error("mon_pages: an ID is used twice");
                    if (s[p][g].again && s[p][g].page == page) s[p][g].tries++;
                    else begin
                        s[p][g].tries = 1; s[p][g].last = '0; s[p][g].t = int'(now); s[p][g].page = page;
                    end
                    s[p][g].busy = 1; s[p][g].beats = 0; s[p][g].worst = '0; s[p][g].advice = 0;
                    c_cmd++;
                    n_open++;
                    load[int'(page[PL_LG-1:0])]++;
                    assert (load[int'(page[PL_LG-1:0])] <= 2) else $error("mon_pages: more than two pages of a plane");
                end
            {n_cmd, n_page, n_beat, n_again, n_later, n_advice, n_lost} <= {c_cmd, c_page, c_beat, c_again, c_later, c_advice, c_lost};
            open <= 16'(n_open);
            if (n_open > int'(open_max)) open_max <= 16'(n_open);
            if (t_first != 0) sum += longint'(n_open);
            if (r_valid != '0) open_sum <= 48'(sum);
        end
    final $fclose(fd);
endmodule
`default_nettype wire
