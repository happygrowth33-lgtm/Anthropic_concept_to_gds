// hbf_csr_job: hands the jobs of the ADMIN commands and of register CTRL to the block management, one at a time.
//
//   Secure Erase     one AD_ERASE. The host has its answer as soon as the job has been taken: ADMIN commands with the
//                    same ID go on, and a second Secure Erase can be told that one is under way. The end shows in register
//                    JOB, as an event and as an interrupt
//   zone remapping   up to 16 AD_SWAP one after the other; the first failure ends it. Answered at the end
//   register CTRL    AD_CLEAR (forget the lost pages of zones) or AD_FREE (end unfinished rewrites), no answer
// Remapping and register jobs go on beside a Secure Erase: ad_dop tells which job is done.
//
// What became of the last Secure Erase outlives a reset of the channel: one that was cut short must be visible.
`default_nettype none
module hbf_csr_job
    import hbf_pkg::*, hbf_mgt_pkg::*;
#(
    parameter int ASK_LG = 20,                  // a job that is not taken in 2**ASK_LG cycles has failed
    parameter int RUN_LG = 26                   // a remapping is answered after 2**RUN_LG cycles, done or not
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire                         cold,
    input  wire                         run,
    input  wire                         flushing,       // nobody waits for answers any more

    // a command: one cycle, only while busy = 0, and no Secure Erase while erase = 1
    input  wire                         go,
    input  wire                         go_remap,       // 1 remapping, 0 Secure Erase
    input  wire  [1:0]                  go_port,
    input  wire  [ID_W-1:0]             go_id,
    input  wire  [31:0]                 go_zones,
    input  wire  [15:0]                 go_use,         // pairs that count, at least one
    input  wire  [15:0][ZN_W-1:0]       go_a,
    input  wire  [15:0][ZN_W-1:0]       go_b,
    // register CTRL, at any time
    input  wire  [1:0]                  rj_go,          // 0 AD_CLEAR, 1 AD_FREE
    input  wire  [31:0]                 rj_zones,

    output logic                        busy,           // no command can be taken
    output logic                        erase,          // a Secure Erase is under way or about to start
    output logic                        remap,
    output logic [1:0]                  st_erase,       // 0 none since power-up, 1 runs, 2 all blocks erased, 3 not all
    output logic [1:0]                  st_reg,         // 0 none, 1 runs, 2 done, 3 failed or refused because of another job

    // answer to the host
    output logic                        an_valid,
    output logic [1:0]                  an_port,
    output logic [ID_W-1:0]             an_id,
    output logic [6:0]                  an_code,        // {info, status}
    input  wire                         an_take,

    // hbf_blk
    output logic                        ad_valid,
    input  wire                         ad_ready,
    output logic [1:0]                  ad_op,
    output logic [ZN_W-1:0]             ad_a,
    output logic [ZN_W-1:0]             ad_b,
    output logic [31:0]                 ad_zones,
    input  wire                         ad_done,
    input  wire  [1:0]                  ad_dop,
    input  wire  [3:0]                  ad_status
);
    localparam logic [1:0] AD_FREE = 2'd3;      // end rewrites that were not finished, give up their old blocks
    localparam logic [6:0] C_OK    = 7'h00;
    localparam logic [6:0] C_READY = {3'd2, 4'h4}, C_MUTE = {3'd3, 4'h4}, C_FAIL = {3'd4, 4'h4};

    typedef enum logic [1:0] {IDLE, NEXT, ASK, RUN} st_t;
    st_t                    st;
    logic                   k_erase, regjob;    // what is being handed over: Secure Erase, a job of CTRL
    logic                   er_run;             // hbf_blk is erasing
    logic                   told;               // the host has its answer, the job goes on
    logic [15:0]            left;               // pairs still to do
    logic [15:0][ZN_W-1:0]  a, b;
    logic [RUN_LG:0]        age;
    logic                   fresh;              // first cycle after a reset
    logic                   start, done, taken, ended, tell;
    logic [6:0]             code;
    assign busy  = st != IDLE || an_valid;
    assign start = st == IDLE && (go || (rj_go != '0 && !an_valid));
    assign done  = ad_done && ad_dop != AD_ERASE;       // of a remapping or a job of CTRL
    assign taken = st == ASK && ad_ready;
    assign erase = er_run || k_erase;

    always_comb begin
        ended = 1'b0;                           // last cycle of the job, as far as it is followed here
        tell  = 1'b0;                           // the answer is due although the job goes on
        code  = C_OK;
        case (st)
            ASK:
                if (ad_ready) ended = k_erase;
                else if (!run || age[ASK_LG]) begin
                    ended = 1'b1;
                    code  = run ? C_MUTE : C_READY;
                end
            RUN:
                if (done) begin
                    ended = !remap || ad_status != '0 || left == '0;
                    code  = ad_status != '0 ? C_FAIL : C_OK;
                end else if (remap && !told && (flushing || age[RUN_LG])) begin
                    tell = 1'b1;
                    code = C_MUTE;
                end
            default: ;
        endcase
    end

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            st       <= IDLE;
            ad_valid <= 1'b0;
            an_valid <= 1'b0;
            {k_erase, remap, regjob, er_run, told} <= '0;
            st_reg   <= '0;
            age      <= '0;
            fresh    <= 1'b1;
        end else begin
            fresh <= 1'b0;
            case (st)
                IDLE: if (start) begin
                    st      <= NEXT;
                    k_erase <= go && !go_remap;
                    remap   <= go && go_remap;
                    regjob  <= !go;
                    told    <= 1'b0;
                    age     <= '0;
                end
                NEXT: begin
                    st       <= ASK;
                    ad_valid <= 1'b1;
                end
                ASK: if (ad_ready || ended) begin
                    st       <= ended ? IDLE : RUN;
                    ad_valid <= 1'b0;
                end
                default: if (done) st <= ended ? IDLE : NEXT;
            endcase
            if (st != IDLE && !age[RUN_LG]) age <= age + 1'b1;
            if (ended) {k_erase, remap, regjob} <= '0;
            if (tell) told <= 1'b1;

            if (an_take) an_valid <= 1'b0;
            else if ((ended && !regjob && !told) || tell) an_valid <= 1'b1;

            if (taken && k_erase)                   er_run <= 1'b1;
            else if (ad_done && ad_dop == AD_ERASE) er_run <= 1'b0;

            // refused while another one runs: it stays at 3, whatever becomes of the other one
            if (rj_go != '0)                            st_reg <= start && !go ? 2'd1 : 2'd3;
            else if (ended && regjob && st_reg == 2'd1) st_reg <= code == C_OK ? 2'd2 : 2'd3;
        end

    // lowest pair that is left
    logic [3:0] pick;
    always_comb begin
        pick = '0;
        for (int i = 15; i >= 0; i--) if (left[i]) pick = 4'(i);
    end
    always_ff @(posedge clk) begin
        if (start) begin
            ad_op    <= go ? (go_remap ? AD_SWAP : AD_ERASE) : rj_go[0] ? AD_CLEAR : AD_FREE;
            ad_zones <= go ? go_zones : rj_zones;
            left     <= go_use;
            a        <= go_a;
            b        <= go_b;
            an_port  <= go_port;
            an_id    <= go_id;
        end else if (st == NEXT) begin
            ad_a       <= a[pick];
            ad_b       <= b[pick];
            left[pick] <= 1'b0;
        end
        if ((ended && !told) || tell) an_code <= code;
    end

    // no reset: only the loss of power makes the block management forget what it was doing
    always_ff @(posedge clk)
        if (fresh)                                                st_erase <= cold ? 2'd0 : st_erase == 2'd1 ? 2'd3 : st_erase;
        else if (taken && k_erase)                                st_erase <= 2'd1;
        else if (er_run && ad_done && ad_dop == AD_ERASE)         st_erase <= ad_status != '0 ? 2'd3 : 2'd2;

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_go:   assert property (@(posedge clk) disable iff (!rst_n) go |-> !busy && (go_remap || !erase))
        else $error("a job on top of another one");
    a_use:  assert property (@(posedge clk) disable iff (!rst_n) go && go_remap |-> go_use != '0)
        else $error("a remapping without a pair");
    a_stay: assert property (@(posedge clk) disable iff (!rst_n)
                             ad_valid && !ad_ready && run |=> $stable({ad_op, ad_a, ad_b, ad_zones}));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
