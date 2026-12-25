// hbf_rd_lane alone against a die that refuses pages or answers the beats of a page differently. The bench judges
// every page by the rule in the header of hbf_rd_lane.sv, written here a second time, and ends with ok or FAIL.
//   +mode=0  every read is answered with 0x2 for ever (flash stopped, EN = 0): all pages are given up after one wait
//   +mode=1  the same until +back=<ns>; then the lane gets a new command, and the die delivers every page
//            but the first one, which is refused for another +late=<ns> (a page that is being written): nothing is lost
//   +mode=2  twelve pages with mixed answers, see plan_of; +first=<p> +pages=1 takes one of them alone and checks
//            that the lane waits before it asks again for a page that was refused, and does not wait for a retry
//   +mode=3  random answers for every beat of +pages=<n> pages
//   +mode=4  two pages that would never end: page 0 gets "retry" and "not now" in turns, page 1 one beat of the first
//            and 63 of the second kind each time. Both are given up after one wait, like any other
//   +mode=5  every page is good: how many beats per cycle
// +burst=0 asks with 64 single reads per page. +mix=1: beats of different pages come back mixed, single reads in any order.
`timescale 1ns/1ps
`default_nettype none
module tb_lane;
    parameter int BANK_LG = 4, SLOT_LG = 6, LATER_LG = 9, ROUNDS_LG = 4;
    localparam int NP = 4096;                       // page numbers stay below
    logic clk = 1'b0, rst_n = 1'b0;
    always #0.5 clk = ~clk;
    int mode = 0, back = 200000, late = 2000, pages = 12, first = 0, burst = 1, mix = 0, stall_pm = 0, wstall_pm = 0, lat = 500, quiet = 0;
    longint now;
    logic cmd_valid, cmd_ready, ar_valid, ar_ready, r_valid, r_ready, buf_we, buf_re, w_valid, w_ready, ev_fatal, ev_refresh;
    logic [21:0] cmd_page, ev_page;
    logic [15:0] cmd_groups;
    logic [13:0] ar_id, r_id;
    logic [35:0] ar_addr;
    logic [7:0]  ar_len;
    logic [8:0]  ar_user, r_user;
    logic [511:0] r_data, buf_wdata, buf_rdata, w_data;
    logic [SLOT_LG+5:0] buf_waddr, buf_raddr;
    logic [3:0] ev_code;
    hbf_rd_lane #(.BANK_LG(BANK_LG), .SLOT_LG(SLOT_LG), .LATER_LG(LATER_LG), .ROUNDS_LG(ROUNDS_LG)) dut (
        .clk, .rst_n, .lane_id(2'd0), .cfg_burst(burst != 0),
        .cmd_valid, .cmd_ready, .cmd_page, .cmd_groups, .cmd_grp_pages((SLOT_LG+1)'(1)), .cmd_replay(8'd1),
        .ar_valid, .ar_ready, .ar_id, .ar_addr, .ar_len, .ar_user, .r_valid, .r_ready, .r_id, .r_data, .r_user,
        .buf_we, .buf_waddr, .buf_wdata, .buf_re, .buf_raddr, .buf_rdata, .w_valid, .w_ready, .w_data,
        .ev_fatal, .ev_refresh, .ev_code, .ev_page);
    ram_1r1w #(.AW(SLOT_LG+6), .DW(512)) u_buf (.clk, .we(buf_we), .waddr(buf_waddr), .wdata(buf_wdata),
        .re(buf_re), .raddr(buf_raddr), .rdata(buf_rdata));

    initial begin
        void'($value$plusargs("mode=%d", mode));
        void'($value$plusargs("back=%d", back));
        void'($value$plusargs("late=%d", late));
        void'($value$plusargs("pages=%d", pages));
        void'($value$plusargs("first=%d", first));
        void'($value$plusargs("burst=%d", burst));
        void'($value$plusargs("mix=%d", mix));
        void'($value$plusargs("stall_pm=%d", stall_pm));
        void'($value$plusargs("wstall_pm=%d", wstall_pm));
        void'($value$plusargs("lat=%d", lat));
        void'($value$plusargs("quiet=%d", quiet));
        if (mode == 4) pages = 2;
        cmd_valid = 0; cmd_page = 22'(first); cmd_groups = 16'(pages);
        repeat (4) @(posedge clk);
        rst_n <= 1'b1;
        @(posedge clk);
        cmd_valid <= 1'b1;
        do @(posedge clk); while (!cmd_ready);
        cmd_valid <= 1'b0;
        if (mode == 1) begin
            while (now < longint'(back)) @(posedge clk);
            $display("%0d ns: the flash delivers again, new command; page 1000 is refused for %0d ns more", now, late);
            cmd_page <= 22'd1000; cmd_valid <= 1'b1;
            do @(posedge clk); while (!cmd_ready);
            cmd_valid <= 1'b0;
        end
    end

    // ---------------------------------------------------------------- answers of the die, one status per beat
    typedef logic [3:0]       code_t;
    typedef logic [63:0][3:0] plan_t;
    localparam code_t OFF = 4'h2, UECC = 4'h4, CECC = 4'h5, RETRY = 4'h6, DEAD = 4'h8, BLOCKED = 4'h9, PENDING = 4'hA;
    localparam logic [15:0] LATER = 16'h0604, GOOD = 16'h0021;      // codes "not now"; codes with valid data
    localparam code_t NOT_NOW [3] = '{OFF, BLOCKED, PENDING};
    localparam code_t LOST [10] = '{4'h1, 4'h3, 4'h4, 4'h7, 4'h8, 4'hB, 4'hC, 4'hD, 4'hE, 4'hF};

    // page p is asked for the k-th time (from 1 on), with this retry stage
    function automatic plan_t plan_of(input int p, input int k, input logic [2:0] stage);
        plan_t c;
        c = '0;
        case (mode)
            0: c = {64{OFF}};
            1: if (now < longint'(back) || (p == 1000 && now < asked[p] + longint'(late))) c = {64{OFF}};
            2: case (p)
                1:  begin c[0] = CECC; c[1] = UECC; end                                 // finding 4.3 of pull request 1
                2:  begin c[0] = CECC; c[1] = DEAD; end
                3:  begin c[0] = UECC; c[63] = CECC; end
                4:  if (k <= 3) begin c = {64{BLOCKED}}; c[0] = RETRY; end              // finding 4.4, three times,
                    else if (stage == 0) c = {64{RETRY}};                               // then it needs the next read level
                5:  if (k == 1) begin c = {64{RETRY}}; c[63] = PENDING; end
                6:  if (k == 1) begin c = {64{OFF}}; c[0] = CECC; end                   // no refresh before the page is good
                7:  if (stage < 2) begin c = {64{RETRY}}; c[0] = CECC; end else c[63] = CECC;
                8:  begin c = {64{RETRY}}; c[0] = BLOCKED; c[1] = UECC; c[2] = BLOCKED; end
                9:  c[17] = CECC;
                10: c = {64{RETRY}};                                                    // eight times, then it is lost
                11: if (k <= 8) c = {64{k % 2 != 0 ? BLOCKED : RETRY}};
                default: ;
            endcase
            3: begin
                if (k <= 12 && $urandom_range(9) < 3)               put(c, CECC);
                if (k <= 12 && $urandom_range(9) < 3 && stage != 7) put(c, RETRY);
                if (k <= 12 && $urandom_range(9) < 3)               put(c, NOT_NOW[$urandom_range(2)]);
                if ($urandom_range(19) == 0)                        put(c, LOST[$urandom_range(9)]);
            end
            4: if (p == 0) c = {64{k % 2 != 0 ? RETRY : OFF}};
               else begin c = {64{BLOCKED}}; c[0] = RETRY; end
            default: ;
        endcase
        return c;
    endfunction
    function automatic void put(ref plan_t c, input code_t x);      // on one beat, on a few, on every second or on all of them
        case ($urandom_range(3))
            0: c[$urandom_range(63)] = x;
            1: repeat (5) c[$urandom_range(63)] = x;
            2: for (int i = $urandom_range(1); i < 64; i += 2) c[i] = x;
            default: c = {64{x}};
        endcase
    endfunction

    // ---------------------------------------------------------------- the rule: worst answer first
    typedef enum int {NEW, IS_GOOD, IS_LOST, WAITS, REPEATS} verdict_t;
    typedef struct { int page; bit lost; logic [15:0] codes; } event_t;
    verdict_t    is_now [NP];
    longint      asked [NP], ended [NP];            // first question; last beat of the last answer
    int          tries [NP], beats_in [NP], repeats [NP];
    logic [15:0] seen [NP], refused [NP];           // codes in this answer; codes "not now" in the last one that had any
    logic [2:0]  stage_due [NP];
    plan_t       plan [NP];
    event_t      due [$];                           // events that have to come, in this order
    int          errors, asks, lost, given_up;
    longint      t_first, t_last;                   // pages given up
    function automatic string outcome(input logic is_lost, input logic refresh);
        outcome = "";
        if (is_lost) outcome = " lost,";
        if (refresh) outcome = {outcome, " to be refreshed,"};
    endfunction
    function automatic void wrong(input string what, input int p);
        errors = errors + 1;
        if (errors <= 10) $display("%0d ns: WRONG, page %0d: %s", now, p, what);
    endfunction
    function automatic void answered(input int p, input code_t c, input logic [2:0] info);
        seen[p][c]  = 1'b1;
        beats_in[p] = beats_in[p] + 1;
        if (c == RETRY) stage_due[p] = info;
        if (beats_in[p] == 64) begin
            logic [15:0] bad;
            bad = seen[p] & ~GOOD & ~LATER & ~(16'd1 << RETRY);
            if (bad == '0 && (seen[p] & LATER) == '0 && seen[p][RETRY]) begin
                repeats[p] = repeats[p] + 1;
                if (repeats[p] == 8) bad = 16'd1 << UECC;
            end else repeats[p] = 0;
            if (bad != '0)                            is_now[p] = IS_LOST;
            else if ((seen[p] & LATER) != '0)         is_now[p] = WAITS;
            else if (seen[p][RETRY])                  is_now[p] = REPEATS;
            else                                      is_now[p] = IS_GOOD;
            if (is_now[p] == IS_LOST)                 due.push_back('{p, 1'b1, bad});
            if (is_now[p] == IS_GOOD && seen[p][CECC]) due.push_back('{p, 1'b0, 16'd1 << CECC});
            if (is_now[p] != REPEATS)                 stage_due[p] = '0;
            if (is_now[p] == WAITS)                   refused[p] = seen[p] & LATER;
            beats_in[p] = 0;
            seen[p]     = '0;
            ended[p]    = now;
        end
    endfunction

    // ---------------------------------------------------------------- the die: `lat` ns, then one beat per cycle
    typedef struct { longint t; logic [13:0] id; int page, beat, n; } req_t;
    req_t        rq [$];
    always_ff @(posedge clk)
        if (!rst_n) begin
            now <= 0; r_valid <= 1'b0; ar_ready <= 1'b0; w_ready <= 1'b0; asks = 0;
            for (int p = 0; p < NP; p++) begin
                is_now[p] = NEW; tries[p] = 0; beats_in[p] = 0; repeats[p] = 0; seen[p] = '0; stage_due[p] = '0;
            end
        end else begin
            now      <= now + 1;
            ar_ready <= $urandom_range(999) >= 32'(stall_pm);
            w_ready  <= $urandom_range(999) >= 32'(wstall_pm);
            if (ar_valid && ar_ready) begin
                automatic int p = int'(ar_addr[35:14]), b = int'(ar_addr[11:6]);
                asks = asks + 1;
                if (b == 0) begin
                    automatic longint gap = now - ended[p];
                    tries[p] = tries[p] + 1;
                    if (tries[p] == 1) asked[p] = now;
                    if (is_now[p] inside {IS_GOOD, IS_LOST}) wrong("asked again after its end", p);
                    if (ar_user[8:6] != stage_due[p]) wrong($sformatf("asked with stage %0d instead of %0d", ar_user[8:6], stage_due[p]), p);
                    if (mode == 2 && pages == 1) begin
                        if (is_now[p] == WAITS && gap < longint'(2) ** LATER_LG) wrong($sformatf("asked again %0d ns after it was refused", gap), p);
                        if (is_now[p] == REPEATS && gap > 10) wrong($sformatf("the retry came only after %0d ns", gap), p);
                        if (quiet == 0) $display("%0d ns: page %0d, question %0d, stage %0d", now, p, tries[p], ar_user[8:6]);
                    end
                    plan[p] = plan_of(p, tries[p], ar_user[8:6]);
                end
                rq.push_back('{now + longint'(lat), ar_id, p, b, burst != 0 ? 64 : 1});
            end
            r_valid <= 1'b0;
            begin
                automatic int n = 0, x;
                while (n < rq.size() && n < (mix == 0 ? 1 : burst != 0 ? 4 : 64) && rq[n].t <= now) n++;
                if (n != 0) begin
                    automatic req_t  q;
                    automatic code_t c;
                    automatic logic [2:0] info;
                    x    = n == 1 ? 0 : $urandom_range(n - 1);
                    q    = rq[x];
                    c    = plan[q.page][q.beat];
                    info = c == RETRY ? (ar_stage(q.page) == 7 ? 3'd7 : ar_stage(q.page) + 3'd1) : 3'($urandom_range(7));
                    r_valid <= 1'b1;
                    r_id    <= q.id;
                    r_user  <= {info, c, 2'b00};
                    r_data  <= 512'({16'(tries[q.page]), 22'(q.page), 6'(q.beat)});
                    if (q.n == 1) rq.delete(x);
                    else begin
                        q.n    = q.n - 1;
                        q.beat = q.beat + 1;
                        rq[x]  = q;
                    end
                    answered(q.page, c, info);
                end
            end
        end
    logic [2:0] stage_at [NP];                      // stage of the question that is being answered
    always_ff @(posedge clk) if (rst_n && ar_valid && ar_ready && ar_addr[11:6] == '0) stage_at[int'(ar_addr[35:14])] = ar_user[8:6];
    function automatic logic [2:0] ar_stage(input int p);
        return stage_at[p];
    endfunction

    // ---------------------------------------------------------------- what comes out
    longint beats, last, begun;
    int     total, over;
    string  verdict = "FAIL";
    initial begin beats = 0; last = 0; begun = 0; errors = 0; lost = 0; given_up = 0; t_first = 0; t_last = 0; over = 0; end
    always_ff @(posedge clk)
        if (rst_n) begin
            total = 64 * pages * (mode == 1 ? 2 : 1);
            if (ev_fatal || ev_refresh) begin
                automatic int p = int'(ev_page);
                if (quiet == 0 && mode != 3) $display("%0d ns: page %0d,%s status 0x%0h", now, p, outcome(ev_fatal, ev_refresh), ev_code);
                if (ev_fatal) lost = lost + 1;
                if (due.size() != 0 && due[0].page == p) begin
                    automatic event_t e = due.pop_front();
                    if (ev_fatal != e.lost || ev_refresh != !e.lost || !e.codes[ev_code])
                        wrong($sformatf("reported as%s status 0x%0h, expected%s one of the codes %b",
                                        outcome(ev_fatal, ev_refresh), ev_code, outcome(e.lost, !e.lost), e.codes), p);
                    if (ev_fatal) is_now[p] = IS_LOST;
                end else if (mode inside {0, 1, 4} && ev_fatal && !ev_refresh && is_now[p] == WAITS && refused[p][ev_code]) begin
                    is_now[p] = IS_LOST;
                    given_up  = given_up + 1;
                    if (given_up == 1) t_first = now;
                    t_last = now;
                end else wrong($sformatf("reported as%s status 0x%0h without a reason", outcome(ev_fatal, ev_refresh), ev_code), p);
            end
            if (w_valid && w_ready) begin
                automatic int i = int'(beats / 64), p = i < pages ? first + i : 1000 + i - pages;
                if (beats == 0) begun = now;
                if (is_now[p] == IS_GOOD) begin
                    if (w_data != 512'({16'(tries[p]), 22'(p), 6'(beats % 64)}))
                        wrong($sformatf("beat %0d holds other data", beats % 64), p);
                end else if (is_now[p] != IS_LOST) wrong("delivered before its end", p);
                beats = beats + 1;
                last  = now;
            end
            over = now > longint'(2000000) || (beats == longint'(total) && now > last + 100) ? over + 1 : 0;
            if (over == 1) begin
                if (beats != longint'(total)) wrong("the stream does not end", first);
                if (due.size() != 0) wrong("an event is missing", due[0].page);
                case (mode)
                    0: if (given_up != pages) wrong("not all pages were given up", first);
                       else if (t_last - t_first > longint'(64 * (pages + 4) + lat + (1 << LATER_LG)))    // one round, one page after the other
                           wrong($sformatf("the first page is given up at %0d ns, the last one only at %0d ns", t_first, t_last), first);
                    1: if (given_up != pages) wrong($sformatf("%0d pages given up instead of %0d", given_up, pages), 1000);
                    4: if (given_up != pages) wrong($sformatf("%0d pages given up instead of %0d", given_up, pages), first);
                    default: ;
                endcase
                if (errors == 0) verdict = "ok";
                $display("RESULT mode %0d: %s, %0d of %0d beats, %0d pages lost, last beat at %0d ns, %0d questions, %0.3f beats per cycle, %0d errors",
                         mode, verdict, beats, total, lost, last, asks, real'(beats) / real'(last - begun + 1), errors);
                $finish;
            end
        end
endmodule
`default_nettype wire
