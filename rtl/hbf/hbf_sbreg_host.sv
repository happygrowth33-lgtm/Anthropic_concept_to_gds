// hbf_sbreg_host: the NPU end of hbf_sbreg: register accesses to the base die over the UCIe sideband, one at a time,
// and the interrupt of the channel as a level.
//
// This is all that the NPU needs for the interrupt: irq goes through a synchroniser into its interrupt controller.
//
// If no answer comes, a damaged header may have left the base die in doubt where packets begin (hbf_sbreg_mux). The same write
// once more would not help: small numbers look like headers with data, too, so each of them swallows the next packet.
// Therefore a message without data and without a meaning follows, and the next access finds everything in order. In the
// other direction the interrupt does the same, it is repeated all the time.
`default_nettype none
module hbf_sbreg_host
    import hbf_sbreg_pkg::*;
#(
    parameter int LIMIT = 8_000_000                     // cycles without a completion until the access is given up: 8 ms (UCIe)
) (
    input  wire                     clk,                // clock of the RDI
    input  wire                     rst_n,              // alive before the main link and while adapter and link are reset
    input  wire                     adp_on,             // the adapter of this side is connected; in clk

    // adapter of this side, its sideband words at the RDI
    input  wire  [31:0]             a_lp_cfg,
    input  wire                     a_lp_cfg_vld,
    output logic                    a_pl_cfg_crd,
    output logic [31:0]             a_pl_cfg,
    output logic                    a_pl_cfg_vld,
    input  wire                     a_lp_cfg_crd,
    // PHY
    output logic [31:0]             r_lp_cfg,
    output logic                    r_lp_cfg_vld,
    input  wire                     r_pl_cfg_crd,
    input  wire  [31:0]             r_pl_cfg,
    input  wire                     r_pl_cfg_vld,
    output logic                    r_lp_cfg_crd,

    // accesses
    input  wire                     q_valid,
    output logic                    q_ready,
    input  wire                     q_we,
    input  wire                     q_mmio,             // 0: always-on register (5.9.1), 1: MMIO register (5.9.2)
    input  wire                     q_wide,             // 64 bits
    input  wire  [19:0]             q_addr,             // byte offset
    input  wire  [63:0]             q_wdata,            // 32 bits: low half
    output logic                    p_valid,            // one cycle, exactly once per access
    output logic [2:0]              p_status,           // SC_* of hbf_sbreg_pkg
    output logic [63:0]             p_rdata,            // 0 for writes and failures

    output logic                    irq,                // level, as the base die has reported it last
    output logic                    irq_seen            // a report came in this cycle, also without a change
);
    localparam int LIM_W = $clog2(LIMIT + 1);
    typedef enum logic [1:0] {H_IDLE, H_SEND, H_WAIT, H_ORDER} state_t;
    state_t           st;
    logic             t_valid, t_done, x_valid, sound, mine, is_irq;
    logic [63:0]      t_head, t_data, x_head, x_data;
    logic [LIM_W-1:0] lim;
    logic [4:0]       tag;                              // a new one for each access: a late completion finds no owner
    logic             we, mmio, wide;
    logic [19:0]      addr;
    logic [63:0]      wdata;
    sb_hdr_t          q, x, none;

    hbf_sbreg_mux u_mux (.clk, .rst_n, .adp_on, .a_lp_cfg, .a_lp_cfg_vld, .a_pl_cfg_crd, .a_pl_cfg, .a_pl_cfg_vld, .a_lp_cfg_crd,
        .r_lp_cfg, .r_lp_cfg_vld, .r_pl_cfg_crd, .r_pl_cfg, .r_pl_cfg_vld, .r_lp_cfg_crd,
        .t_valid, .t_head, .t_data, .t_done, .x_valid, .x_head, .x_data, .x_pop(x_valid), .x_bad());

    assign q_ready = st == H_IDLE;
    assign t_valid = st == H_SEND || st == H_ORDER;
    assign x       = x_head;
    assign sound   = x_valid && sb_data_ok(x_head, x_data);
    assign is_irq  = sound && x.op == SB_MSG;           // the only message that arrives here
    assign mine    = sound && sb_is_cpl(x.op) && x.tag == tag && st != H_IDLE;
    always_comb begin
        q      = '0;
        q.op   = {1'b0, wide, !mmio, 1'b0, we};
        q.be   = wide ? 8'hFF : 8'h0F;
        q.tag  = tag;
        q.src  = SB_SRC_D2D;
        q.dst  = SB_DST_REQ;
        q.addr = {SB_SPACE, addr};
        none      = '0;
        none.op   = SB_MSG;
        none.be   = SB_VENDOR;
        none.src  = SB_SRC_D2D;
        none.dst  = SB_DST_CPL;
        none.addr = 24'(SB_SUB_NONE);
        t_head = st == H_ORDER ? none : q;
        t_data = st == H_ORDER ? '0 : wdata;
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st <= H_IDLE; lim <= '0; tag <= '0; p_valid <= 1'b0; irq <= 1'b0; irq_seen <= 1'b0;
        end else begin
            p_valid  <= 1'b0;
            irq_seen <= is_irq;
            if (is_irq) irq <= x.addr[8];
            lim <= st == H_IDLE ? '0 : lim + 1'b1;
            case (st)
                H_IDLE: if (q_valid) begin
                    st  <= H_SEND;
                    tag <= tag + 1'b1;
                end
                H_SEND:  if (t_done) st <= H_WAIT;
                H_ORDER: if (t_done) st <= H_IDLE;
                default: ;
            endcase
            // Not while the request still stands before the PHY: it cannot be taken back.
            if (st == H_WAIT && (mine || lim == LIM_W'(LIMIT))) begin
                st      <= mine ? H_IDLE : H_ORDER;
                p_valid <= 1'b1;
            end else if (lim == LIM_W'(LIMIT)) lim <= lim;
        end
    always_ff @(posedge clk) begin
        if (st == H_IDLE) begin
            {we, mmio, wide, addr} <= {q_we, q_mmio, q_wide, q_addr};
            wdata                  <= !q_we ? '0 : q_wide ? q_wdata : {32'd0, q_wdata[31:0]};
        end
        p_status <= mine ? x.addr[2:0] : SC_TIME;
        p_rdata  <= mine && x.addr[2:0] == SC_OK ? x_data : '0;
    end
endmodule
`default_nettype wire
