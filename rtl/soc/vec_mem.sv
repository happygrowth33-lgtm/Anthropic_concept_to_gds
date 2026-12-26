// vec_ram: one read and one write port, a write enable for every MW bits. Behavioural; an SRAM macro takes its place in every process.
// vec_mem: all memories of the vector tile. They stand outside of the modules that are synthesised.
`default_nettype none
module vec_ram #(
    parameter int AW = 9,
    parameter int DW = 64,
    parameter int MW = 8,
    localparam int N = DW / MW
) (
    input  wire            clk,
    input  wire            we,
    input  wire  [N-1:0]   be,
    input  wire  [AW-1:0]  waddr,
    input  wire  [DW-1:0]  wdata,
    input  wire            re,
    input  wire  [AW-1:0]  raddr,
    output logic [DW-1:0]  rdata
);
    logic [DW-1:0] mem [1 << AW];
    always_ff @(posedge clk) begin
        if (we)
            for (int i = 0; i < N; i++) if (be[i]) mem[waddr][i*MW +: MW] <= wdata[i*MW +: MW];
        if (re) rdata <= mem[raddr];
    end
endmodule

module vec_mem #(
    parameter int NCL = 3
) (
    input  wire                       clk,
    // RAM of the clusters, 32 banks of 64 bits; all banks of an access have the same address
    input  wire  [NCL-1:0]            ram_we,
    input  wire  [NCL-1:0][255:0]     ram_be,
    input  wire  [NCL-1:0][8:0]       ram_wa,
    input  wire  [NCL-1:0][2047:0]    ram_d,
    input  wire  [NCL-1:0][31:0]      ram_re,
    input  wire  [NCL-1:0][8:0]       ram_ra,
    output logic [NCL-1:0][2047:0]    ram_q,
    // program store: 32 lines of 64 bytes
    input  wire  [NCL-1:0]            ic_we,
    input  wire  [NCL-1:0][4:0]       ic_wa,
    input  wire  [NCL-1:0][511:0]     ic_d,
    input  wire  [NCL-1:0]            ic_re,
    input  wire  [NCL-1:0][4:0]       ic_ra,
    output logic [NCL-1:0][511:0]     ic_q,
    // norm_rope_q8: buffer and angles
    input  wire  [NCL-1:0]            nb_we, nb_re,
    input  wire  [NCL-1:0][9:0]       nb_wa, nb_ra,
    input  wire  [NCL-1:0][159:0]     nb_d,
    output logic [NCL-1:0][159:0]     nb_q,
    input  wire  [NCL-1:0]            na_we, na_re,
    input  wire  [NCL-1:0][5:0]       na_wa, na_ra,
    input  wire  [NCL-1:0][111:0]     na_d,
    output logic [NCL-1:0][111:0]     na_q,
    // frequencies: two sets of 16 words of two, one copy for every cluster
    input  wire                       fr_we,
    input  wire  [17:0]               fr_be,
    input  wire  [4:0]                fr_wa,
    input  wire  [71:0]               fr_d,
    input  wire  [NCL-1:0]            fr_re,
    input  wire  [NCL-1:0][4:0]       fr_ra,
    output logic [NCL-1:0][71:0]      fr_q,
    // of the tile: queue of records, request tables
    input  wire                       rq_we,
    input  wire  [3:0]                rq_wa,
    input  wire  [511:0]              rq_d,
    input  wire                       rq_re,
    input  wire  [3:0]                rq_ra,
    output logic [511:0]              rq_q,
    input  wire                       tb_we,
    input  wire  [3:0]                tb_be,
    input  wire  [8:0]                tb_wa,
    input  wire  [31:0]               tb_d,
    input  wire                       tb_re,
    input  wire  [8:0]                tb_ra,
    output logic [31:0]               tb_q
);
    for (genvar c = 0; c < NCL; c++) begin : cl
        for (genvar b = 0; b < 32; b++) begin : bank
            vec_ram #(.AW(9), .DW(64), .MW(8)) u_ram (.clk, .we(ram_we[c] && ram_be[c][8*b +: 8] != '0), .be(ram_be[c][8*b +: 8]), .waddr(ram_wa[c]), .wdata(ram_d[c][64*b +: 64]),
                .re(ram_re[c][b]), .raddr(ram_ra[c]), .rdata(ram_q[c][64*b +: 64]));
        end
        ram_1r1w #(.AW(5),  .DW(512)) u_ic (.clk, .we(ic_we[c]), .waddr(ic_wa[c]), .wdata(ic_d[c]), .re(ic_re[c]), .raddr(ic_ra[c]), .rdata(ic_q[c]));
        ram_1r1w #(.AW(10), .DW(160)) u_nb (.clk, .we(nb_we[c]), .waddr(nb_wa[c]), .wdata(nb_d[c]), .re(nb_re[c]), .raddr(nb_ra[c]), .rdata(nb_q[c]));
        ram_1r1w #(.AW(6),  .DW(112)) u_na (.clk, .we(na_we[c]), .waddr(na_wa[c]), .wdata(na_d[c]), .re(na_re[c]), .raddr(na_ra[c]), .rdata(na_q[c]));
        vec_ram  #(.AW(5),  .DW(72), .MW(4)) u_fr (.clk, .we(fr_we), .be(fr_be), .waddr(fr_wa), .wdata(fr_d), .re(fr_re[c]), .raddr(fr_ra[c]), .rdata(fr_q[c]));
    end
    ram_1r1w #(.AW(4), .DW(512))         u_rq (.clk, .we(rq_we), .waddr(rq_wa), .wdata(rq_d), .re(rq_re), .raddr(rq_ra), .rdata(rq_q));
    vec_ram  #(.AW(9), .DW(32), .MW(8))  u_tb (.clk, .we(tb_we), .be(tb_be), .waddr(tb_wa), .wdata(tb_d), .re(tb_re), .raddr(tb_ra), .rdata(tb_q));
endmodule
`default_nettype wire
