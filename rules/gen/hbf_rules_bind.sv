// Written by rules/gen.py from rules/*.toml. Changes belong there, not here.
// The rules of kind `invariant` as assertions. Compile this file behind the modules. A module that is not in the build is left out with the
// macro WITHOUT_<MODULE>; without it the tool stops, so that no rule gets lost in silence. With FORMAL the file has only what a proof needs;
// with RULES_GO_ON a simulation counts broken rules and goes on (rules/run.py does it so and fails at the end).
`default_nettype none
/* verilator lint_off DECLFILENAME */
/* verilator lint_off MULTITOP */
/* verilator lint_off SYNCASYNCNET */
/* verilator lint_off UNUSEDSIGNAL */

// `when_` now means `then_` AFTER cycles later, unless a reset lies between
module rule_check #(parameter ID = "", parameter int AFTER = 0) (input wire clk, input wire off, input wire when_, input wire then_);
    logic due;                                  // the rule has something to say in this cycle
    generate
        if (AFTER == 0) begin : g_now
            assign due = when_ && !off;
        end else begin : g_later
            logic [AFTER:1] was;
            initial was = '0;
            always_ff @(posedge clk) was <= off ? '0 : AFTER'({was, when_});
            assign due = was[AFTER] && !off;
        end
    endgenerate
    rule_count #(.ID(ID)) u_count (.clk(clk), .due(due), .good(then_));
endmodule

// `v` stays as it is as long as `hold` is true, unless `free`
module rule_keep #(parameter ID = "", parameter int W = 1) (input wire clk, input wire off, input wire hold, input wire free, input wire [W-1:0] v);
    logic         held;
    logic [W-1:0] was;
    initial held = 1'b0;
    always_ff @(posedge clk) begin
        held <= hold && !free && !off;
        was  <= v;
    end
    rule_count #(.ID(ID)) u_count (.clk(clk), .due(held && !off && !free), .good(v == was));
endmodule

// A rule that never had anything to say has proved nothing: in a simulation its last line tells how often it was asked and how often it was broken.
module rule_count #(parameter ID = "") (input wire clk, input wire due, input wire good);
`ifdef FORMAL
    always @(posedge clk) if (due) assert (good);
`else
    int unsigned seen, broken;
    initial begin
        seen   = 0;
        broken = 0;
    end
    always @(posedge clk) if (due) begin
        seen <= seen + 1;
        if (!good) begin
            broken <= broken + 1;
            if (broken < 3) $display("RULE %s is broken at %0t in %m", ID, $time);
        end
`ifndef RULES_GO_ON
        a_rule: assert (good) else $error("rule %s is broken", ID);
`endif
    end
    final $display("RULE %s %0d %0d", ID, seen, broken);
`endif
endmodule

`ifndef WITHOUT_HBF_CSR_REGS
// Without the key, or with the reserved type 3, a write to BUCR starts nothing. [5.9.2.5, l. 3111-3115; decision 12:43]
bind hbf_csr_regs rule_check #(.ID("reset_needs_the_key"), .AFTER(1)) r_reset_needs_the_key (.clk(clk), .off(!rst_n), .when_(rg_wdata[31:8] != 24'h484246 || rg_wdata[1:0] == 2'd3), .then_(!rb_go));
// The write path is never told to take 0 pages or more than 64. [11.5.2.4, l. 5158; review 2.5]
bind hbf_csr_regs rule_check #(.ID("units_stay_in_range"), .AFTER(0)) r_units_stay_in_range (.clk(clk), .off(!rst_n), .when_(1'b1), .then_(cfg_max_units != '0 && cfg_max_units <= 8'd64));
// The host cannot forbid all programs or all erases: 0 is refused. [plan 3.5, WRCFG]
bind hbf_csr_regs rule_check #(.ID("planes_may_always_write"), .AFTER(0)) r_planes_may_always_write (.clk(clk), .off(!rst_n), .when_(1'b1), .then_(cfg_max_prog != '0 && cfg_max_erase != '0));
// Wear levelling is always one of the two modes that the specification names. [5.9.2.3, l. 3067-3072]
bind hbf_csr_regs rule_check #(.ID("wear_levelling_known"), .AFTER(0)) r_wear_levelling_known (.clk(clk), .off(!rst_n), .when_(1'b1), .then_(cfg_wls == 2'd1 || cfg_wls == 2'd2));
// LOCKOUT falls only when the power has been off, through every reset. [8.3.4, l. 3766-3770; decision R4; review 2.9c]
bind hbf_csr_regs rule_check #(.ID("lockout_stays"), .AFTER(1)) r_lockout_stays (.clk(clk), .off(1'b0), .when_(lockout && !(fresh && cold)), .then_(lockout));
`endif

