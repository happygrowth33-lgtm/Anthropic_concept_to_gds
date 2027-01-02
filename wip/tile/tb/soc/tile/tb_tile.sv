// tb_tile: one attention tile (control, output, the real attn_tile) seen only through its two sockets, as mesh_node sees it.
// The bench drives in_* at the falling edge and reads what has left the tile at the rising edge before (got, mi_q, si_q). Counters say how busy the rows were.
`default_nettype none
module tb_tile #(
    parameter int DIE_LG = 1, VT_LG = 0, HALF_LG = 1, COL_LG = 3, ROW_LG = 2, TILE_Y0 = 1, TILE_Y1 = 8, PORT_LG = 4, NEAR0 = 5, FAR0 = 0, NEAR1 = 7, FAR1 = 12, CTL_Y = 6, REQ_LG = 6,
    parameter int NR = 64, SLOT_LG = 5
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire  [3:0]      x,
    input  wire  [4:0]      y,
    input  wire             die,
    input  wire  [3:0]      in_ctl,             // {mo_valid, so_valid, mi_ready, si_ready}
    input  wire  [2115:0]   in_mo,
    input  wire  [633:0]    in_so,
    output logic [1:0]      got,                // {a word left on the memory plane, on the second plane}
    output logic [2115:0]   mi_q,
    output logic [633:0]    si_q,
    output logic            err,
    output logic [31:0]     cycles, beats, first_beat, last_beat, pauses, both_busy, out_wait
);
    logic          mi_valid, si_valid, beat;
    logic [2115:0] mi_d;
    logic [633:0]  si_d;
    logic [1:0]    x_busy;
    wire           mi_ready = in_ctl[1], si_ready = in_ctl[0];

    tile_att #(.DIE_LG(DIE_LG), .VT_LG(VT_LG), .HALF_LG(HALF_LG), .COL_LG(COL_LG), .ROW_LG(ROW_LG), .TILE_Y0(TILE_Y0), .TILE_Y1(TILE_Y1), .PORT_LG(PORT_LG),
               .NEAR0(NEAR0), .FAR0(FAR0), .NEAR1(NEAR1), .FAR1(FAR1), .CTL_Y(CTL_Y), .REQ_LG(REQ_LG), .NR(NR), .SLOT_LG(SLOT_LG)) dut (
        .clk, .rst_n, .x, .y, .die,
        .mi_valid, .mi_ready, .mi_d, .mo_valid(in_ctl[3]), .mo_d(in_mo),
        .si_valid, .si_ready, .si_d, .so_valid(in_ctl[2]), .so_d(in_so),
        .err, .beat, .x_busy);

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            got <= '0;
            {cycles, beats, first_beat, last_beat, pauses, both_busy, out_wait} <= '0;
        end else begin
            got    <= {mi_valid & mi_ready, si_valid & si_ready};
            cycles <= cycles + 1;
            if (beat) begin
                beats     <= beats + 1;
                last_beat <= cycles;
                if (beats == 0) first_beat <= cycles;
                else if (cycles != last_beat + 1) pauses <= pauses + 1;
            end
            if (&x_busy) both_busy <= both_busy + 1;
            if (mi_valid & !mi_ready) out_wait <= out_wait + 1;
        end
    always_ff @(posedge clk) begin
        if (mi_valid & mi_ready) mi_q <= mi_d;
        if (si_valid & si_ready) si_q <= si_d;
    end

    // a word that is offered stands still until it is taken
    /* verilator lint_off SYNCASYNCNET */                   // the assertions read the reset
    a_mi: assert property (@(posedge clk) disable iff (!rst_n) mi_valid && !mi_ready |=> mi_valid && $stable(mi_d)) else $error("bench: a word of the memory plane changes while it waits");
    a_si: assert property (@(posedge clk) disable iff (!rst_n) si_valid && !si_ready |=> si_valid && $stable(si_d)) else $error("bench: a word of the second plane changes while it waits");
    /* verilator lint_on SYNCASYNCNET */
endmodule
`default_nettype wire
