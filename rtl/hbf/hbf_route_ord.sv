// hbf_route_ord: may the command at the head of a port go now, and where to? One of these per
// port and direction.
//
// Flash commands and all others are answered by different units, each at its own pace. AXI and
// note 1 of table 8 want answers with the same ID in the order of the commands. So a command
// waits at the head while an older one with its ID is with another unit:
//   flash behind ADMIN    the IDs of the ADMIN commands under way (at most two) are compared
//   ADMIN behind ADMIN    the same: one after the other, "to avoid out of order execution"
//   ADMIN behind flash    thousands of flash commands may be under way. Exactly one ID is
//                         counted among them: `aid`, the ID of the latest ADMIN command. A host that
//                         keeps one ID for its ADMIN commands, as the specification recommends,
//                         never waits here
//   ADMIN with a new ID   goes as soon as no flash command under way can have this ID. That is known
//                         without a list of them: for every bit of the ID there are two counters, how many
//                         have a 0 and how many a 1 there. One counter at zero that should not be is enough.
//                         With many IDs under way none may be at zero although nobody has the new ID. Then
//                         the command waits until flash commands of the port have been answered. A page of
//                         which only a part has been sent has no answer; if the rest of it stands behind the
//                         ADMIN command, the page ends with its time limit (0x5). So a host has to keep one ID
//                         for ADMIN commands (register ADMID); that one never waits
//   refused in here       (`local`: flash is off, or a read has waited too long for a write to its page) only
//                         when no flash command is under way
`default_nettype none
module hbf_route_ord
    import hbf_pkg::*;
#(
    parameter logic [ID_W-1:0] ADM_ID = '1,     // the ID that is counted after reset
    parameter int              CNT_W  = 10      // 2**CNT_W - 2 flash commands of a port under way
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 ok,             // flash commands go to the cores
    input  wire                 hold,           // no new offer in this cycle
    input  wire                 fl_hold,        // nor one to flash
    input  wire                 fl_deny,        // with fl_hold: the flash command at the head is refused in here

    input  wire                 h_valid,
    input  wire  [ID_W-1:0]     h_id,
    input  wire                 h_flash,        // AxUSER[1:0] is 00; all others go to hbf_csr
    output logic                to_flash,       // offers; they stand until they are taken
    output logic                to_admin,
    output logic                to_local,
    input  wire                 fl_take,
    input  wire                 ad_take,
    input  wire                 lc_take,

    input  wire                 fl_done,        // a flash command has been answered completely
    input  wire  [ID_W-1:0]     fl_done_id,
    input  wire                 ad_done,
    input  wire  [ID_W-1:0]     ad_done_id,
    input  wire                 lc_done,
    output logic                fl_none,        // no flash command under way
    output logic                none            // nothing at all
);
    logic [ID_W-1:0]            aid;            // the ID that is counted
    logic [CNT_W-1:0]           n_fl, n_aid;    // flash commands under way: all, those with this ID
    logic                       z_aid, full;
    logic [ID_W-1:0][CNT_W-1:0] n0, n1;
    logic [ID_W-1:0]            z0, z1;         // no flash command under way has a 0, a 1 in this bit
    logic [1:0]                 am_v;           // ADMIN commands under way
    logic [1:0][ID_W-1:0]       am_id;
    logic [1:0]                 am_hit, am_end;
    logic                       lc_v, stick, same, is_aid, foreign, turn;

    assign is_aid   = h_id == aid;
    assign am_hit   = {am_v[1] && am_id[1] == h_id, am_v[0] && am_id[0] == h_id};
    assign same     = |am_hit;
    assign foreign  = fl_none || |((h_id & z1) | (~h_id & z0));
    assign turn     = h_valid && !h_flash && !is_aid && foreign;
    // `stick`: an offer is not taken back, whatever happens to `ok` and `hold`
    assign to_flash = h_valid && h_flash && (stick || (ok && !hold && !fl_hold && !lc_v && !same && !full));
    assign to_local = h_valid && h_flash && !stick && (!ok || fl_deny) && !hold && !lc_v && !same && fl_none;
    assign to_admin = h_valid && !h_flash && (stick || (is_aid && z_aid && !hold && !lc_v && !same && !(&am_v)));

    // the next value and whether it is 0: all candidates are calculated at the same time, `up` comes late
    function automatic logic [CNT_W-1:0] count(input logic [CNT_W-1:0] n, input logic up, input logic down);
        logic [CNT_W-1:0] more, less;
        more  = n + 1'b1;
        less  = n - 1'b1;
        count = up == down ? n : up ? more : less;
    endfunction
    function automatic logic zero(input logic [CNT_W-1:0] n, input logic up, input logic down);
        logic is0, is1;
        is0  = n == '0;
        is1  = n == CNT_W'(1);
        zero = up ? is0 && down : down ? is1 : is0;
    endfunction
    logic [ID_W-1:0] up1, dn1;
    logic            up_a, dn_a;
    assign up1  = h_id & {ID_W{fl_take}};
    assign dn1  = fl_done_id & {ID_W{fl_done}};
    assign up_a = fl_take && is_aid;
    assign dn_a = fl_done && fl_done_id == aid;
    // there are never two with the same ID: the second one waits
    assign am_end   = {am_v[1] && am_id[1] == ad_done_id, am_v[0] && am_id[0] == ad_done_id} & {2{ad_done}};
    assign none     = fl_none && !stick && am_v == '0 && !lc_v;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            aid     <= ADM_ID;
            n_fl    <= '0;
            n_aid   <= '0;
            n0      <= '0;
            n1      <= '0;
            z0      <= '1;
            z1      <= '1;
            fl_none <= 1'b1;
            full    <= 1'b0;
            z_aid   <= 1'b1;
            am_v    <= '0;
            lc_v    <= 1'b0;
            stick   <= 1'b0;
        end else begin
            n_fl    <= count(n_fl, fl_take, fl_done);
            fl_none <= zero(n_fl, fl_take, fl_done);
            full    <= &n_fl[CNT_W-1:1];                        // one early: the count it sees is one cycle old
            // no flash command with the new ID is under way when it takes its turn
            n_aid   <= turn ? '0 : count(n_aid, up_a, dn_a);
            z_aid   <= turn || zero(n_aid, up_a, dn_a);
            for (int b = 0; b < ID_W; b++) begin
                n0[b] <= count(n0[b], fl_take && !up1[b], fl_done && !dn1[b]);
                n1[b] <= count(n1[b], up1[b], dn1[b]);
                z0[b] <= zero(n0[b], fl_take && !up1[b], fl_done && !dn1[b]);
                z1[b] <= zero(n1[b], up1[b], dn1[b]);
            end
            stick   <= (to_flash && !fl_take) || (to_admin && !ad_take);
            if (turn) aid <= h_id;
            am_v    <= am_v & ~am_end;
            if (ad_take) am_v[am_v[0]] <= 1'b1;
            if (lc_take)      lc_v <= 1'b1;
            else if (lc_done) lc_v <= 1'b0;
        end
    always_ff @(posedge clk) if (ad_take) am_id[am_v[0]] <= h_id;

`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_count: assert property (@(posedge clk) disable iff (!rst_n) fl_done |-> n_fl != '0)
        else $error("more flash answers than commands");
    a_admin: assert property (@(posedge clk) disable iff (!rst_n) ad_done |-> |am_end)
        else $error("ADMIN answer without a command");
    a_flash: assert property (@(posedge clk) disable iff (!rst_n) to_flash && !fl_take |=> to_flash)
        else $error("a flash offer was taken back");
    a_adm:   assert property (@(posedge clk) disable iff (!rst_n) to_admin && !ad_take |=> to_admin)
        else $error("an ADMIN offer was taken back");
    a_one:   assert property (@(posedge clk) disable iff (!rst_n) $onehot0({to_flash, to_admin, to_local}));
    a_deny:  assert property (@(posedge clk) disable iff (!rst_n) fl_deny |-> fl_hold);
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
