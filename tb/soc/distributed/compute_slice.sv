`timescale 1ns/1ps
`default_nettype none
// Clocked test sequencer for a single physical arithmetic slice. The first
// word contains the opcode, input and output lengths in 256-byte words and
// six 32-bit parameters. Each subsequent array starts on a word boundary.
module compute_slice (
    input wire clk, rst_n, v, accept,
    input wire [2047:0] word,
    output wire ready, valid,
    output wire [2047:0] answer,
    output logic [31:0] jobs,
    output wire [31:0] mem_r, mem_w
);
    localparam int FORWARD=0, TILE_JOB=1, NORM=2, TOP4=3, TOP6=4;
    typedef enum logic [3:0] {HEADER, LOAD, EXECUTE, REPLY} state_t;
    state_t state;
    int op, words, replies, ptr, rows, length, outputs, weights_at;
    logic [5:0][31:0] arg;
    logic [2047:0] operands[64], results[512];
    wire running = state == EXECUTE;
    assign valid = state == REPLY;
    assign answer = results[ptr[8:0]];

    // Store the weight and KV blocks through an HBM4 controller. The read
    // sequencer expands each accepted block request to 16 ordered words.
    logic [2047:0] expected[2048];
    wire writing = state == LOAD && op == TILE_JOB && ptr >= weights_at;
    wire wr_ready, rd_ready, d_valid;
    wire [2047:0] d_data;
    wire [14:0] wa = 15'(ptr-weights_at);
    wire kr_valid, kr_ready;
    wire [20:0] kr_addr;
    wire [4:0] kr_tag;
    logic [4:0] tag;
    int asked, got, base;
    logic reading;
    wire rd = reading && asked < 16;
    assign kr_ready = running && op == TILE_JOB && !reading;
    assign ready = state == HEADER || (state == LOAD && (!writing || wr_ready));
    hbm4_slice #(.A_W(15)) hbm (
        .clk, .rst_n, .cfg_rate('0), .cfg_lat('0),
        .w_valid(writing && v), .w_ready(wr_ready), .w_addr(wa), .w_data(word),
        .r_valid(rd), .r_ready(rd_ready), .r_addr(15'(base+asked)),
        .d_valid, .d_data, .n_w(mem_w), .n_r(mem_r));
    always @(posedge clk) if (!rst_n) begin
        reading <= 0;
        asked <= 0;
        got <= 0;
    end else begin
        if (writing && v && wr_ready) expected[wa] <= word;
        if (kr_valid && kr_ready) begin
            if ((int'(kr_addr)+1)*16 > words-weights_at) $fatal(1,"block outside job");
            tag <= kr_tag;
            base <= int'(kr_addr)*16;
            reading <= 1;
            asked <= 0;
            got <= 0;
        end
        if (rd && rd_ready) asked <= asked+1;
        if (d_valid) begin
            if (!reading || got>=asked || d_data !== expected[base+got])
                $fatal(1,"attention HBM mismatch at word %d",base+got);
            got <= got+1;
            if (got==15) reading <= 0;
        end
    end

    // Only the selected arithmetic block needs clocks. Keep clocks running
    // through reset and for the idle pipeline to settle after each operation.
    logic [6:0] tail;
    always @(posedge clk) if (!rst_n || running || state==LOAD) tail <= 64;
                         else if (tail!=0) tail <= tail-1;
    logic enable = 1;
    always @(negedge clk) enable <= !rst_n || state!=HEADER || tail!=0;
    wire core_clk = clk && enable;

    int ix, blk, emitted, packed4, gain, freq;
    logic issued;
    wire attention = arg[0][0];
    wire tile = running && op==TILE_JOB;
    wire [1:0] x_busy;
    wire tx = tile && ix<rows*length && !x_busy;
    wire tx_ready, job_ready, blk_ready, y_valid, y_last, o_valid, o_last;
    wire [2:0] y_row, o_row;
    wire [5:0] o_word;
    wire [15:0] y_out;
    wire signed [51:0] y_data;
    wire [63:0] o_data;
    wire issue = tile && ix==rows*length && !issued;
    wire list = tile && attention && ix==rows*length && blk<outputs;
    wire [31:0] stride = length==0 ? 1 : length;
    wire [5:0] lens_at = 6'((rows*length+3)/4);
    attn_tile #(.ROWS(8),.NR(8)) arithmetic (
        .clk(core_clk), .rst_n, .cfg_c(arg[4][15:0]), .cfg_k(arg[5][5:0]),
        .x_valid(tx), .x_ready(tx_ready), .x_busy, .x_bank(1'b0),
        .x_row(3'(ix/stride)), .x_addr(7'(ix%stride)), .x_data(operands[ix[7:2]][ix[1:0]*512+:512]),
        .job_valid(issue), .job_ready, .job_att(attention), .job_bank(1'b0), .job_tok(8'(rows)),
        .job_tag('0), .job_addr('0), .job_beats(attention ? 8'd0 : 8'(length)),
        .job_outs(attention ? 16'd0 : 16'(outputs)), .job_psum(1'b0),
        .blk_valid(list), .blk_ready, .blk_addr(21'(blk)), .blk_len(operands[lens_at][8*blk[7:0]+:5]),
        .blk_last(blk+1==outputs), .kr_valid, .kr_ready, .kr_addr, .kr_tag,
        .kd_valid(d_valid), .kd_tag(tag), .kd_data(d_data), .p_valid('0), .p_data('0),
        .y_valid, .y_ready(1'b1), .y_row, .y_out, .y_data, .y_last,
        .o_valid, .o_ready(1'b1), .o_row, .o_word, .o_last, .o_data);

    wire [7:0][51:0] lanes;
    wire [127:0] bf = operands[ix[9:4]][128*ix[3:0]+:128];
    for (genvar i=0; i<8; i++) assign lanes[i] = {36'd0,bf[16*i+:16]};
    wire norm = running && op==NORM;
    wire plain=arg[3][0], rope=arg[4][0];
    wire [5:0] gain_at=6'((rows*length+127)/128);
    wire [5:0] freq_at=gain_at+(plain ? 0 : 6'((length+127)/128));
    wire gw = norm && !plain && gain<length/8;
    wire fw = norm && !gw && rope && freq<16;
    wire [127:0] pair=operands[freq_at][128*freq[3:0]+:128];
    wire cmd = norm && !gw && !fw && !issued;
    wire vx = norm && issued && ix<rows*length/8;
    wire cmd_ready, vx_ready, v8, v4, last8, last4;
    wire [63:0] data8;
    wire [71:0] data4;
    norm_rope_unit vector_unit (
        .clk(core_clk), .rst_n, .cfg_exp_i('0),
        .gw_en(gw), .gw_addr(12'(gain)), .gw_data(operands[6'(gain_at+gain/16)][128*gain[3:0]+:128]),
        .fw_en(fw), .fw_addr(freq[3:0]), .fw_data({pair[99:64],pair[35:0]}),
        .cmd_valid(cmd), .cmd_ready, .cmd_tag('0), .cmd_beats(10'(length/8-1)), .cmd_vecs(8'(rows-1)),
        .cmd_bf16(1'b1), .cmd_plain(plain), .cmd_rope(rope), .cmd_pos(arg[5][19:0]),
        .cmd_e4m3(1'b1), .cmd_fp4(1'b1), .cmd_gain('0), .cmd_gain_same(1'b1), .cmd_deps(arg[2][15:0]),
        .x_valid(vx), .x_ready(vx_ready), .x_data(lanes), .y8_valid(v8), .y8_ready(1'b1),
        .y8_last(last8), .y8_data(data8), .y4_valid(v4), .y4_ready(1'b1), .y4_last(last4), .y4_data(data4));

    wire route = running && op==TOP4;
    wire l_ready,b_re,r_valid,r_last;
    wire [2:0] b_raddr;
    wire [9:0] token;
    wire [1:0] slot;
    wire [5:0] expert;
    wire [15:0] gate;
    logic [191:0] b_rdata;
    wire [5:0] bias_at=6'((rows*(op==TOP4 ? 80 : 48)+255)/256);
    always @(posedge clk) if (b_re) b_rdata <= operands[bias_at][192*b_raddr+:192];
    router_top4 #(.EXPERTS(40)) route4 (
        .clk(core_clk), .rst_n, .cfg_exp_i('0), .cfg_bf16(1'b1),
        .l_valid(route && ix<rows*5), .l_ready, .l_data(lanes), .l_last(ix/5+1==rows),
        .b_re, .b_raddr, .b_rdata, .r_valid, .r_ready(1'b1), .r_token(token), .r_slot(slot),
        .r_expert(expert), .r_gate(gate), .r_last);
    wire start6 = running && op==TOP6 && !issued;
    wire done6;
    wire [191:0] result6;
    route6 select6 (
        .clk(core_clk), .rst_n, .start(start6),
        .logits(operands[0][ix*384+:384]), .biases(operands[bias_at][575:0]),
        .done(done6), .result(result6));

    always @(posedge clk) if (!rst_n) begin
        state <= HEADER;
        jobs <= 0;
        ptr <= 0;
        ix <= 0;
        op <= 0;
        length <= 1;
    end else begin
        case (state)
            HEADER: if (v) begin
                op <= word[31:0];
                words <= word[63:32]-1;
                replies <= word[95:64];
                arg <= word[96+:192];
                rows <= word[31:0]==TILE_JOB ? word[128+:32] : word[96+:32];
                length <= word[31:0]==TILE_JOB ? word[160+:32] : word[128+:32];
                outputs <= word[192+:32];
                weights_at <= (word[128+:32]*word[160+:32]+3)/4 + word[96];
                if (word[31:0]>TOP6 || word[63:32]<2 || word[63:32]>2048 ||
                    word[95:64]==0 || word[95:64]>512) $fatal(1,"invalid command");
                state <= LOAD;
                ptr <= 0;
                ix <= 0;
                gain <= 0;
                freq <= 0;
                issued <= 0;
                blk <= 0;
                emitted <= 0;
                packed4 <= 0;
            end
            LOAD: if (v && ready) begin
                if (!writing) begin
                    if (ptr>=64) $fatal(1,"operand buffer overflow");
                    operands[ptr] <= word;
                end
                if (ptr+1 == words) begin
                    ptr <= 0;
                    state <= EXECUTE;
                end else ptr <= ptr+1;
            end
            EXECUTE: case (op)
                FORWARD: begin
                    results[0] <= operands[0];
                    state <= REPLY;
                end
                TILE_JOB: begin
                    if (tx && tx_ready) ix <= ix+1;
                    if (issue && job_ready) issued <= 1;
                    if (list && blk_ready) blk <= blk+1;
                    if (o_valid) begin
                        if (!attention || o_row!=emitted/48 || o_word!=emitted%48 || o_last!=(emitted+1==rows*48))
                            $fatal(1,"attention result out of order");
                        for (int j=0; j<4; j++)
                            results[emitted/8][(emitted%8)*256+64*j+:64] <= {48'd0,o_data[16*j+:16]};
                        emitted <= emitted+1;
                        if (o_last) state <= REPLY;
                    end
                    if (y_valid) begin
                        int offset;
                        offset = int'(y_row)*outputs+int'(y_out);
                        if (attention || y_row!=emitted%rows || y_out!=emitted/rows || y_last!=(emitted+1==rows*outputs))
                            $fatal(1,"matrix result out of order");
                        results[offset/32][(offset%32)*64+:64] <= {{12{y_data[51]}},y_data};
                        emitted <= emitted+1;
                        if (y_last) state <= REPLY;
                    end
                end
                NORM: begin
                    if (gw) gain <= gain+1;
                    if (fw) freq <= freq+1;
                    if (cmd && cmd_ready) issued <= 1;
                    if (vx && vx_ready) ix <= ix+1;
                    if (v8) begin
                        if (last8!=((emitted+1)%(length/8)==0) || emitted>=rows*length/8) $fatal(1,"E4M3 order");
                        results[emitted/32][64*(emitted%32)+:64] <= data8;
                        emitted <= emitted+1;
                    end
                    if (v4) begin
                        if (last4!=((packed4+1)%(length/16)==0) || packed4>=rows*length/16) $fatal(1,"FP4 order");
                        results[(rows*length+255)/256+packed4/16][128*(packed4%16)+:128] <= {56'd0,data4};
                        packed4 <= packed4+1;
                    end
                    if (emitted==rows*length/8 && packed4==rows*length/16) begin
                        if (ix!=emitted) $fatal(1,"short norm input");
                        state <= REPLY;
                    end
                end
                TOP4: begin
                    if (l_ready && ix<rows*5) ix <= ix+1;
                    if (r_valid) begin
                        if (token!=emitted/4 || slot!=emitted%4 || r_last!=(emitted+1==4*rows)) $fatal(1,"top4 order");
                        results[0][32*emitted+:32] <= {gate,10'd0,expert};
                        emitted <= emitted+1;
                        if (r_last) state <= REPLY;
                    end
                end
                TOP6: begin
                    if (start6) issued <= 1;
                    if (done6) begin
                        results[0][192*ix+:192] <= result6;
                        issued <= 0;
                        ix <= ix+1;
                        if (ix+1==rows) state <= REPLY;
                    end
                end
                default: $fatal;
            endcase
            REPLY: if (accept) begin
                if (reading || mem_r!=mem_w) $fatal(1,"HBM transfer incomplete %0d/%0d",mem_r,mem_w);
                if (ptr+1 == replies) begin
                    ptr <= 0;
                    state <= HEADER;
                    jobs <= jobs+1;
                end else ptr <= ptr+1;
            end
        endcase
    end
endmodule
`default_nettype wire
