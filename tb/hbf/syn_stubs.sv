// Stand-ins for the memories and the decoders, for the synthesis check of hbf_rd_core alone:
// registers at the pins and nothing behind them. The timing report then covers every path
// between the units; the time that a real macro needs has to be added on paper, and the
// registers in here have to be taken off the area.
`default_nettype none
module ram_1r1w #(parameter int AW = 12, parameter int DW = 512) (
    input  wire            clk,
    input  wire            we,
    input  wire  [AW-1:0]  waddr,
    input  wire  [DW-1:0]  wdata,
    input  wire            re,
    input  wire  [AW-1:0]  raddr,
    output logic [DW-1:0]  rdata
);
    // every input ends in a register of its own, every output starts in one
    (* keep *) logic [AW+DW:0] w;
    (* keep *) logic [AW:0]    r;
    always_ff @(posedge clk) begin
        w <= {we, waddr, wdata};
        r <= {re, raddr};
        for (int i = 0; i < DW; i++) rdata[i] <= w[i] ^ r[i % (AW+1)] ^ w[DW + i % (AW+1)];
    end
endmodule

module hbf_ram_bw #(parameter int AW = 9, parameter int DW = 32) (
    input  wire            clk,
    input  wire            we,
    input  wire  [AW-1:0]  waddr,
    input  wire  [DW-1:0]  wmask,
    input  wire  [DW-1:0]  wdata,
    input  wire            re,
    input  wire  [AW-1:0]  raddr,
    output logic [DW-1:0]  rdata
);
    (* keep *) logic [AW+2*DW:0] w;
    (* keep *) logic [AW:0]      r;
    always_ff @(posedge clk) begin
        w <= {we, waddr, wmask, wdata};
        r <= {re, raddr};
        for (int i = 0; i < DW; i++) rdata[i] <= w[i] ^ w[DW+i] ^ r[i % (AW+1)] ^ w[2*DW + i % (AW+1)];
    end
endmodule

module bch_dec #(parameter int TAG_W = 7, parameter int HOLD = 0) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 i_valid,
    input  wire  [TAG_W-1:0]    i_tag,
    input  wire  [575:0]        i_code,
    output logic                o_valid,
    output logic [TAG_W-1:0]    o_tag,
    output logic [511:0]        o_data,
    output logic [2:0]          o_ncorr,
    output logic                o_uecc,
    output logic                o_erased
);
    (* keep *) logic [575:0] c;
    logic                    v;
    logic [TAG_W-1:0]        t;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {o_valid, v} <= '0;
        else        {o_valid, v} <= {v, i_valid};
    always_ff @(posedge clk) begin
        {o_tag, t} <= {t, i_tag};
        c          <= i_code;
        o_data     <= c[511:0];
        {o_ncorr, o_uecc, o_erased} <= c[516:512] ^ c[521:517] ^ c[526:522];
    end
endmodule
`default_nettype wire
