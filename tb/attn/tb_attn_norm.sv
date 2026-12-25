// Drain and division alone: attn_norm against a memory with the timing of the groups (here four rows each).
`default_nettype none
module tb_attn_norm import attn_pkg::*; #(
    parameter int ROWS = 8,
    localparam int R_W = $clog2(ROWS),
    localparam int NGR = ROWS / 4
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 a_we,           // fill the memory
    input  wire  [R_W-1:0]      a_row,
    input  wire                 a_bank,
    input  wire  [5:0]          a_word,
    input  wire  [216:0]        a_data,
    input  wire                 j_valid,
    input  wire                 j_bank,
    input  wire  [7:0]          j_tok,
    input  wire  [7:0]          j_tag,
    output logic [1:0]          done,
    output logic                o_valid,
    input  wire                 o_ready,
    output logic [78+R_W:0]     o_bus           // {last, tag, row, word, 4 x BF16}
);
    logic [216:0]           mem [ROWS][2][48];
    logic                   dr_v, dr_bank, da_v;
    logic [R_W-1:0]         dr_row;
    logic [6:0]             dr_addr;
    logic [216:0]           da;
    always_ff @(posedge clk) if (a_we) mem[a_row][a_bank][a_word] <= a_data;
    // as attn_group: register, RAM read, register towards the head; group g takes 2 g cycles more
    logic [2+2*NGR:0]          p_v;
    logic [2+2*NGR:0][216:0]   p_d;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) p_v <= '0;
        else begin
            p_v <= {p_v[1+2*NGR:0], 1'b0};
            if (dr_v) p_v[2*NGR-2*(int'(dr_row)/4)] <= 1'b1;
        end
    always_ff @(posedge clk) begin
        p_d <= {p_d[1+2*NGR:0], 217'd0};
        if (dr_v) p_d[2*NGR-2*(int'(dr_row)/4)] <= mem[dr_row][dr_bank][6'(dr_addr - 7'd16)];
    end
    assign da_v = p_v[2+2*NGR];
    assign da   = p_v[2+2*NGR] ? p_d[2+2*NGR] : '0;
    logic               m_we, m_re, o_last;
    logic [4:0]         m_waddr, m_raddr;
    logic [63:0]        m_wdata, m_rdata;
    logic [7:0]         o_tag;
    logic [R_W-1:0]     o_row;
    logic [5:0]         o_word;
    logic [3:0][15:0]   o_data;
    attn_norm #(.ROWS(ROWS), .NGR(NGR)) dut (.*);
    ram_1r1w #(.AW(5), .DW(64)) u_f (.clk, .we(m_we), .waddr(m_waddr), .wdata(m_wdata), .re(m_re), .raddr(m_raddr), .rdata(m_rdata));
    assign o_bus = {o_last, o_tag, o_row, o_word, o_data};
endmodule
`default_nettype wire
