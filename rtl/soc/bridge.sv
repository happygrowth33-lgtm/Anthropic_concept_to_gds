// Compute bridge at the streaming FDI boundary. tx/rx face the local mesh.
// Upper UCIe module sends memory and receives small packets. Lower is reversed.
// Mesh reset and both active-link resets are asserted together.
`default_nettype none
module bridge (
    input wire clk, rst_n,
    input wire tx_valid, rx_ready, m_tx_valid, m_rx_ready,
    output wire tx_ready, rx_valid, m_tx_ready,
    input wire [633:0] tx_data,
    output wire [633:0] rx_data,
    input wire [2115:0] m_tx_data,
    output logic [2115:0] m_rx_data,
    output logic m_rx_valid,
    output logic [2:0] m_rx_row,
    output wire send, m_send,
    output wire [2047:0] frame, m_frame,
    input wire accepted, m_accepted,
    input wire receive, cancel, m_receive, m_cancel,
    input wire [2047:0] incoming, m_incoming,
    output wire fault
);
    logic [7:0] returned, sent_count, credit_q;
    wire [7:0] retired;
    wire [2047:0] small_frame;
    wire valid_small, fault_s, fault_m, incoming_word;
    wire [2115:0] word;
    wire [633:0] translated;
    logic credit_valid, bad_ack;
    logic [2047:0] frame_q;
    logic pending;
    wire refill = !pending || accepted;
    bridge_small packets (
        .clk, .rst_n, .tx_valid, .tx_data(translated), .tx_ready, .rx_valid, .rx_data, .rx_ready,
        .send(valid_small), .frame(small_frame), .accepted(refill && valid_small),
        .receive, .cancel, .incoming, .fault(fault_s));

    // Piggyback the cumulative counter on the small plane. If that plane is
    // idle, send a credit-only frame. Hold every bit while FDI is stalled.
    assign send = pending;
    assign frame = frame_q;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) {credit_valid, returned, sent_count, pending} <= '0;
        else begin
            credit_valid <= receive && incoming[7:6]==2'b11;
            credit_q <= incoming[2031:2024];
            if (credit_valid && !cancel) returned <= credit_q;
            if (refill) begin
                pending <= valid_small || sent_count != retired;
                sent_count <= retired;
                frame_q <= {16'd0, retired, valid_small ? small_frame[2023:0] : 2024'hc0};
            end
        end

    // The destination port reports the bridge's own place in an ACK.
    // Keep the originating tile and its place until that ACK is sent back.
    function automatic logic [4:0] port_number(input logic [3:0] x, input logic [4:0] y);
        return {y>=7, y==0 || y==12, 3'(x-1'b1)};
    endfunction
    wire [9:0] xm = word[2048+:10];
    wire [16:0] ym = word[2058+:17];
    wire hwr = word[2102+:4] == 4'd2;
    logic [3:0] px;
    logic [4:0] py;
    always_comb begin
        px = 0;
        py = 0;
        for (int i=1; i<=8; i++) if (xm[i]) px = 4'(i);
        for (int i=0; i<=12; i++) if (ym[i]) py = 5'(i);
    end
    wire [4:0] dest = port_number(px,py);
    logic [31:0][31:0] used;
    logic [9:0] original [1024];
    logic [4:0] slot;
    always_comb begin
        slot = 0;
        for (int i=31; i>=0; i--) if (!used[dest][i]) slot = 5'(i);
    end
    wire available = !m_rx_valid || m_rx_ready;
    wire word_ready = available && (!hwr || !(&used[dest]));
    wire take = incoming_word && word_ready;
    bridge_memory memory (
        .clk, .rst_n, .tx_valid(m_tx_valid), .tx_data(m_tx_data), .tx_ready(m_tx_ready),
        .rx_valid(incoming_word), .rx_data(word), .rx_ready(word_ready),
        .send(m_send), .frame(m_frame), .accepted(m_accepted), .receive(m_receive),
        .cancel(m_cancel), .incoming(m_incoming), .returned, .retired, .fault(fault_m));

    wire [24:0] addr = tx_data[605+:25];
    wire ack = tx_data[630+:4]==4'd2 && !tx_data[603] && addr[9:5]==5'b00011;
    wire [4:0] port_id = port_number(addr[18:15], addr[14:10]);
    wire [9:0] owner = original[{port_id,addr[4:0]}];
    wire [3:0] col = 4'd1 + 4'(owner[9] ? owner[8:6] : owner[4:2]);
    wire [4:0] row = owner[9] ? 5'd6 : (owner[7] ? 5'd8 : 5'd1) + 5'(owner[6:5]);
    wire [7:0] place = owner[9] ? {2'd0,owner[5:0]} : {6'd0,owner[1:0]};
    assign translated = ack ? {4'd2,addr[24:10],2'd1,place,2'b01,17'd1<<row,10'd1<<col,576'd0} : tx_data;
    assign fault = fault_s || fault_m || bad_ack;

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            used <= '0;
            m_rx_valid <= 0;
            bad_ack <= 0;
        end else begin
            if (available) m_rx_valid <= take;
            if (take) begin
                m_rx_row <= hwr ? (dest[4] ? 3'd7 : 3'd5) : 3'd6;
                m_rx_data <= {hwr ? {5'd3,slot} : word[2115:2106],word[2105:2076],1'b0,word[2074:0]};
                if (hwr) begin
                    used[dest][slot] <= 1;
                    original[{dest,slot}] <= word[2115:2106];
                end
            end
            if (tx_valid && tx_ready && ack) begin
                if (!used[port_id][addr[4:0]]) bad_ack <= 1;
                used[port_id][addr[4:0]] <= 0;
            end
        end
endmodule
`default_nettype wire
