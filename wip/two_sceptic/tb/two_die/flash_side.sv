// flash_side: what the bench does at the joint of a flash end and its strip (npu_flash_end, npu_strip) on one channel.
//
// It fills the flash through the write wires of the four read lanes, as a strip that can write would have to do it: port p has the planes with
// number p modulo 4, a plane gets its next page when the answer to the one before has come, a page that was refused for lack of room (status 4) or
// because of heat (9) is sent again. And it compares every word that the lanes hand to the strip with the page that the strip has ordered.
// Page n of the channel: {block, page of the block, plane}; the image has its 64 beats from 64 n on, byte 0 lowest. With `full` the core dies hold the
// pattern of nand_full, in which every beat carries its own number: a page from any other place of the flash is wrong in every word.
`default_nettype none
module flash_side #(
    parameter int CH     = 0,
    parameter int PL_LG  = 4,
    parameter int MEM_LG = 16                   // beats of the image
) (
    input  wire               clk,
    input  wire               rst_n,
    input  wire               load,             // changes: read the image, flash<CH>.hex in the folder +work=
    input  wire               go,               // changes: write pages 0 .. pages - 1
    input  wire               full,             // the core dies were full from the start (cfg_full in dies.sv)
    input  wire  [31:0]       pages,
    output logic [31:0]       n_ok, n_again, n_bad, bad,    // answers by kind; first bad one: {page, resp, user}
    output logic [31:0]       n_words, n_wrong,
    output logic [31:0]       wrong,            // the first wrong word: {page, lane, beat}
    // write wires of the lanes
    output logic [3:0]        wr_v,
    output logic [3:0][128:0] wr,
    input  wire  [3:0]        b_v,
    input  wire  [3:0][25:0]  b,                // {id, resp, user}
    input  wire  [3:0][1:0]   free,             // a place of an address, of a beat
    // the joint
    input  wire  [39:0]       lc,               // {word taken, order valid, first page, pages of a lane}
    input  wire  [3:0]        l_v,
    input  wire  [3:0][511:0] l_d
);
    localparam int NPL = 1 << (PL_LG - 2);      // planes of a port
    logic [511:0] mem [1 << MEM_LG];
    logic         load_q, go_q;
    string        dir;
    initial begin load_q = 1'b0; go_q = 1'b0; if (!$value$plusargs("work=%s", dir)) dir = "."; end
    function automatic logic [511:0] holds(input logic [29:0] beat);           // what this beat of the channel has to be
        for (int j = 0; j < 16; j++) holds[32*j +: 32] = 32'(beat) ^ 32'(j) * 32'h9E37_79B9;    // pat0 of nand_full
        if (!full) holds = mem[MEM_LG'(beat)];
    endfunction
    always @(posedge clk) begin
        load_q <= load;
        if (load != load_q) $readmemh($sformatf("%s/flash%0d.hex", dir, CH), mem);
    end
    always @(posedge clk) go_q <= go;

    logic [3:0][31:0] ok, again, faults, words, wrongs, bad_p, wrong_p;
    always_comb begin
        {n_ok, n_again, n_bad, n_words, n_wrong, bad, wrong} = '0;
        for (int p = 0; p < 4; p++) begin
            n_ok += ok[p]; n_again += again[p]; n_bad += faults[p]; n_words += words[p]; n_wrong += wrongs[p];
            if (bad == '0)   bad   = bad_p[p];
            if (wrong == '0) wrong = wrong_p[p];
        end
    end
    for (genvar p = 0; p < 4; p++) begin : lane
        // ---- writes
        int             row [NPL], later [NPL];
        logic [NPL-1:0] open;
        int             pa, pw, k, beat, part;
        logic           busy;
        logic [25:0]    q_b;
        logic [13:0]    q_id;
        logic [3:0]     q_st;
        assign q_b  = b[p];
        assign q_id = q_b[25:12];
        assign q_st = q_b[5:2];
        function automatic int page_of(input int plane);
            return ((row[plane] << PL_LG) + 4 * plane + p);
        endfunction
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                for (int i = 0; i < NPL; i++) begin row[i] = 1 << 24; later[i] = 0; end
                open = '0; pa = 2; pw = 2; k = 0; beat = 0; part = 0; busy = 1'b0;
                wr_v[p] <= 1'b0;
                {ok[p], again[p], faults[p], bad_p[p]} <= '0;
            end else begin
                wr_v[p] <= 1'b0;
                for (int i = 0; i < NPL; i++) if (later[i] != 0) later[i]--;
                if (go != go_q) for (int i = 0; i < NPL; i++) row[i] = 0;
                if (busy) begin
                    if (part != 0 || pw > 0) begin
                        if (part == 0) pw--;
                        wr_v[p] <= 1'b1;
                        wr[p]   <= {1'b0, mem[MEM_LG'(64 * page_of(k) + beat)][128 * part +: 128]};
                        part++;
                        if (part == 4) begin part = 0; beat++; end
                        if (beat == 64) busy = 1'b0;
                    end
                end else if (pa > 0)
                    for (int i = 1; i <= NPL; i++) begin
                        automatic int j = (k + i) % NPL;
                        if (!open[j] && later[j] == 0 && page_of(j) < int'(pages)) begin
                            pa--; k = j; busy = 1'b1; beat = 0; part = 0;
                            open[j] = 1'b1;
                            wr_v[p] <= 1'b1;
                            wr[p]   <= {1'b1, 61'd0, 14'(j), 24'(page_of(j)), 12'd0, 8'd63, 9'd0};
                            break;
                        end
                    end
                if (free[p][0]) pa++;
                if (free[p][1]) pw++;
                if (b_v[p]) begin
                    automatic int j = int'(q_id) % NPL;
                    assert (open[j] && int'(q_id) < NPL) else $error("port %0d: an answer to a write that is not under way, %h", p, q_b);
                    open[j] = 1'b0;
                    if (q_st == 4'd4 || q_st == 4'd9) begin again[p] <= again[p] + 1; later[j] = 200; end
                    else begin
                        if (q_b[11:0] == '0) ok[p] <= ok[p] + 1;
                        else begin
                            faults[p] <= faults[p] + 1;
                            if (faults[p] == '0) bad_p[p] <= {20'(page_of(j)), q_b[11:0]};
                        end
                        row[j]++;
                    end
                end
            end
        // ---- words from the lanes
        logic [37:0] orders [$];
        logic [37:0] o;
        int          at;
        logic [21:0] pg;                        // page of the lane
        always_ff @(posedge clk or negedge rst_n)
            if (!rst_n) begin
                orders.delete(); at = 0;
                {words[p], wrongs[p], wrong_p[p]} <= '0;
            end else begin
                if (l_v[p]) begin
                    assert (orders.size() != 0) else $error("lane %0d: a word that nobody has ordered", p);
                    o  = orders[0];
                    pg = o[37:16] + 22'(at / 64);
                    words[p] <= words[p] + 1;
                    if (l_d[p] != holds({pg, 2'(p), 6'(at)})) begin
                        wrongs[p] <= wrongs[p] + 1;
                        if (wrongs[p] == '0) wrong_p[p] <= {2'b10, pg, 2'(p), 6'(at)};
                    end
                    at++;
                    if (at == 64 * int'(o[15:0])) begin void'(orders.pop_front()); at = 0; end
                end
                if (lc[38]) orders.push_back(lc[37:0]);
            end
    end
endmodule
`default_nettype wire
