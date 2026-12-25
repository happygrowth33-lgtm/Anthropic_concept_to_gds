// hbf_wr_fw: a read asked for a page that waits in the write path. What has come in of it goes to the page buffer
// that the read path keeps for it, 32 pairs of beats in order; a beat that has not come in is marked (fw_there = 0) and
// gets 0xA (5.4.3).
//
// The list of beats that have come in is read once at the start: a beat that arrives later is reported as missing, even
// if its data would already be there. The data memory is only read when hbf_wr_ld does not need it.
`default_nettype none
module hbf_wr_fw
    import hbf_pkg::*;
#(
    parameter int PL_LG = 7,
    parameter int UN_LG = 6,
    parameter int RL    = 1                 // cycles from dm_re to dm_rdata, 1 to 3
) (
    input  wire                         clk,
    input  wire                         rst_n,
    output logic                        idle,

    input  wire                         fq_valid,       // at most one per page buffer is under way
    input  wire  [UN_LG-1:0]            fq_unit,
    input  wire  [PL_LG:0]              fq_tag,
    output logic                        fd_valid,       // one cycle: the data of this unit are no longer needed
    output logic [UN_LG-1:0]            fd_unit,

    // list of requests
    output logic                        fr_we,
    output logic [PL_LG:0]              fr_waddr,
    output logic [UN_LG+PL_LG:0]        fr_wdata,
    output logic                        fr_re,
    output logic [PL_LG:0]              fr_raddr,
    input  wire  [UN_LG+PL_LG:0]        fr_rdata,
    // beats that have come in, one bit each; ar_wr: hbf_wr_dir writes the word of ar_wunit in this cycle
    output logic                        ar_re,
    output logic [UN_LG-1:0]            ar_raddr,
    input  wire  [63:0]                 ar_rdata,
    input  wire                         ar_wr,
    input  wire  [UN_LG-1:0]            ar_wunit,
    // data memory
    input  wire                         dm_busy,
    output logic                        dm_re,
    output logic [UN_LG+4:0]            dm_raddr,
    input  wire  [1:0][511:0]           dm_rdata,

    // read path
    output logic                        fw_valid,
    input  wire                         fw_ready,
    output logic [PL_LG:0]              fw_tag,
    output logic [4:0]                  fw_pair,
    output logic [1:0]                  fw_there,
    output logic [1:0][511:0]           fw_data
);
    typedef enum logic [2:0] {F_IDLE, F_GET, F_HEAD, F_MASK, F_LIST, F_RUN} st_t;
    st_t                    st;
    logic [PL_LG+1:0]       n;                          // requests that wait
    logic [PL_LG:0]         wp, rp;
    logic [UN_LG-1:0]       unit;
    logic [PL_LG:0]         tag;
    logic [63:0]            mask;
    logic [4:0]             pair;
    logic [RL-1:0]          rd, rd_last;                // reads of the data memory in the last cycles, one at a time
    logic                   next;
    assign fr_we    = fq_valid;
    assign fr_waddr = wp;
    assign fr_wdata = {fq_unit, fq_tag};
    assign fr_re    = st == F_GET;
    assign fr_raddr = rp;
    assign ar_re    = st == F_MASK && !(ar_wr && ar_wunit == unit);
    assign ar_raddr = unit;
    // the next pair is read when the output is empty, or is being emptied and no other pair is on its way there
    assign next     = st == F_RUN && rd == '0 && (!fw_valid || fw_ready) && !dm_busy;
    assign dm_re    = next;
    assign dm_raddr = {unit, pair};
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st       <= F_IDLE;
            n        <= '0;
            wp       <= '0;
            rp       <= '0;
            pair     <= '0;
            rd       <= '0;
            rd_last  <= '0;
            fw_valid <= 1'b0;
            fd_valid <= 1'b0;
        end else begin
            if (fq_valid) wp <= wp + 1'b1;
            if (fr_re)    rp <= rp + 1'b1;
            if (fq_valid != fr_re) n <= fq_valid ? n + 1'b1 : n - 1'b1;
            case (st)
            F_IDLE:  if (n != '0) st <= F_GET;
            F_GET:   st <= F_HEAD;
            F_HEAD:  st <= F_MASK;
            F_MASK:  if (ar_re) st <= F_LIST;
            F_LIST:  st <= F_RUN;
            F_RUN:   if (next && pair == 5'd31) st <= F_IDLE;
            default: st <= F_IDLE;
            endcase
            if (next) pair <= pair + 1'b1;
            rd      <= RL'({rd, next});
            rd_last <= RL'({rd_last, next && pair == 5'd31});
            if (rd[RL-1])      fw_valid <= 1'b1;
            else if (fw_ready) fw_valid <= 1'b0;
            fd_valid <= rd_last[RL-1];                        // the last pair is in the output register
        end
    always_ff @(posedge clk) begin
        if (st == F_HEAD) {unit, tag} <= fr_rdata;
        if (st == F_LIST) mask <= ar_rdata;
        if (rd[RL-1]) begin
            fw_data  <= dm_rdata;
            fw_there <= mask[1:0];
            fw_pair  <= pair - 1'b1;
            fw_tag   <= tag;
            mask     <= mask >> 2;
        end
        if (rd_last[RL-1]) fd_unit <= unit;
    end
    assign idle = st == F_IDLE && n == '0 && !fw_valid && rd == '0;

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_list: assert property (@(posedge clk) disable iff (!rst_n) fq_valid |-> !n[PL_LG+1] || fr_re) else $error("list ran over");
    a_hold: assert property (@(posedge clk) disable iff (!rst_n) fw_valid && !fw_ready |=> fw_valid && $stable({fw_tag, fw_pair, fw_there, fw_data}));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
