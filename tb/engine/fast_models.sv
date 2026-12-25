// Stand-ins for speed runs: the timing of the original, no arithmetic and no storage. When something happens does not
// depend on the numbers anywhere in the engine, so 32 rows and real experts can be run through several layers.
`default_nettype none
// rtl/mac_tile_fp4.sv: the sequencer as it is there, then only the time that a group takes to come out. Row 0 stands for all rows.
module mac_tile_fp4_core #(
    parameter int ROWS  = 64,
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
    logic             act, take, data, grp_end, seg_end, full;
    logic [TAG_W-1:0] tag;
    logic [5:0]       grp, grp_left;
    logic [6:0]       units, unit, tok;
    logic [4:0]       beat, beats;
    logic [XA_W-1:0]  x_base, xa;
    assign w_ready   = act && !full && (beat == 5'd0 || x_gnt);
    assign x_req     = act && !full && beat != 5'd0 && w_valid;
    assign take      = w_valid && w_ready;
    assign data      = take && beat != 5'd0;
    assign beats     = cfg_s32 ? 5'd16 : 5'd8;
    assign grp_end   = take && beat == beats && unit == units - 1'b1;
    assign seg_end   = grp_end && grp_left == 6'd1;
    assign seg_ready = !act || seg_end;
    assign x_re      = ROWS'(data);
    assign x_raddr   = (ROWS*XA_W)'(xa);
    assign y_data    = '0;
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
            {tag, grp, grp_left, units, tok} <= {seg_tag, seg_first, seg_groups, seg_units, seg_tok};
            {x_base, xa} <= {seg_x, seg_x};
        end else if (grp_end) begin
            grp      <= grp + 1'b1;
            grp_left <= grp_left - 1'b1;
            xa       <= x_base;
        end else if (data) xa <= xa + 1'b1;

    logic [7:0]                  late;          // from the last beat of a group to its first row of results: 9 cycles
    logic [3:0][TAG_W+6+7-1:0]   names;
    logic [1:0]                  wp, rp;
    logic [2:0]                  n;
    logic [6:0]                  rows;
    logic                        pop;
    assign full  = n[2];
    assign {y_tag, y_grp, rows} = names[rp];
    assign pop   = y_valid && y_row == rows - 1'b1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {late, wp, rp, n, y_row, y_valid} <= '0;
        else begin
            late    <= {late[6:0], grp_end};
            y_valid <= late[7] || (y_valid && !pop);
            if (y_valid) y_row <= pop ? '0 : y_row + 1'b1;
            wp <= wp + 2'(grp_end);
            rp <= rp + 2'(pop);
            n  <= n + 3'(grp_end) - 3'(pop);
        end
    always_ff @(posedge clk) if (grp_end) names[wp] <= {tag, grp, tok};
endmodule

// rtl/vec/swiglu_q4.sv without the arithmetic
module swiglu_q4 #(parameter int SB_W = 21, parameter int Q_LG = 5) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire  signed [5:0]       cfg_exp_i,
    input  wire  signed [5:0]       cfg_exp_o,
    input  wire                     y_valid,
    output logic                    y_ready,
    input  wire  [SB_W-1:0]         y_side,
    input  wire  [3:0][7:0][57:0]   y_data,
    output logic                    x_valid,
    input  wire                     x_ready,
    output logic [SB_W-1:0]         x_side,
    output logic [71:0]             x_data
);
    localparam int LAT = 17;
    logic         take, side_v;
    logic [LAT:1] v;
    assign take = y_valid && y_ready;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) v <= '0;
        else        v <= {v[LAT-1:1], take};
    vec_queue #(.W(72), .LG(Q_LG)) u_x (.clk, .rst_n, .room(y_ready), .take, .put(v[LAT]), .d(72'd0), .valid(x_valid), .ready(x_ready), .q(x_data));
    vec_queue #(.W(SB_W), .LG(Q_LG)) u_s (.clk, .rst_n, .room(), .take, .put(take), .d(y_side), .valid(side_v), .ready(x_valid && x_ready), .q(x_side));
endmodule

// tb/hbm_model.sv without a memory: words of zeros come back at the same cycles.
module hbm_model #(parameter int A_W = 15) (
    input  wire               clk,
    input  wire               rst_n,
    input  wire  [9:0]        cfg_rate,
    input  wire  [9:0]        cfg_lat,
    input  wire  [9:0]        cfg_stop_pm,
    input  wire               w_valid,
    output logic              w_ready,
    input  wire  [A_W-1:0]    w_addr,
    input  wire  [2047:0]     w_data,
    input  wire               r_valid,
    output logic              r_ready,
    input  wire  [A_W-1:0]    r_addr,
    output logic              d_valid,
    output logic [2047:0]     d_data,
    output logic [31:0]       n_w, n_r
);
    logic [2047:0] mem [1];                     // the bench loads an image, here for nothing
    logic [1023:0] on_way;                      // bit k: a word comes back in k+1 cycles
    int            credit;
    assign w_ready = credit >= 256;
    assign r_ready = credit >= (w_valid ? 512 : 256);
    assign d_data  = '0;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            credit <= 0; on_way <= '0; d_valid <= 1'b0; n_w <= 0; n_r <= 0;
        end else begin
            automatic logic w = w_valid && w_ready, r = r_valid && r_ready;
            automatic int   c = credit - (w ? 256 : 0) - (r ? 256 : 0) + int'(cfg_rate);
            credit  <= c > 1024 ? 1024 : c;
            on_way  <= (on_way >> 1) | (1024'(r) << (cfg_lat - 10'd1));
            d_valid <= on_way[0];
            n_w     <= n_w + 32'(w);
            n_r     <= n_r + 32'(r);
        end
endmodule
`default_nettype wire
