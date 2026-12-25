// host_model: the NPU's end of the link as a model, in place of hbf_link_host (same name and ports).
//
// Written from the AXI-over-UCIe specification (0.7: geometry of the flit, messages, credit codes, activation), not from
// the open core. It compiles in seconds instead of an hour, and it packs what the open core never would: messages of all
// kinds in random order (cfg_shuffle of tb_link), with random holes between them (cfg_holes, per 1000), credits given back
// in CrdtGrant messages at any place of a flit (cfg_grants), empty flits in between (cfg_nops). It announces cfg_profile for
// port 2 and sends one message that has no business at a base die when cfg_wrong names its kind. It has no registers: csr reads
// give 0. Never sent otherwise, because hbf_link_dev does not take it: a second CrdtGrant before the first is complete in the next flit,
// that is two in one flit (cfg_wrong 6), or one across the end of a flit and one more in the next (7).
`default_nettype none
module hbf_link_host #(
    parameter int PORTS = 4,
    parameter int RX_R  = 960,
    parameter int RX_B  = 44,
    parameter int CREDIT_GAP = 0
) (
    input  wire                      clk,
    input  wire                      rst_n,

    input  wire  [PORTS-1:0]         ar_valid,
    output logic [PORTS-1:0]         ar_ready,
    input  wire  [PORTS-1:0][13:0]   ar_id,
    input  wire  [PORTS-1:0][35:0]   ar_addr,
    input  wire  [PORTS-1:0][7:0]    ar_len,
    input  wire  [PORTS-1:0][8:0]    ar_user,
    output logic [PORTS-1:0]         r_valid,
    input  wire  [PORTS-1:0]         r_ready,
    output logic [PORTS-1:0][13:0]   r_id,
    output logic [PORTS-1:0][511:0]  r_data,
    output logic [PORTS-1:0][2:0]    r_resp,
    output logic [PORTS-1:0]         r_last,
    output logic [PORTS-1:0][8:0]    r_user,
    input  wire  [PORTS-1:0]         aw_valid,
    output logic [PORTS-1:0]         aw_ready,
    input  wire  [PORTS-1:0][13:0]   aw_id,
    input  wire  [PORTS-1:0][35:0]   aw_addr,
    input  wire  [PORTS-1:0][7:0]    aw_len,
    input  wire  [PORTS-1:0][8:0]    aw_user,
    input  wire  [PORTS-1:0]         w_valid,
    output logic [PORTS-1:0]         w_ready,
    input  wire  [PORTS-1:0][511:0]  w_data,
    input  wire  [PORTS-1:0]         w_last,
    output logic [PORTS-1:0]         b_valid,
    input  wire  [PORTS-1:0]         b_ready,
    output logic [PORTS-1:0][13:0]   b_id,
    output logic [PORTS-1:0][2:0]    b_resp,
    output logic [PORTS-1:0][8:0]    b_user,

    input  wire                      pl_valid,
    input  wire  [2047:0]            pl_data,
    input  wire                      pl_flit_cancel,
    input  wire                      pl_trdy,
    input  wire                      pl_stallreq,
    input  wire  [3:0]               pl_state_sts,
    input  wire                      pl_inband_pres,
    input  wire                      pl_clk_req,
    input  wire                      pl_wake_ack,
    input  wire                      pl_rx_active_req,
    output logic                     lp_valid,
    output logic                     lp_irdy,
    output logic [2047:0]            lp_data,
    output logic                     lp_stallack,
    output logic [3:0]               lp_state_req,
    output logic                     lp_wake_req,
    output logic                     lp_clk_ack,
    output logic                     lp_rx_active_sts,
    output logic                     lp_linkerror,

    output logic                     link_ready,
    output logic                     link_down,
    output logic                     link_error,
    input  wire                      csr_valid,
    output logic                     csr_ready,
    input  wire                      csr_write,
    input  wire  [15:0]              csr_addr,
    input  wire  [31:0]              csr_wdata,
    output logic [31:0]              csr_rdata
);
    typedef logic [39:0] gran_t;                // byte 0 in the low bits
    typedef gran_t       msg_t [$];
    localparam int KINDS = 5;                   // of credits: write requests, read requests, write data, read data, write responses
    function automatic bit chance(input logic [9:0] pm);
        return pm != 0 && $urandom_range(999) < 32'(pm);
    endfunction
    function automatic int worth(input int code);
        return code == 0 ? 0 : code == 1 ? 1 : 1 << code;
    endfunction
    function automatic int code_for(input int n, input int most);   // largest code that is not more than n
        code_for = 0;
        for (int c = 1; c <= most; c++) if (worth(c) <= n) code_for = c;
    endfunction

    // ------------------------------------------------------------------ state
    logic [66:0]   q_ar [4][$], q_aw [4][$];
    logic [511:0]  q_w [4][$];
    logic [538:0]  q_r [4][$];
    logic [25:0]   q_b [4][$];
    int            have [4][KINDS];             // credits for what we send
    int            owe [4][KINDS];              // places that are free here and not yet announced
    msg_t          cur;                         // rest of the message that is being sent
    msg_t          part;                        // what has arrived of a message
    int            part_n;                      // its granules
    bit            was_up;                      // the link has been Active
    bit            req_sent, ack_sent, ack_due, req_seen, ack_seen, granted, other;
    logic          fv, run;
    logic [2047:0] f;
    logic          sv;                          // flit on offer
    logic          stall_q;

    task automatic arrived(input msg_t m);
        automatic logic [69:0][7:0] b = '0;
        automatic int p;
        for (int i = 0; i < m.size(); i++) b[5*i +: 5] = m[i];
        p = int'(b[0][3:2]);
        case (b[0][7:4])
            4'd0: if (b[0][3:1] == 3'b010) begin
                case ({b[0][0], b[1][7:5]})
                    4'd0: begin
                        req_seen = 1; ack_due = 1;
                        for (int i = 0; i < 4; i++) if ({b[5*i+1][1:0], b[5*i+2], b[5*i+3], b[5*i+4]} != 0) other = 1;
                    end
                    4'd1: ack_seen = 1;
                    default: $error("activation message");
                endcase
            end else begin                      // CrdtGrant
                automatic logic [79:0] v;
                automatic int at = 80 - 7;
                if (!ack_seen) $error("credits before the ActivateAck");
                for (int i = 0; i < 10; i++) v[8*(9-i) +: 8] = b[i];
                for (int k = 0; k < KINDS; k++)
                    for (int q = 0; q < 4; q++) begin
                        automatic int w = k == 4 ? 2 : 3;
                        at -= w;
                        have[q][k] += worth(int'((v >> at) & 80'((1 << w) - 1)));
                    end
            end
            4'd4: begin
                automatic logic [511:0] d;
                for (int i = 0; i < 64; i++) d[8*(63-i) +: 8] = b[5+i];
                q_r[p].push_back({b[1][4:1], b[3], b[4][7:6], d, b[1][5], b[4][5:4], b[4][3], b[1][0], b[2]});
                if (q_r[p].size() * 14 > RX_R) $error("read data without credit");
            end
            4'd5: begin
                q_b[p].push_back({b[1][4:1], b[3], b[4][7:6], b[1][5], b[4][5:4], b[1][0], b[2]});
                if (q_b[p].size() > RX_B) $error("response without credit");
            end
            default: $error("message of type %0d at the NPU", b[0][7:4]);
        endcase
    endtask

    function automatic int length(input gran_t g);
        case (g[7:4])
            4'd0: return g[3:1] == 3'b100 ? 2 : {g[0], g[15:13]} == 0 ? 4 : 1;
            4'd1, 4'd2: return 3;
            4'd3: return g[1:0] == 0 ? 8 : g[1:0] == 1 ? 15 : 30;
            4'd4: return g[1:0] == 0 ? 8 : g[1:0] == 1 ? 14 : 27;
            4'd5: return 1;
            4'd6: return g[1:0] == 0 ? 7 : g[1:0] == 1 ? 14 : 27;
            default: return 1;
        endcase
    endfunction

    task automatic take(input logic [2047:0] x);
        if (x[7:6] == 2'b11) begin
            if (x[1024 +: 14] != 0 && !ack_seen) $error("credits before the ActivateAck");
            have[int'(x[1039:1038])][3'd0] += worth(int'(x[1026:1024]));
            have[int'(x[1039:1038])][3'd1] += worth(int'(x[1029:1027]));
            have[int'(x[1039:1038])][3'd2] += worth(int'(x[1032:1030]));
            for (int i = 0; i < 48; i++) begin
                automatic gran_t g = x[8 * (2 + 64 * (i / 12) + 5 * (i % 12)) +: 40];
                if (x[1024 * (i / 24) + (i % 24 < 12 ? 500 : 504) + i % 24]) begin
                    if (part.size() != 0) $error("a message begins inside another one");
                    part.delete();
                    part_n = length(g);
                end else if (part.size() == 0) continue;
                part.push_back(g);
                if (part.size() == part_n) begin
                    arrived(part);
                    part.delete();
                end
            end
        end
    endtask

    // ------------------------------------------------------------------ what to send next
    function automatic msg_t cut(input logic [69:0][7:0] b, input int n);
        for (int i = 0; i < n; i++) cut.push_back(b[5*i +: 5]);
    endfunction
    function automatic msg_t request(input bit write, input int p, input logic [66:0] c);
        automatic logic [69:0][7:0] b = '0;
        automatic logic [63:0] a = 64'(c[52:17]);
        b[0] = {write ? 4'd1 : 4'd2, 2'(p), 2'b00};
        {b[1], b[2]} = {3'd0, c[66:63], c[8:0]};
        {b[3], b[4]} = {c[62:53], 3'd6, 3'd0};
        b[5] = c[16:9];
        for (int i = 0; i < 8; i++) b[7+i] = a[8*(7-i) +: 8];
        return cut(b, 3);
    endfunction
    function automatic msg_t data(input int p, input logic [511:0] d);
        automatic logic [69:0][7:0] b = '0;
        b[0] = {4'd6, 2'(p), 2'b01};
        for (int i = 0; i < 64; i++) b[3+i] = d[8*(63-i) +: 8];
        return cut(b, 14);
    endfunction
    function automatic msg_t grant();           // as much as fits for everybody
        automatic logic [69:0][7:0] b = '0;
        automatic logic [79:0] v = {4'd0, 3'b100, 73'd0};
        automatic int at = 80 - 7;
        for (int k = 0; k < KINDS; k++)
            for (int q = 0; q < 4; q++) begin
                automatic int w = k == 4 ? 2 : 3;
                automatic int c = code_for(owe[q][k], k == 4 ? 3 : 7);
                at -= w;
                v |= 80'(c) << at;
                owe[q][k] -= worth(c);
            end
        for (int i = 0; i < 10; i++) b[i] = v[8*(9-i) +: 8];
        return cut(b, 2);
    endfunction
    function automatic msg_t wrong(input logic [2:0] kind);
        automatic logic [69:0][7:0] b = '0;
        case (kind)
            3'd1:    b[0] = {4'd3, 4'b0001};    // write data with strobes,
            3'd2:    b[0] = {4'd6, 4'b0000};    // of 32 bytes
            3'd3:    b[0] = {4'd4, 4'b0001};    // read data
            3'd4:    b[0] = {4'd5, 4'b0000};    // a write response
            default: b[0] = {4'd0, 4'b1110};    // of the type MISC, but unknown
        endcase
        return cut(b, length(b[4:0]));
    endfunction
    bit wrong_sent;
    function automatic msg_t choose();          // the next message, if any may go
        automatic int first = tb_link.cfg_shuffle ? $urandom_range(11) : int'(turn);
        if (tb_link.cfg_wrong == 3'd7 ? here == 47 && pair == 0 || pair == 1
                                      : (since_grant > 48 || tb_link.cfg_wrong == 3'd6 && here < 47) && chance(tb_link.cfg_grants)) begin
            if (tb_link.cfg_wrong == 3'd7) pair++;
            since_grant = 0; return grant();
        end
        if (tb_link.cfg_wrong inside {[3'd1:3'd5]} && !wrong_sent) begin wrong_sent = 1; return wrong(tb_link.cfg_wrong); end
        for (int i = 0; i < 12; i++) begin
            automatic int j = (first + i) % 12, p = j % 4;
            case (j / 4)
                0: if (q_ar[p].size() != 0 && have[p][1] >= 3) begin have[p][1] -= 3; turn = 4'((j + 1) % 12); return request(0, p, q_ar[p].pop_front()); end
                1: if (q_aw[p].size() != 0 && have[p][0] >= 3) begin have[p][0] -= 3; turn = 4'((j + 1) % 12); return request(1, p, q_aw[p].pop_front()); end
                2: if (q_w[p].size() != 0 && have[p][2] >= 14) begin have[p][2] -= 14; turn = 4'((j + 1) % 12); return data(p, q_w[p].pop_front()); end
                default: ;
            endcase
        end
        return {};
    endfunction
    logic [3:0] turn;
    int         since_grant;                    // granules
    int         here, pair;                     // granule that comes next; CrdtGrants of the wrong pair already sent

    task automatic build(output logic [2047:0] x, output bit some);
        automatic logic [69:0][7:0] b = '0;
        x = '0; some = 0;
        if (cur.size() == 0 && !req_sent) begin
            b[0] = {4'd0, 3'b010, 1'b0};
            {b[11][1:0], b[12], b[13], b[14]} = tb_link.cfg_profile;
            cur = cut(b, 4); req_sent = 1;
            for (int i = 0; i < 4; i++) x[8 * (2 + 5 * i) +: 40] = cur[i];
            cur.delete(); x[500] = 1; some = 1;
        end else if (cur.size() == 0 && ack_due) begin
            b[0] = {4'd0, 3'b010, 1'b0}; b[1] = 8'h20;
            x[16 +: 40] = b[4:0]; ack_due = 0; ack_sent = 1; x[500] = 1; some = 1;
        end else begin
            for (int i = 0; i < 48; i++) begin
                since_grant++; here = i;
                if (cur.size() == 0 && !ack_due && ack_sent && !chance(tb_link.cfg_holes)) begin
                    if (!granted) begin cur = grant(); granted = 1; since_grant = 0; end
                    else if (link_ready) cur = choose();
                    if (cur.size() != 0) x[1024 * (i / 24) + (i % 24 < 12 ? 500 : 504) + i % 24] = 1;
                end
                if (cur.size() != 0) begin
                    x[8 * (2 + 64 * (i / 12) + 5 * (i % 12)) +: 40] = cur.pop_front();
                    some = 1;
                end
            end
            if (granted) for (int i = 0; i < 4; i++) begin      // the header has room for one port
                automatic int q = (int'(cturn) + i) % 4;
                automatic int c [KINDS];
                for (int k = 0; k < KINDS; k++) c[k] = code_for(owe[q][k], k == 4 ? 3 : 7);
                if (c[0] + c[1] + c[2] + c[3] + c[4] != 0) begin
                    x[1024 +: 16] = {2'(q), 2'(c[4]), 3'(c[3]), 3'(c[2]), 3'(c[1]), 3'(c[0])};
                    for (int k = 0; k < KINDS; k++) owe[q][k] -= worth(c[k]);
                    cturn = 2'(q + 1); some = 1;
                    break;
                end
            end
        end
        x[7:6] = 2'b11;
    endtask
    logic [1:0] cturn;

    // ------------------------------------------------------------------ the clock
    assign run          = pl_state_sts == 4'd1 && !stall_q && !lp_stallack;
    assign lp_valid     = sv && run;
    assign lp_irdy      = pl_state_sts != 4'd0 && !lp_stallack;
    assign lp_state_req = lp_wake_req ? 4'd1 : 4'd0;
    assign lp_linkerror = 1'b0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {lp_wake_req, lp_clk_ack, lp_rx_active_sts, lp_stallack, stall_q, csr_ready, link_ready, link_down, link_error} <= '0;
            {fv, sv, ar_ready, aw_ready, w_ready, r_valid, b_valid} <= '0;
            csr_rdata <= '0;
            {req_sent, ack_sent, ack_due, req_seen, ack_seen, granted, other, wrong_sent, was_up} = '0;
            turn = '0; cturn = '0; part_n = 0; since_grant = 0; pair = 0;
            cur.delete(); part.delete();
            for (int p = 0; p < 4; p++) begin
                q_ar[p].delete(); q_aw[p].delete(); q_w[p].delete(); q_r[p].delete(); q_b[p].delete();
                for (int k = 0; k < KINDS; k++) have[p][k] = 0;
                owe[p] = '{6, 6, 48, RX_R, RX_B};       // the first three for nobody, but every kind is announced
            end
        end else begin
            lp_wake_req      <= 1'b1;
            lp_clk_ack       <= pl_clk_req;
            lp_rx_active_sts <= pl_rx_active_req;
            stall_q          <= pl_stallreq;
            lp_stallack      <= pl_stallreq && stall_q;
            csr_ready        <= csr_valid && !csr_ready;
            // flits in
            fv <= pl_valid;
            f  <= pl_data;
            if (fv && !pl_flit_cancel && !link_down) take(f);
            for (int p = 0; p < PORTS; p++) begin
                if (r_ready[p]) r_valid[p] <= 1'b0;
                if ((r_ready[p] || !r_valid[p]) && q_r[p].size() != 0) begin
                    r_valid[p] <= 1'b1;
                    {r_id[p], r_data[p], r_resp[p], r_last[p], r_user[p]} <= q_r[p].pop_front();
                    owe[p][3] += 14;
                end
                if (b_ready[p]) b_valid[p] <= 1'b0;
                if ((b_ready[p] || !b_valid[p]) && q_b[p].size() != 0) begin
                    b_valid[p] <= 1'b1;
                    {b_id[p], b_resp[p], b_user[p]} <= q_b[p].pop_front();
                    owe[p][4] += 1;
                end
                if (ar_valid[p] && ar_ready[p]) q_ar[p].push_back({ar_id[p], ar_addr[p], ar_len[p], ar_user[p]});
                if (aw_valid[p] && aw_ready[p]) q_aw[p].push_back({aw_id[p], aw_addr[p], aw_len[p], aw_user[p]});
                if (w_valid[p] && w_ready[p])   q_w[p].push_back(w_data[p]);
                ar_ready[p] <= link_ready && q_ar[p].size() < 6;
                aw_ready[p] <= link_ready && q_aw[p].size() < 6;
                w_ready[p]  <= link_ready && q_w[p].size() < 6;
            end
            // flits out
            if (lp_valid && pl_trdy) sv <= 1'b0;
            if ((!sv || (lp_valid && pl_trdy)) && pl_state_sts == 4'd1 && !link_down) begin
                automatic logic [2047:0] x;
                automatic bit some;
                build(x, some);
                if (!some && chance(tb_link.cfg_nops)) begin
                    x = '0; x[1023:512] = {16{$urandom()}}; some = 1;       // whatever is in it
                end
                sv      <= some;
                lp_data <= x;
            end
            if (req_sent && ack_sent && req_seen && ack_seen && !link_down) link_ready <= !other;
            if (other) link_error <= 1'b1;
            was_up = was_up || pl_state_sts == 4'd1;
            if (pl_state_sts == 4'hA || was_up && pl_state_sts inside {4'h0, 4'h8, 4'h9, 4'hC}) begin
                link_ready <= 1'b0;
                link_down  <= 1'b1;
            end
        end
endmodule
`default_nettype wire
