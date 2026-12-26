// tile_fast.sv: the module mac_tile_fp4_core once more, for long simulations: the sequencer of rtl/mac_tile_fp4.sv, and the rows in C (tile_fast.cpp).
//
// Every output is the same in every cycle as that of the circuit (y_* in cycles with y_valid): tb_tile.sv runs both side by side. What the rows do is
// known at the input: the beat taken in cycle T meets the word that row t reads in cycle T + t, and the result of a group whose last beat came in
// cycle T leaves for row t in cycle T + 10 + 2 t.
`default_nettype none
module mac_tile_fp4_core #(
    parameter int ROWS  = 64,                   // here at most 32
    parameter int XA_W  = 11,
    parameter int ACC_W = 58,
    parameter int TAG_W = 8
) (
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire                 cfg_s32,
    input  wire                 seg_valid,
    output logic                seg_ready,
    input  wire  [TAG_W-1:0]    seg_tag,
    input  wire  [5:0]          seg_first,
    input  wire  [5:0]          seg_groups,
    input  wire  [6:0]          seg_units,
    input  wire  [XA_W-1:0]     seg_x,
    input  wire  [6:0]          seg_tok,
    output logic                x_req,
    input  wire                 x_gnt,
    output logic [ROWS-1:0]     x_re,
    output logic [ROWS-1:0][XA_W-1:0] x_raddr,
    input  wire  [ROWS-1:0][71:0] x_rdata,
    input  wire                 w_valid,
    output logic                w_ready,
    input  wire  [3:0][511:0]   w_data,
    output logic                y_valid,
    output logic [TAG_W-1:0]    y_tag,
    output logic [5:0]          y_grp,
    output logic [6:0]          y_row,
    output logic [3:0][7:0][ACC_W-1:0] y_data
);
    // ---------------------------------------------------------------- sequencer: the text of the circuit
    logic             act;
    logic [TAG_W-1:0] tag;
    logic [5:0]       grp, grp_left;
    logic [6:0]       units, unit, tok;
    logic [4:0]       beat, beats;
    logic [XA_W-1:0]  x_base, xa;
    logic             take, data, grp_end, seg_end, ginf_full;
    assign w_ready   = act && !ginf_full && (beat == 5'd0 || x_gnt);
    assign x_req     = act && !ginf_full && beat != 5'd0 && w_valid;
    assign take      = w_valid && w_ready;
    assign data      = take && beat != 5'd0;
    assign beats     = cfg_s32 ? 5'd16 : 5'd8;
    assign grp_end   = take && beat == beats && unit == units - 1'b1;
    assign seg_end   = grp_end && grp_left == 6'd1;
    assign seg_ready = !act || seg_end;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            act  <= 1'b0;
            beat <= '0;
            unit <= '0;
        end else begin
            if (seg_ready) act <= seg_valid;
            if (take) begin
                beat <= beat == beats ? '0 : beat + 1'b1;
                if (beat == beats) unit <= grp_end ? '0 : unit + 1'b1;
            end
        end
    always_ff @(posedge clk)
        if (seg_ready && seg_valid) begin
            tag      <= seg_tag;
            grp      <= seg_first;
            grp_left <= seg_groups;
            units    <= seg_units;
            tok      <= seg_tok;
            x_base   <= seg_x;
            xa       <= seg_x;
        end else if (grp_end) begin
            grp      <= grp + 1'b1;
            grp_left <= grp_left - 1'b1;
            xa       <= x_base;
        end else if (data) xa <= xa + 1'b1;

    logic [3:0][511:0] scales;
    logic [2:0]        sel;
    logic [4:0]        wbeat;
    assign wbeat = beat - 5'd1;
    assign sel   = cfg_s32 ? wbeat[3:1] : wbeat[2:0];
    always_ff @(posedge clk) if (take && beat == '0) scales <= w_data;

    logic [ROWS-1:0]           ev;
    logic [ROWS-1:0][XA_W-1:0] ea;
    logic [ROWS-1:0][6:0]      et;
    logic [ROWS-1:1]           ev_q;
    logic [ROWS-1:1][XA_W-1:0] ea_q;
    logic [ROWS-1:1][6:0]      et_q;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) ev_q <= '0;
        else for (int t = 1; t < ROWS; t++) ev_q[t] <= ev[t-1] && et[t-1] > 7'd1;
    always_ff @(posedge clk)
        for (int t = 1; t < ROWS; t++)
            if (ev[t-1]) begin
                ea_q[t] <= ea[t-1];
                et_q[t] <= et[t-1] - 1'b1;
            end
    assign ev = {ev_q, data};
    assign ea = {ea_q, xa};
    assign et = {et_q, tok};
    assign x_re    = ev;
    assign x_raddr = ea;

    // ---------------------------------------------------------------- the rows
    import "DPI-C" function chandle tile_new();
    import "DPI-C" function void tile_clear(input chandle h);
    // what the registers behind the rows take over at a clock edge; returns whether anything is still on its way
    import "DPI-C" function bit tile_step(input chandle h, input bit push, input bit first, input bit last, input bit [2047:0] w, input bit [255:0] s, input bit [31:0] rows, input bit [2303:0] x,
                                          output bit v, output bit [1855:0] y);
    chandle            h;
    logic [ROWS-1:0]   got;                     // rows that have their activations now
    logic              t_v, more;
    logic [255:0]      s;
    logic [1855:0]     t_y;
    initial h = tile_new();
    always_comb for (int p = 0; p < 4; p++) s[64*p +: 64] = scales[p][{sel, 6'd0} +: 64];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            got  <= '0;
            t_v  <= 1'b0;
            more <= 1'b0;
            tile_clear(h);
        end else begin
            automatic bit          v = 1'b0;
            automatic bit [1855:0] y;
            got <= ev;
            if (data || got != '0 || more) begin
                more <= tile_step(h, data, beat == 5'd1 && unit == '0, grp_end, w_data, s, 32'(got), 2304'(x_rdata), v, y);
                if (v) t_y <= y;
            end
            t_v <= v;
        end

    // ---------------------------------------------------------------- names of the results: the text of the circuit
    localparam int QW = TAG_W + 6 + 7;
    logic [3:0][QW-1:0] ginf;
    logic [1:0]         gi_wp, gi_rp;
    logic [2:0]         gi_n;
    logic [6:0]         rowcnt, gi_tok;
    logic               gi_pop;
    assign ginf_full = gi_n[2];
    assign {y_tag, y_grp, gi_tok} = ginf[gi_rp];
    assign y_valid = t_v;
    assign y_data  = t_y;
    assign y_row   = rowcnt;
    assign gi_pop  = t_v && rowcnt == gi_tok - 1'b1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            gi_wp  <= '0;
            gi_rp  <= '0;
            gi_n   <= '0;
            rowcnt <= '0;
        end else begin
            if (grp_end) gi_wp <= gi_wp + 1'b1;
            if (gi_pop)  gi_rp <= gi_rp + 1'b1;
            gi_n <= gi_n + 3'(grp_end) - 3'(gi_pop);
            if (t_v) rowcnt <= gi_pop ? '0 : rowcnt + 1'b1;
        end
    always_ff @(posedge clk) if (grp_end) ginf[gi_wp] <= {tag, grp, tok};
endmodule
`default_nettype wire