`ifndef WITHOUT_HBF_CSR
// The settings of the read path change only after 16 cycles in a row without a flash command under way and with an idle read path. [decision 08:38;
// review 1.13]
bind hbf_csr rule_keep #(.ID("read_settings_stand_still"), .W($bits({cfg_retry_host, cfg_max_lvl, cfg_cecc_thr, cfg_batch_wait}))) r_read_settings_stand_still (.clk(clk), .off(!rst_n), .hold(!(cfg_ask && cfg_n == 5'd15)), .free(1'b0), .v({cfg_retry_host, cfg_max_lvl, cfg_cecc_thr, cfg_batch_wait}));
// The type of a reset does not change while it is asked for. [5.9.2.5, l. 3117-3121]
bind hbf_csr rule_keep #(.ID("reset_type_stands_still"), .W($bits(rst_type))) r_reset_type_stands_still (.clk(clk), .off(!rst_n), .hold(rst_req), .free(1'b0), .v(rst_type));
`endif

`ifndef WITHOUT_HBF_ROUTE
// Only commands of type 00 reach the read and the write path. [table 8, l. 1378-1387]
bind hbf_route rule_check #(.ID("flash_gets_only_flash"), .AFTER(0)) r_flash_gets_only_flash_0 (.clk(clk), .off(!rst_n), .when_(f_ar_valid[0] || f_aw_valid[0]), .then_((!f_ar_valid[0] || f_ar_user[0][1:0] == 2'd0) && (!f_aw_valid[0] || f_aw_user[0][1:0] == 2'd0)));
bind hbf_route rule_check #(.ID("flash_gets_only_flash"), .AFTER(0)) r_flash_gets_only_flash_1 (.clk(clk), .off(!rst_n), .when_(f_ar_valid[1] || f_aw_valid[1]), .then_((!f_ar_valid[1] || f_ar_user[1][1:0] == 2'd0) && (!f_aw_valid[1] || f_aw_user[1][1:0] == 2'd0)));
bind hbf_route rule_check #(.ID("flash_gets_only_flash"), .AFTER(0)) r_flash_gets_only_flash_2 (.clk(clk), .off(!rst_n), .when_(f_ar_valid[2] || f_aw_valid[2]), .then_((!f_ar_valid[2] || f_ar_user[2][1:0] == 2'd0) && (!f_aw_valid[2] || f_aw_user[2][1:0] == 2'd0)));
bind hbf_route rule_check #(.ID("flash_gets_only_flash"), .AFTER(0)) r_flash_gets_only_flash_3 (.clk(clk), .off(!rst_n), .when_(f_ar_valid[3] || f_aw_valid[3]), .then_((!f_ar_valid[3] || f_ar_user[3][1:0] == 2'd0) && (!f_aw_valid[3] || f_aw_user[3][1:0] == 2'd0)));
// While the channel is off or in severe throttling, no new command goes to flash; an offer made before stands until it is taken. [table 12, l.
// 2320-2330, l. 2393-2411; decision T5]
bind hbf_route rule_check #(.ID("closed_means_closed"), .AFTER(1)) r_closed_means_closed_0 (.clk(clk), .off(!rst_n), .when_(!ok && !f_ar_valid[0] && !f_aw_valid[0]), .then_(ok || !f_ar_valid[0] && !f_aw_valid[0]));
bind hbf_route rule_check #(.ID("closed_means_closed"), .AFTER(1)) r_closed_means_closed_1 (.clk(clk), .off(!rst_n), .when_(!ok && !f_ar_valid[1] && !f_aw_valid[1]), .then_(ok || !f_ar_valid[1] && !f_aw_valid[1]));
bind hbf_route rule_check #(.ID("closed_means_closed"), .AFTER(1)) r_closed_means_closed_2 (.clk(clk), .off(!rst_n), .when_(!ok && !f_ar_valid[2] && !f_aw_valid[2]), .then_(ok || !f_ar_valid[2] && !f_aw_valid[2]));
bind hbf_route rule_check #(.ID("closed_means_closed"), .AFTER(1)) r_closed_means_closed_3 (.clk(clk), .off(!rst_n), .when_(!ok && !f_ar_valid[3] && !f_aw_valid[3]), .then_(ok || !f_ar_valid[3] && !f_aw_valid[3]));
// A beat for the host does not change before it is taken, unless the link is lost. [AXI: a valid beat stands until it is taken]
bind hbf_route rule_keep #(.ID("read_answers_stand"), .W($bits({r_valid[0], r_id[0], r_resp[0], r_last[0], r_user[0], r_data[0]}))) r_read_answers_stand_0 (.clk(clk), .off(!rst_n), .hold(r_valid[0] && !r_ready[0]), .free(flushing), .v({r_valid[0], r_id[0], r_resp[0], r_last[0], r_user[0], r_data[0]}));
bind hbf_route rule_keep #(.ID("read_answers_stand"), .W($bits({r_valid[1], r_id[1], r_resp[1], r_last[1], r_user[1], r_data[1]}))) r_read_answers_stand_1 (.clk(clk), .off(!rst_n), .hold(r_valid[1] && !r_ready[1]), .free(flushing), .v({r_valid[1], r_id[1], r_resp[1], r_last[1], r_user[1], r_data[1]}));
bind hbf_route rule_keep #(.ID("read_answers_stand"), .W($bits({r_valid[2], r_id[2], r_resp[2], r_last[2], r_user[2], r_data[2]}))) r_read_answers_stand_2 (.clk(clk), .off(!rst_n), .hold(r_valid[2] && !r_ready[2]), .free(flushing), .v({r_valid[2], r_id[2], r_resp[2], r_last[2], r_user[2], r_data[2]}));
bind hbf_route rule_keep #(.ID("read_answers_stand"), .W($bits({r_valid[3], r_id[3], r_resp[3], r_last[3], r_user[3], r_data[3]}))) r_read_answers_stand_3 (.clk(clk), .off(!rst_n), .hold(r_valid[3] && !r_ready[3]), .free(flushing), .v({r_valid[3], r_id[3], r_resp[3], r_last[3], r_user[3], r_data[3]}));
// An answer to a write does not change before it is taken, unless the link is lost. [AXI: a valid answer stands until it is taken]
bind hbf_route rule_keep #(.ID("write_answers_stand"), .W($bits({b_valid[0], b_id[0], b_resp[0], b_user[0]}))) r_write_answers_stand_0 (.clk(clk), .off(!rst_n), .hold(b_valid[0] && !b_ready[0]), .free(flushing), .v({b_valid[0], b_id[0], b_resp[0], b_user[0]}));
bind hbf_route rule_keep #(.ID("write_answers_stand"), .W($bits({b_valid[1], b_id[1], b_resp[1], b_user[1]}))) r_write_answers_stand_1 (.clk(clk), .off(!rst_n), .hold(b_valid[1] && !b_ready[1]), .free(flushing), .v({b_valid[1], b_id[1], b_resp[1], b_user[1]}));
bind hbf_route rule_keep #(.ID("write_answers_stand"), .W($bits({b_valid[2], b_id[2], b_resp[2], b_user[2]}))) r_write_answers_stand_2 (.clk(clk), .off(!rst_n), .hold(b_valid[2] && !b_ready[2]), .free(flushing), .v({b_valid[2], b_id[2], b_resp[2], b_user[2]}));
bind hbf_route rule_keep #(.ID("write_answers_stand"), .W($bits({b_valid[3], b_id[3], b_resp[3], b_user[3]}))) r_write_answers_stand_3 (.clk(clk), .off(!rst_n), .hold(b_valid[3] && !b_ready[3]), .free(flushing), .v({b_valid[3], b_id[3], b_resp[3], b_user[3]}));
// A flush shows no answers, and it ends only when none from before is left. [decision D11; review 1.12]
bind hbf_route rule_check #(.ID("flush_ends_empty"), .AFTER(1)) r_flush_ends_empty_0 (.clk(clk), .off(!rst_n), .when_(flushing), .then_(flushing && !r_valid[0] && !b_valid[0] || r_valid == '0 && b_valid == '0));
bind hbf_route rule_check #(.ID("flush_ends_empty"), .AFTER(1)) r_flush_ends_empty_1 (.clk(clk), .off(!rst_n), .when_(flushing), .then_(flushing && !r_valid[1] && !b_valid[1] || r_valid == '0 && b_valid == '0));
bind hbf_route rule_check #(.ID("flush_ends_empty"), .AFTER(1)) r_flush_ends_empty_2 (.clk(clk), .off(!rst_n), .when_(flushing), .then_(flushing && !r_valid[2] && !b_valid[2] || r_valid == '0 && b_valid == '0));
bind hbf_route rule_check #(.ID("flush_ends_empty"), .AFTER(1)) r_flush_ends_empty_3 (.clk(clk), .off(!rst_n), .when_(flushing), .then_(flushing && !r_valid[3] && !b_valid[3] || r_valid == '0 && b_valid == '0));
`endif

