// attn_yport: way out for the sums of up to 64 neighbouring rows.
//
// The rows cannot wait. So the sequencer reserves a place in this FIFO for every row
// before it sends the last beat of an output. Behind the FIFO an optional partial sum
// from port p is added; p takes the results of another slice or tile in the same order,
// so the y port of one tile can drive the p port of the next directly.
// Results leave output by output and, within an output, row by row; a queue of the jobs
// under way gives them their names.
`default_nettype none
module attn_yport import attn_pkg::*; #(
    parameter int NGR   = 8,                    // groups of rows
    parameter int NR    = 64,                   // rows
    parameter int TAG_W = 8,
    parameter int OUT_W = 16,
    parameter int F_LG  = 7,                    // FIFO, results, log2
    localparam int R_W  = $clog2(NR)
) (
    input  wire                         clk,
    input  wire                         rst_n,
    // jobs in the order of their results; only jobs with at least one row here. The sequencer
    // looks at i_ready before it knows of the last job it sent, so ready means room for two.
    input  wire                         i_valid,
    output logic                        i_ready,
    input  wire  [TAG_W-1:0]            i_tag,
    input  wire  [OUT_W-1:0]            i_outs,     // outputs per row, >= 1
    input  wire  [R_W:0]                i_rows,     // rows in use here
    input  wire                         i_psum,
    // room in the FIFO for a full output; valid again two cycles after a reservation
    input  wire                         rsv,
    input  wire  [R_W:0]                rsv_n,
    output logic                        room,
    // sums of the rows, at most one per cycle
    input  wire  [NGR-1:0]              g_v,
    input  wire  [NGR-1:0][Y_W-1:0]     g_y,        // zero without g_v
    // storage of the FIFO, a RAM outside
    output logic                        m_we,
    output logic [F_LG-1:0]             m_waddr,
    output logic [Y_W-1:0]              m_wdata,
    output logic                        m_re,
    output logic [F_LG-1:0]             m_raddr,
    input  wire  [Y_W-1:0]              m_rdata,
    // partial sums
    input  wire                         p_valid,
    output logic                        p_ready,
    input  wire  [Y_W-1:0]              p_data,
    // results, units of 2**-18
    output logic                        y_valid,
    input  wire                         y_ready,
    output logic [TAG_W-1:0]            y_tag,
    output logic [OUT_W-1:0]            y_out,
    output logic [R_W-1:0]              y_row,
    output logic                        y_last,     // of the job at this port
    output logic [Y_W-1:0]              y_data
);
    // ------------------------------------------------------------------- jobs
    typedef struct packed {
        logic [TAG_W-1:0] tag;
        logic [OUT_W-1:0] outs;
        logic [R_W:0]     rows;
        logic             psum;
    } info_t;
    info_t [3:0]  iq;
    info_t        cur;
    logic  [2:0]  i_wp, i_rp;
    logic         i_v;
    assign i_ready = i_wp - i_rp <= 3'd2;
    assign i_v     = i_wp != i_rp;
    assign cur     = iq[i_rp[1:0]];
    always_ff @(posedge clk) if (i_valid) iq[i_wp[1:0]] <= {i_tag, i_outs, i_rows, i_psum};

    // ------------------------------------------------------------------- FIFO
    logic             c_v, f_v, f_r, f_pop;
    logic [Y_W-1:0]   c_y, f_d, any;
    logic [F_LG:0]    used;                     // reserved or stored
    always_comb begin
        any = '0;
        for (int i = 0; i < NGR; i++) any |= g_y[i];
    end
    always_ff @(posedge clk) c_y <= any;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            c_v  <= 1'b0;
            used <= '0;
            room <= 1'b0;
        end else begin
            c_v  <= |g_v;
            used <= used + (rsv ? (F_LG+1)'(rsv_n) : '0) - (F_LG+1)'(f_pop);
            room <= used <= (F_LG+1)'((1 << F_LG) - NR);
        end
    attn_fifo #(.DW(Y_W), .LG(F_LG)) u_fifo (
        .clk, .rst_n, .w_valid(c_v), .w_data(c_y), .m_we, .m_waddr, .m_wdata, .m_re, .m_raddr, .m_rdata,
        .o_valid(f_v), .o_ready(f_r), .o_data(f_d));

    // ------------------------------------------ partial sums: two registers cut the path
    // from y_ready to p_ready
    logic [1:0]           pb_v;                 // [0] is the older one
    logic [1:0][Y_W-1:0]  pb_d;
    logic                 p_pop;
    assign p_ready = !pb_v[1];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) pb_v <= '0;
        else begin
            pb_v[0] <= pb_v[1] || (p_valid && p_ready) || (pb_v[0] && !p_pop);
            pb_v[1] <= pb_v[1] ? !p_pop : pb_v[0] && p_valid && !p_pop;
        end
    always_ff @(posedge clk) begin
        if (p_pop || !pb_v[0])    pb_d[0] <= pb_v[1] ? pb_d[1] : p_data;
        if (p_valid && p_ready)   pb_d[1] <= p_data;
    end

    // ------------------------------------------------------------- name and add
    logic [OUT_W-1:0] out;
    logic [R_W-1:0]   row;
    logic             row_end, job_end, go, free;
    assign free    = !y_valid || y_ready;
    assign go      = f_v && i_v && (!cur.psum || pb_v[0]);
    assign f_r     = free && i_v && (!cur.psum || pb_v[0]);
    assign f_pop   = go && free;
    assign p_pop   = f_pop && cur.psum;
    assign row_end = (R_W+1)'(row) == cur.rows - 1'b1;
    assign job_end = row_end && out == cur.outs - 1'b1;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            i_wp    <= '0;
            i_rp    <= '0;
            out     <= '0;
            row     <= '0;
            y_valid <= 1'b0;
        end else begin
            i_wp <= i_wp + 3'(i_valid);
            i_rp <= i_rp + 3'(f_pop && job_end);
            if (free) y_valid <= go;
            if (f_pop) begin
                row <= row_end ? '0 : row + 1'b1;
                if (row_end) out <= job_end ? '0 : out + 1'b1;
            end
        end
    always_ff @(posedge clk)
        if (f_pop) begin
            y_data <= f_d + (cur.psum ? pb_d[0] : '0);
            y_tag  <= cur.tag;
            y_out  <= out;
            y_row  <= row;
            y_last <= job_end;
        end
`ifndef SYNTHESIS
    /* verilator lint_off SYNCASYNCNET */
    a_one:   assert property (@(posedge clk) disable iff (!rst_n) $onehot0(g_v));
    a_used:  assert property (@(posedge clk) disable iff (!rst_n) used <= (F_LG+1)'(1 << F_LG));
    a_info:  assert property (@(posedge clk) disable iff (!rst_n) i_valid |-> i_wp - i_rp < 3'd4);
    a_named: assert property (@(posedge clk) disable iff (!rst_n) f_v |-> i_v);
    a_hold:  assert property (@(posedge clk) disable iff (!rst_n) y_valid && !y_ready |=> y_valid && $stable(y_data) && $stable(y_out));
    /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
