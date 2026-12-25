// prot_model: a protocol layer at the FDI, as small as the rules of the interface allow.
//
// Bring-up, stall, Retrain and LinkError as AOU_FDI_BRINGUP_CTRL and AOU_TX_FDI_IF do them, but every answer may
// take up to cfg_slow cycles longer, and as long as `hold` is high there is none. Sends flits of random content (or of a few extreme patterns), cfg_rate per
// 1000 cycles, while `send` is high and until `limit` flits are accepted. The bytes that belong to the adapter are filled
// with garbage on purpose.
`default_nettype none
module prot_model (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          start,                 // may ask for the link (otherwise only pl_clk_req wakes it)
    input  wire  [7:0]   cfg_slow,
    input  wire          hold,
    input  wire  [9:0]   cfg_rate,
    input  wire          send,
    input  wire  [31:0]  limit,
    input  wire          do_linkerror,
    input  wire          do_retrain,            // ask for a Retrain over lp_state_req

    output logic         lp_valid,
    output logic         lp_irdy,
    output logic [2047:0] lp_data,
    input  wire          pl_trdy,
    output logic [3:0]   lp_state_req,
    input  wire  [3:0]   pl_state_sts,
    input  wire          pl_stallreq,
    output logic         lp_stallack,
    input  wire          pl_inband_pres,
    input  wire          pl_clk_req,
    output logic         lp_clk_ack,
    output logic         lp_wake_req,
    input  wire          pl_wake_ack,
    input  wire          pl_rx_active_req,
    output logic         lp_rx_active_sts,
    output logic         lp_linkerror,
    output logic [31:0]  n_sent                 // accepted
);
    localparam logic [3:0] ST_RESET = 4'h0, ST_ACTIVE = 4'h1, ST_LINKERROR = 4'hA, ST_RETRAIN = 4'hB;
    typedef enum logic [2:0] {S_RESET, S_WAIT, S_WAKE, S_REQ, S_ACTIVE, S_RETRAIN, S_ERROR} state_t;
    state_t st;
    int     nap;                                // cycles until the answer
    logic   stall_q, have, nop, train;
    logic [2047:0] d;

    function automatic logic [2047:0] content();
        case ($urandom_range(15))
            0: content = '0;
            1: content = '1;
            2: content = {256{8'(n_sent)}};
            default: for (int i = 0; i < 64; i++) content[32 * i +: 32] = $urandom();
        endcase
        for (int h = 0; h < 2; h++) content[1024 * h + 1008 +: 16] = 16'($urandom());
        content[15:0] = 16'($urandom()) | 16'h00C0;
    endfunction

    assign lp_valid = have && pl_state_sts == ST_ACTIVE && !stall_q && !lp_stallack;
    assign lp_irdy  = pl_state_sts != ST_RESET && !lp_stallack;
    assign lp_data  = d;

    // what asks for an answer
    logic   stall, open, shut, wake, ask, due, seen, go;
    assign stall = stall_q && pl_stallreq && !lp_stallack;
    assign open  = pl_rx_active_req && !lp_rx_active_sts && st != S_RESET && st != S_ERROR;
    assign shut  = !pl_rx_active_req && lp_rx_active_sts;
    assign wake  = st == S_WAIT && (start || pl_clk_req);
    assign ask   = st == S_WAKE && pl_wake_ack;
    assign due   = stall || open || shut || wake || ask;
    assign go    = due && !hold && (cfg_slow == '0 || (seen && nap == 0));

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st <= S_RESET; nap <= 0; seen <= 1'b0; stall_q <= 1'b0; have <= 1'b0; nop <= 1'b0; train <= 1'b0; n_sent <= '0;
            {lp_stallack, lp_clk_ack, lp_wake_req, lp_rx_active_sts, lp_linkerror} <= '0;
        end else begin
            lp_clk_ack <= pl_clk_req;
            stall_q    <= pl_stallreq;
            nop        <= st == S_RETRAIN;
            if (do_retrain) train <= 1'b1;
            if (pl_state_sts != ST_ACTIVE) train <= 1'b0;
            seen <= due && !go;
            if (due && !seen)  nap <= int'($urandom_range(32'(cfg_slow)));
            else if (nap != 0) nap <= nap - 1;
            if (go && stall) lp_stallack      <= 1'b1;
            if (go && open)  lp_rx_active_sts <= 1'b1;
            if (go && shut)  lp_rx_active_sts <= 1'b0;
            if (!pl_stallreq) lp_stallack <= 1'b0;
            // next flit
            if (lp_valid && pl_trdy) begin
                have   <= 1'b0;
                n_sent <= n_sent + 1;
            end
            if ((!have || (lp_valid && pl_trdy)) && send && n_sent + 32'(lp_valid && pl_trdy) < limit && $urandom_range(999) < 32'(cfg_rate)) begin
                have <= 1'b1;
                d    <= content();
            end
            case (st)
                S_RESET:   if (pl_state_sts == ST_RESET && pl_inband_pres) st <= S_WAIT;
                S_WAIT:    if (go && wake) begin lp_wake_req <= 1'b1; st <= S_WAKE; end
                S_WAKE:    if (go && ask) st <= S_REQ;
                S_REQ:     if (pl_state_sts == ST_ACTIVE && pl_rx_active_req) st <= S_ACTIVE;
                S_ACTIVE:  if (pl_state_sts == ST_RETRAIN) st <= S_RETRAIN;
                S_RETRAIN: if (pl_state_sts == ST_ACTIVE)  st <= S_ACTIVE;
                default: ;
            endcase
            if (do_linkerror) begin lp_linkerror <= 1'b1; st <= S_ERROR; end
            if (pl_state_sts == ST_LINKERROR) begin lp_linkerror <= 1'b0; lp_wake_req <= 1'b0; st <= S_ERROR; end
        end
    always_comb
        case (st)
            S_REQ, S_ACTIVE: lp_state_req = train ? ST_RETRAIN : ST_ACTIVE;
            S_RETRAIN:       lp_state_req = nop ? ST_ACTIVE : ST_RESET;
            default:         lp_state_req = ST_RESET;
        endcase
endmodule
`default_nettype wire
