// eng_announce: tells all channels which parts of the coming layers to read from flash.
//
//   GU0, GU1, D0, GU2, D1, ... GU(n-1), D(n-2), D(n-1)      gate+up and down half of expert 0, 1, ...
//
// Nobody knows at that time which tokens want an expert. A down part comes one expert late, so
// that there is time to compute its inputs. Experts that stay in HBM have no parts.
`default_nettype none
module eng_announce import eng_pkg::*; (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire  [E_W:0]        cfg_nf,         // experts of a layer that come from flash, one at least
    input  wire  [PG_W-1:0]     cfg_pitch,      // pages from one expert to the next, on each lane
    input  wire  [PG_W-1:0]     cfg_down,       // pages of a gate+up part
    input  wire                 ly_valid,       // next layer: where it starts
    output logic                ly_ready,
    input  wire  [PG_W-1:0]     ly_page,
    output logic                pt_valid,
    input  wire                 pt_ready,
    output pt_t                 pt,
    input  wire                 ev_pt           // all channels have taken one
);
    logic            busy, kind, go;
    logic [1:0]      layer;
    logic [E_W:0]    g, d;                      // next expert, gate+up and down
    logic [PG_W-1:0] gp, dp;
    logic [PT_LG:0]  room;
    assign kind     = g == cfg_nf || g - d == (E_W+1)'(2);
    assign pt_valid = busy && room != '0;
    assign pt       = '{kind: kind, layer: layer, page: kind ? dp : gp};
    assign go       = pt_valid && pt_ready;
    assign ly_ready = !busy;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            busy  <= 1'b0;
            layer <= '1;
            room  <= (PT_LG+1)'(1 << PT_LG);
        end else begin
            if (ly_valid && ly_ready) begin
                busy  <= 1'b1;
                layer <= layer + 1'b1;
            end else if (go && kind && d == cfg_nf - 1'b1) busy <= 1'b0;
            room <= room + (PT_LG+1)'(ev_pt) - (PT_LG+1)'(go);
        end
    always_ff @(posedge clk)
        if (ly_ready) begin
            g  <= '0;
            d  <= '0;
            gp <= ly_page;
            dp <= ly_page + cfg_down;
        end else if (go && kind) begin
            d  <= d + 1'b1;
            dp <= dp + cfg_pitch;
        end else if (go) begin
            g  <= g + 1'b1;
            gp <= gp + cfg_pitch;
        end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_hold: assert property (@(posedge clk) disable iff (!rst_n) pt_valid && !pt_ready |=> pt_valid && $stable(pt));
    a_room: assert property (@(posedge clk) disable iff (!rst_n) room <= (PT_LG+1)'(1 << PT_LG));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