`ifndef WITHOUT_HBF_RD_CORE
// The read path answers only with codes of the table; 0x2 comes from hbf_route alone. [table 12, l. 2316-2421]
bind hbf_rd_core rule_check #(.ID("read_status_known"), .AFTER(0)) r_read_status_known_0 (.clk(clk), .off(!rst_n), .when_(r_valid[0]), .then_(r_user[0][5:2] <= 4'hA && r_user[0][5:2] != 4'h2));
bind hbf_rd_core rule_check #(.ID("read_status_known"), .AFTER(0)) r_read_status_known_1 (.clk(clk), .off(!rst_n), .when_(r_valid[1]), .then_(r_user[1][5:2] <= 4'hA && r_user[1][5:2] != 4'h2));
bind hbf_rd_core rule_check #(.ID("read_status_known"), .AFTER(0)) r_read_status_known_2 (.clk(clk), .off(!rst_n), .when_(r_valid[2]), .then_(r_user[2][5:2] <= 4'hA && r_user[2][5:2] != 4'h2));
bind hbf_rd_core rule_check #(.ID("read_status_known"), .AFTER(0)) r_read_status_known_3 (.clk(clk), .off(!rst_n), .when_(r_valid[3]), .then_(r_user[3][5:2] <= 4'hA && r_user[3][5:2] != 4'h2));
// RRESP is an error exactly when the status is neither 0x0 nor 0x5. [table 12; table 10, l. 2113]
bind hbf_rd_core rule_check #(.ID("read_error_response"), .AFTER(0)) r_read_error_response_0 (.clk(clk), .off(!rst_n), .when_(r_valid[0]), .then_((r_resp[0] != 3'd0) == (r_user[0][5:2] != 4'h0 && r_user[0][5:2] != 4'h5)));
bind hbf_rd_core rule_check #(.ID("read_error_response"), .AFTER(0)) r_read_error_response_1 (.clk(clk), .off(!rst_n), .when_(r_valid[1]), .then_((r_resp[1] != 3'd0) == (r_user[1][5:2] != 4'h0 && r_user[1][5:2] != 4'h5)));
bind hbf_rd_core rule_check #(.ID("read_error_response"), .AFTER(0)) r_read_error_response_2 (.clk(clk), .off(!rst_n), .when_(r_valid[2]), .then_((r_resp[2] != 3'd0) == (r_user[2][5:2] != 4'h0 && r_user[2][5:2] != 4'h5)));
bind hbf_rd_core rule_check #(.ID("read_error_response"), .AFTER(0)) r_read_error_response_3 (.clk(clk), .off(!rst_n), .when_(r_valid[3]), .then_((r_resp[3] != 3'd0) == (r_user[3][5:2] != 4'h0 && r_user[3][5:2] != 4'h5)));
`endif

