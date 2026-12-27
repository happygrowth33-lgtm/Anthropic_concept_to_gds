// ctl_mem: the memories of a controller: boot ROM 4 KiB, RAM in banks with one port and byte writes, 128 rows for packets received.
// Every byte lane is a memory of its own (ram_1r1w), so a library without byte enables is enough.
`default_nettype none
module ctl_mem #(
    parameter     ROM_FILE = "rom.hex",             // 1,024 words, made by sw/ctl/build.py
    parameter bit PKT      = 1'b1,
    parameter int RAM_LG   = 17,
    parameter int BANK_LG  = 2,
    localparam int NB      = 1 << BANK_LG,
    localparam int BA_W    = RAM_LG - BANK_LG - 2
) (
    input  wire                     clk,
    input  wire                     rom_re,
    input  wire  [9:0]              rom_a,
    output logic [31:0]             rom_q,
    input  wire  [NB-1:0]           ram_ce,
    input  wire  [NB-1:0]           ram_we,
    input  wire  [NB-1:0][3:0]      ram_be,
    input  wire  [NB-1:0][BA_W-1:0] ram_a,
    input  wire  [NB-1:0][31:0]     ram_d,
    output logic [NB-1:0][31:0]     ram_q,
    input  wire                     pkm_we,
    input  wire  [6:0]              pkm_wa,
    input  wire  [604:0]            pkm_d,
    input  wire                     pkm_re,
    input  wire  [6:0]              pkm_ra,
    output logic [604:0]            pkm_q
);
    logic [31:0] rom [1024];
    initial $readmemh(ROM_FILE, rom);
    always_ff @(posedge clk) if (rom_re) rom_q <= rom[rom_a];
    for (genvar b = 0; b < NB; b++) begin : bank
        for (genvar i = 0; i < 4; i++) begin : lane
            ram_1r1w #(.AW(BA_W), .DW(8)) u_ram (.clk, .we(ram_ce[b] && ram_we[b] && ram_be[b][i]), .waddr(ram_a[b]), .wdata(ram_d[b][8*i +: 8]),
                .re(ram_ce[b] && !ram_we[b]), .raddr(ram_a[b]), .rdata(ram_q[b][8*i +: 8]));
        end
    end
    if (PKT) begin : pkt
        ram_1r1w #(.AW(7), .DW(605)) u_ram (.clk, .we(pkm_we), .waddr(pkm_wa), .wdata(pkm_d), .re(pkm_re), .raddr(pkm_ra), .rdata(pkm_q));
    end else begin : no_pkt
        assign pkm_q = '0;
    end
endmodule
`default_nettype wire
