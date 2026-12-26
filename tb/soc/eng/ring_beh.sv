// Stand-in for the ring link, to test its bench: queues with a delay. +bad=1: a read does not wait for the writes before it, 2: a word gets lost now and then, 3: two words change places, 4: a read sees a write of the same cycle too late.
`timescale 1ps/1ps
`default_nettype none
module ring_dut #(
    parameter int NST = 21
) (
    input  wire            clk_e, rst_e_n, clk_m, rst_m_n,
    input  wire            e_hw_valid,
    output logic           e_hw_ready,
    input  wire  [24:0]    e_hw_addr,
    input  wire  [2047:0]  e_hw_data,
    input  wire            e_hr_valid,
    output logic           e_hr_ready,
    input  wire  [24:0]    e_hr_addr,
    output logic           e_hd_valid,
    output logic [2047:0]  e_hd_data,
    output logic           m_hw_valid,
    input  wire            m_hw_ready,
    output logic [24:0]    m_hw_addr,
    output logic [2047:0]  m_hw_data,
    output logic           m_hr_valid,
    input  wire            m_hr_ready,
    output logic [24:0]    m_hr_addr,
    input  wire            m_hd_valid,
    input  wire  [2047:0]  m_hd_data,
    output logic           up_e, up_m, e_hw_done
);
    typedef struct {realtime t; logic [24:0] a; logic [2047:0] d;} w_t;
    typedef struct {realtime t; logic [24:0] a; longint n;} r_t;
    typedef struct {realtime t; logic [2047:0] d;} d_t;
    w_t wq [$]; r_t rq [$]; d_t dq [$];
    realtime sq [$];
    longint n_taken = 0, n_stored = 0;
    int bad;
    initial if (!$value$plusargs("bad=%d", bad)) bad = 0;
    localparam realtime D = 28000;
    int beat = 0;
    assign up_e = rst_e_n; assign up_m = rst_m_n;
    always @(posedge clk_e) begin
        e_hd_valid <= 1'b0; e_hw_done <= 1'b0;
        beat <= (beat + 1) % 8;
        e_hw_ready <= rst_e_n && beat != 0 && wq.size() < 60;
        e_hr_ready <= rst_e_n && rq.size() < 60;
        if (rst_e_n) begin
            automatic logic w = e_hw_valid && e_hw_ready;
            if (w) begin wq.push_back('{$realtime + D, e_hw_addr, e_hw_data}); n_taken++; end
            if (e_hr_valid && e_hr_ready) rq.push_back('{$realtime + D, e_hr_addr, n_taken - (bad == 4 && w ? 1 : 0)});
            if (dq.size() != 0 && dq[0].t <= $realtime && beat != 0) begin
                e_hd_valid <= 1'b1; e_hd_data <= dq[0].d; void'(dq.pop_front());
                if (bad == 2 && $urandom_range(999) == 0 && dq.size() != 0) void'(dq.pop_front());
            end
            if (sq.size() != 0 && sq[0] <= $realtime) begin e_hw_done <= 1'b1; void'(sq.pop_front()); end
        end
    end
    always @(posedge clk_m) begin
        if (!rst_m_n) begin m_hw_valid <= 1'b0; m_hr_valid <= 1'b0; end
        else begin
            if (m_hw_valid && m_hw_ready) begin n_stored++; sq.push_back($realtime + D); end
            if (!m_hw_valid || m_hw_ready) begin
                automatic logic go = wq.size() != 0 && wq[0].t <= $realtime;
                m_hw_valid <= go;
                if (go) begin m_hw_addr <= wq[0].a; m_hw_data <= wq[0].d; void'(wq.pop_front()); end
            end
            if (!m_hr_valid || m_hr_ready) begin
                automatic logic go = rq.size() != 0 && rq[0].t <= $realtime && (bad == 1 || n_stored >= rq[0].n);
                m_hr_valid <= go;
                if (go) begin m_hr_addr <= rq[0].a; void'(rq.pop_front()); end
            end
            if (m_hd_valid) begin
                dq.push_back('{$realtime + D, m_hd_data});
                if (bad == 3 && dq.size() > 2 && $urandom_range(999) == 0) begin automatic logic [2047:0] x = dq[dq.size()-1].d; dq[dq.size()-1].d = dq[dq.size()-2].d; dq[dq.size()-2].d = x; end
            end
        end
    end
endmodule
`default_nettype wire