`ifndef WITHOUT_HBF_WR_CORE
// The write path answers only with codes of the table and with 0xD of our own. [table 13, l. 2433-2547; decision T5]
bind hbf_wr_core rule_check #(.ID("write_status_known"), .AFTER(0)) r_write_status_known_0 (.clk(clk), .off(!rst_n), .when_(b_valid[0]), .then_(b_user[0][5:2] <= 4'h9 || b_user[0][5:2] == 4'hD));
bind hbf_wr_core rule_check #(.ID("write_status_known"), .AFTER(0)) r_write_status_known_1 (.clk(clk), .off(!rst_n), .when_(b_valid[1]), .then_(b_user[1][5:2] <= 4'h9 || b_user[1][5:2] == 4'hD));
bind hbf_wr_core rule_check #(.ID("write_status_known"), .AFTER(0)) r_write_status_known_2 (.clk(clk), .off(!rst_n), .when_(b_valid[2]), .then_(b_user[2][5:2] <= 4'h9 || b_user[2][5:2] == 4'hD));
bind hbf_wr_core rule_check #(.ID("write_status_known"), .AFTER(0)) r_write_status_known_3 (.clk(clk), .off(!rst_n), .when_(b_valid[3]), .then_(b_user[3][5:2] <= 4'h9 || b_user[3][5:2] == 4'hD));
// BRESP is an error exactly when the status is not 0x0. [table 13; table 10, l. 2126]
bind hbf_wr_core rule_check #(.ID("write_error_response"), .AFTER(0)) r_write_error_response_0 (.clk(clk), .off(!rst_n), .when_(b_valid[0]), .then_((b_resp[0] != 3'd0) == (b_user[0][5:2] != 4'h0)));
bind hbf_wr_core rule_check #(.ID("write_error_response"), .AFTER(0)) r_write_error_response_1 (.clk(clk), .off(!rst_n), .when_(b_valid[1]), .then_((b_resp[1] != 3'd0) == (b_user[1][5:2] != 4'h0)));
bind hbf_wr_core rule_check #(.ID("write_error_response"), .AFTER(0)) r_write_error_response_2 (.clk(clk), .off(!rst_n), .when_(b_valid[2]), .then_((b_resp[2] != 3'd0) == (b_user[2][5:2] != 4'h0)));
bind hbf_wr_core rule_check #(.ID("write_error_response"), .AFTER(0)) r_write_error_response_3 (.clk(clk), .off(!rst_n), .when_(b_valid[3]), .then_((b_resp[3] != 3'd0) == (b_user[3][5:2] != 4'h0)));
`endif

