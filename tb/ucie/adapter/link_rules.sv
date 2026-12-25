// Rules of FDI and RDI as assertions. fdi_rules checks both layers at one FDI, rdi_rules the adapter at one RDI.
`default_nettype none
module fdi_rules (
    input wire          clk, rst_n,
    input wire          lp_valid, lp_irdy,
    input wire [2047:0] lp_data,
    input wire          pl_trdy, pl_valid, pl_flit_cancel,
    input wire [3:0]    lp_state_req, pl_state_sts,
    input wire          pl_stallreq, lp_stallack, pl_rx_active_req, lp_rx_active_sts
);
    localparam logic [3:0] ST_RESET = 4'h0, ST_ACTIVE = 4'h1, ST_LINKERROR = 4'hA, ST_RETRAIN = 4'hB;
    logic [1:0] ready;                          // two clock edges in reset: before that the registers hold anything
    initial ready = '0;
    always @(posedge clk) if (!rst_n) ready <= {ready[0], 1'b1};
    logic dead;
    assign dead = pl_state_sts == ST_LINKERROR;
    // protocol layer (as in tb/link/d2d_model.sv)
    a_valid_irdy:     assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) lp_valid |-> lp_irdy);
    a_only_active:    assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) lp_valid && !dead |-> pl_state_sts == ST_ACTIVE);
    a_hold:           assert property (@(posedge clk) disable iff (!rst_n || !ready[1])
        lp_valid && !pl_trdy && !pl_stallreq && pl_state_sts == ST_ACTIVE |=> dead || pl_stallreq || (lp_valid && $stable(lp_data)));
    a_quiet_in_stall: assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) lp_stallack |-> !lp_valid);
    a_ack_asked:      assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) $rose(lp_stallack) |-> $past(pl_stallreq));
    // adapter
    a_listening: assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) pl_valid && !dead |-> pl_rx_active_req && lp_rx_active_sts);
    a_cancel:    assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) pl_flit_cancel |-> $past(pl_valid));
    a_trdy:      assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) lp_valid && pl_trdy |-> pl_state_sts == ST_ACTIVE);
    a_rx_up:     assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) $rose(pl_rx_active_req) |-> !$past(lp_rx_active_sts));
    a_rx_down:   assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) $fell(pl_rx_active_req) && !dead |-> $past(lp_rx_active_sts));
    a_stall:     assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) $fell(pl_stallreq) && !dead |-> $past(lp_stallack));
    a_stall2:    assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) $rose(pl_stallreq) |-> !$past(lp_stallack));
    a_to_train:  assert property (@(posedge clk) disable iff (!rst_n || !ready[1])
        $changed(pl_state_sts) && pl_state_sts == ST_RETRAIN |-> $past(pl_state_sts) == ST_ACTIVE && $past(lp_stallack) && $past(pl_stallreq));
    a_to_active: assert property (@(posedge clk) disable iff (!rst_n || !ready[1])
        $changed(pl_state_sts) && pl_state_sts == ST_ACTIVE |-> $past(lp_state_req) == ST_ACTIVE && lp_rx_active_sts && !lp_stallack && !dead);
    a_dead:      assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) dead |=> dead);
    a_codes:     assert property (@(posedge clk) disable iff (!rst_n || !ready[1])
        pl_state_sts == ST_RESET || pl_state_sts == ST_ACTIVE || pl_state_sts == ST_RETRAIN || dead);
endmodule

module rdi_rules (
    input wire          clk, rst_n,
    input wire          lp_valid, lp_irdy,
    input wire [2047:0] lp_data,
    input wire          pl_trdy,
    input wire [3:0]    lp_state_req, pl_state_sts,
    input wire          pl_stallreq, lp_stallack,
    input wire          lp_cfg_vld, pl_cfg_vld, lp_cfg_crd,
    input wire [31:0]   pl_cfg
);
    localparam logic [3:0] ST_RESET = 4'h0, ST_ACTIVE = 4'h1, ST_PMNAK = 4'h3, ST_RETRAIN = 4'hB;
    logic [1:0] ready;                          // two clock edges in reset: before that the registers hold anything
    initial ready = '0;
    always @(posedge clk) if (!rst_n) ready <= {ready[0], 1'b1};
    logic up;                                   // Active.PMNAK is Active: the state after a refused wish for L1 or L2
    assign up = pl_state_sts == ST_ACTIVE || pl_state_sts == ST_PMNAK;
    a_valid_irdy: assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) lp_valid |-> lp_irdy);
    // a flit may be withdrawn when the PHY stops the traffic, not otherwise
    a_hold:       assert property (@(posedge clk) disable iff (!rst_n || !ready[1])
        lp_valid && !pl_trdy && !pl_stallreq && up |=> pl_stallreq || !up || (lp_valid && $stable(lp_data)));
    a_only_active: assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) $rose(lp_valid) |-> $past(up, 2));
    a_quiet:      assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) lp_stallack |-> !lp_valid);
    a_ack_asked:  assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) $rose(lp_stallack) |-> $past(pl_stallreq));
    a_ack_stays:  assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) $fell(lp_stallack) |-> !$past(pl_stallreq));
    a_nop_first:  assert property (@(posedge clk) disable iff (!rst_n || !ready[1])
        $changed(lp_state_req) && lp_state_req == ST_ACTIVE && $past(!up) |-> $past(lp_state_req) == ST_RESET);
    a_codes:      assert property (@(posedge clk) disable iff (!rst_n || !ready[1])
        lp_state_req == ST_RESET || lp_state_req == ST_ACTIVE || lp_state_req == ST_RETRAIN);
    // every packet taken gives one credit back, within a few cycles
    int words, open;
    function automatic logic with_data(input logic [4:0] op);   // HBF specification, table 14
        case (op)
            5'd1, 5'd3, 5'd5, 5'd9, 5'd11, 5'd13, 5'd17, 5'd24, 5'd25, 5'd27: return 1'b1;
            default: return 1'b0;
        endcase
    endfunction
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin words = 0; open = 0; end
        else begin
            if (lp_cfg_crd) open--;
            if (pl_cfg_vld) begin
                if (words == 0) words = with_data(pl_cfg[4:0]) ? 4 : 2;
                words--;
                if (words == 0) open++;
            end
        end
    a_credit:     assert property (@(posedge clk) disable iff (!rst_n || !ready[1]) open >= 0 && open <= 2);
endmodule
`default_nettype wire
