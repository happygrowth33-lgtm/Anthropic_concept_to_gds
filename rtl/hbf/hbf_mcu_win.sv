// hbf_mcu_win: registers through which the host and the processor of the base die talk, 0x280 to 0x2FF of the always-on registers (hbf_mcu_pkg).
//
// It stands beside the wires between hbf_die_aon and the bands and changes neither of them: hbf_aon answers a request to these offsets as ever,
// with 0 and without an effect. In the cycle of its acknowledge this block puts its own word over the zeros of aq_rdata, and takes what is written.
// Every other access passes unchanged and in the same cycle. Until the program has said something about itself, only H_CTL, H_STS and H_FWR can be
// read, everything else is 0: so H_ANS = 0 means that nobody is there, and a program that is there answers with something else.
//
// What a channel samples with the reference clock has to leave with the falling edge (hbf_die_aon): so all that the host can read here stands in
// registers that change with the falling edge.
`default_nettype none
module hbf_mcu_win
    import hbf_die_pkg::*;
    import hbf_mcu_pkg::*;
#(
    parameter int FAR = 8
) (
    input  wire                     clk,
    input  wire                     rst_n,
    // [0] to the left, [1] to the right; a: at hbf_die_aon, b: at the bands
    input  all_t [1:0]              a_all,
    output all_t [1:0]              b_all,
    input  cmd_t [1:0][FAR-1:0]     a_cmd,
    input  rsp_t [1:0][FAR-1:0]     b_rsp,
    // what the host has written, one cycle; the words for the download go to hbf_mcu_fw
    output logic                    h_we,
    output logic [4:0]              h_a,
    output logic [31:0]             h_d,
    // shown to the host
    input  wire  [31:0]             ctl,
    input  wire  [31:0]             sts,
    input  wire  [31:0]             fwr,
    input  wire                     live,                   // the program has written its words since the reset; until then they read as 0
    // program: the same words, offsets as for the host
    input  wire                     p_we,
    input  wire  [4:0]              p_a,
    input  wire  [31:0]             p_d,
    output logic [31:0]             p_q,
    output logic                    bell                    // a command waits. Falls when the program writes H_ANS
);
    // ------------------------------------------------------------ one of the channels has its answer in this cycle
    logic           hit, we;
    logic [4:0]     a;
    logic [31:0]    d, word;
    always_comb begin
        {hit, we, a, d} = '0;
        for (int s = 0; s < 2; s++)
            for (int k = 0; k < FAR; k++) begin
                automatic logic mine = a_cmd[s][k].aq_ack && b_rsp[s][k].aq_addr[11:7] == 5'b0010_1;
                hit |= mine;
                we  |= mine && b_rsp[s][k].aq_we;
                a   |= b_rsp[s][k].aq_addr[6:2] & {5{mine}};
                d   |= b_rsp[s][k].aq_wdata & {32{mine}};
            end
    end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) h_we <= 1'b0;
        else        h_we <= hit && we;
    always_ff @(posedge clk) if (hit) {h_a, h_d} <= {a, d};
    always_comb begin
        b_all = a_all;
        for (int s = 0; s < 2; s++) b_all[s].aq_rdata = a_all[s].aq_rdata | (word & {32{hit}});
    end

    // ------------------------------------------------------------ the words, with the falling edge
    logic [31:0]        cmd, arg, data, n_ctl, n_sts, n_fwr;
    logic [15:0]        ans;
    logic [15:0][31:0]  tel;
    logic               n_live;
    always_ff @(negedge clk or negedge rst_n)
        if (!rst_n) begin
            {cmd, arg, ans, bell, n_ctl, n_sts, n_fwr, n_live} <= '0;
        end else begin
            {n_ctl, n_sts, n_fwr, n_live} <= {ctl, sts, fwr, live};
            if (p_we && p_a == H_ANS) {bell, ans} <= {1'b0, p_d[15:0]};
            if (h_we && h_a == H_ARG) arg <= h_d;
            if (h_we && h_a == H_CMD) {bell, cmd} <= {1'b1, h_d};
        end
    always_ff @(negedge clk) begin
        if (p_we && p_a == H_DATA) data <= p_d;
        if (p_we && p_a[4])        tel[p_a[3:0]] <= p_d;
    end
    function automatic logic [31:0] read(input logic [4:0] at);
        unique case (at)
            H_CTL:   return n_ctl;
            H_STS:   return n_sts;
            H_CMD:   return cmd;
            H_ARG:   return arg;
            H_ANS:   return {bell, 15'd0, ans};
            H_DATA:  return data;
            H_FWR:   return n_fwr;
            default: return tel[at[3:0]] & {32{at[4]}};
        endcase
    endfunction
    assign word = read(a) & {32{n_live || a inside {H_CTL, H_STS, H_FWR}}};
    assign p_q  = read(p_a);
endmodule
`default_nettype wire