`ifndef WITHOUT_HBF_THERM
// At the severe threshold the channel is closed two cycles later. [table 34, l. 4642-4655; figure 36; decision S1]
bind hbf_therm rule_check #(.ID("severe_from_stt"), .AFTER(2)) r_severe_from_stt (.clk(clk), .off(!rst_n), .when_(cfg_tttemp[23] && st_tj >= 8'd120 + 8'(cfg_tttemp[22:16])), .then_(severe));
// At the temperature of THCFG.SHUT the channel shuts down two cycles later. [table 34, l. 4642-4655]
bind hbf_therm rule_check #(.ID("shutdown_at_the_limit"), .AFTER(2)) r_shutdown_at_the_limit (.clk(clk), .off(!rst_n), .when_(cfg_shut != '0 && st_tj >= cfg_shut), .then_(shutdown));
// Only a reset ends a shutdown; until then the channel stays closed. [table 34, l. 4655]
bind hbf_therm rule_check #(.ID("shutdown_is_final"), .AFTER(1)) r_shutdown_is_final (.clk(clk), .off(!rst_n), .when_(shutdown), .then_(shutdown && severe));
// Once the start is over, CATTRIP is high in severe throttling and in a shutdown, also while the channel stops. [table 34; 7.4, note, l. 3607; review
// 2.4]
bind hbf_therm rule_check #(.ID("cattrip_with_severe"), .AFTER(1)) r_cattrip_with_severe (.clk(clk), .off(!rst_n), .when_(severe && awake), .then_(cattrip));
// CATTRIP is low in all other states and before the start is over. [table 34; 7.4, note, l. 3607]
bind hbf_therm rule_check #(.ID("cattrip_only_with_severe"), .AFTER(1)) r_cattrip_only_with_severe (.clk(clk), .off(!rst_n), .when_(!severe || !awake), .then_(!cattrip));
// An event of the heat control does not change before the log has taken it. [plan, events]
bind hbf_therm rule_keep #(.ID("heat_event_stands"), .W($bits({he_valid, he_event}))) r_heat_event_stands (.clk(clk), .off(!rst_n), .hold(he_valid && !he_ready), .free(1'b0), .v({he_valid, he_event}));
`endif

`ifndef WITHOUT_HBF_AON
// The pin CATTRIP stays low until the start of the stack is over. [7.4, note, l. 3607]
bind hbf_aon rule_check #(.ID("cattrip_pin_waits"), .AFTER(1)) r_cattrip_pin_waits (.clk(clk), .off(!rst_n), .when_(!booted), .then_(!cattrip));
`endif

`ifndef WITHOUT_UCIE_ADAPTER_RX
// An acknowledgement never names flit 0. [UCIe, retry; review 3.1]
bind ucie_adapter_rx rule_check #(.ID("ack_never_zero"), .AFTER(0)) r_ack_never_zero (.clk(clk), .off(!rst_n), .when_(ack_v), .then_(ack_num != 8'd0));
// The receiver never waits for flit 0 and never reports it as the last good one. [UCIe, retry; review 3.1]
bind ucie_adapter_rx rule_check #(.ID("number_never_zero"), .AFTER(0)) r_number_never_zero (.clk(clk), .off(!rst_n), .when_(link_up), .then_(want != 8'd0 && last != 8'd0));
`endif

`ifndef WITHOUT_UCIE_ADAPTER_TX
// When the time limit has started a repeat, it counts from 0 again. [review 3.7]
bind ucie_adapter_tx rule_check #(.ID("timer_starts_again"), .AFTER(1)) r_timer_starts_again (.clk(clk), .off(!rst_n), .when_(late), .then_(tmo == '0));
`endif

/* verilator lint_on UNUSEDSIGNAL */
/* verilator lint_on SYNCASYNCNET */
/* verilator lint_on MULTITOP */
/* verilator lint_on DECLFILENAME */
`default_nettype wire
