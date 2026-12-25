// Drain and division alone: attn_norm and attn_gather against a memory with the timing of the rows.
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
    logic [ROWS-1:0]        dr_re, re_q;
    logic                   dr_bank;
    logic [6:0]             dr_addr;
    logic [ROWS-1:0][216:0] dr, dr_m;
    logic [NGR-1:0][216:0]  g_dr;
    always_ff @(posedge clk) if (a_we) mem[a_row][a_bank][a_word] <= a_data;
    // as in fp8_row: RAM read, then an output register that is zero unless this row was read
    for (genvar r = 0; r < ROWS; r++) begin : g_r
        always_ff @(posedge clk) begin
            re_q[r] <= dr_re[r];
            dr_m[r] <= dr_re[r] ? mem[r][dr_bank][6'(dr_addr - 7'd16)] : 'x;
            dr[r]   <= re_q[r] ? dr_m[r] : '0;
        end
    end
    for (genvar g = 0; g < NGR; g++) begin : g_g
        attn_gather #(.N(4)) u_g (.clk, .rst_n, .y_v('0), .y('0), .dr(dr[4*g +: 4]), .g_v(), .g_y(), .g_dr(g_dr[g]));
    end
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
