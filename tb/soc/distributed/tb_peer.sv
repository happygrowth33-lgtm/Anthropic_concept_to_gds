`timescale 1ns/1ps
`default_nettype none
module tb_peer;
    logic clk=0, rst_n=1;
    always #0.5 clk = !clk;
    logic [1:0] tx_valid, rx_ready, m_tx_valid, m_rx_ready;
    wire [1:0] tx_ready, rx_valid, m_tx_ready, m_rx_valid;
    logic [1:0][633:0] tx_data;
    wire [1:0][633:0] rx_data;
    logic [1:0][2115:0] m_tx_data;
    wire [1:0][2115:0] m_rx_data;
    wire [1:0][2:0] m_rx_row;
    peer #(.CHECK(0)) dut (.*);
    int cycle;
    localparam int SIZE=4097;
    initial begin
        // The logical PHY and lane model choose their skew on a falling reset edge.
        #0.1 rst_n=0;
        #79.9 rst_n=1;
        #100000 $fatal(1, "peer timeout");
    end
    always @(posedge clk)
        if (!rst_n) cycle <= 0;
        else cycle <= cycle+1;
    wire [1:0] done;
    for (genvar d=0; d<2; d++) begin : side
        logic [2115:0] mem [$];
        logic [633:0] pkt [$];
        logic [633:0] acks [$];
        int sent, got, wr, rd, answers;
        logic [31:0] busy;
        logic [5:0] source [32];
        assign done[d] = got==SIZE && rd==SIZE+48 && answers==48 && busy==0;
        always @(posedge clk) if (!rst_n) begin
            tx_valid[d] <= 0;
            rx_ready[d] <= 0;
            m_tx_valid[d] <= 0;
            m_rx_ready[d] <= 0;
            sent=0; got=0; wr=0; rd=0; answers=0;
            busy=0;
        end else begin
            rx_ready[d] <= cycle%400>100 && $urandom_range(9)>2;
            m_rx_ready[d] <= cycle%600>90 && $urandom_range(9)>2;
            if (m_tx_valid[d] && m_tx_ready[d]) begin
                mem.push_back(m_tx_data[d] & ~(2116'(1)<<2075));
                wr++;
            end
            if (!m_tx_valid[d] || m_tx_ready[d]) begin
                m_tx_valid[d] <= wr<SIZE+48 && (wr>=SIZE || $urandom_range(9)>0);
                for (int j=0; j<64; j++) m_tx_data[d][32*j+:32] <= $urandom;
                if (wr<SIZE) m_tx_data[d][2115:2048] <= {10'd0,4'd0,25'(wr),2'b01,17'd4,10'd2};
                else begin
                    // A burst of more than 32 writes from one vector tile
                    // to the same port exercises place exhaustion and reuse.
                    m_tx_data[d][2115:2048] <= {1'b1,3'd2,6'(wr-SIZE),4'd2,25'(wr),2'b01,
                        17'd1<<(d==0 ? 5 : 7),10'd2};
                end
            end
            if (m_rx_valid[1-d] && m_rx_ready[1-d]) begin
                automatic logic [2115:0] expect_word = mem.pop_front();
                if (rd<SIZE) begin
                    if (m_rx_row[1-d]!=6 || expect_word!==m_rx_data[1-d]) $fatal(1, "memory order %d",rd);
                end else begin
                    automatic logic [4:0] n = m_rx_data[1-d][2110:2106];
                    if (m_rx_row[1-d]!=(d==0 ? 5 : 7) || expect_word[2105:0]!==m_rx_data[1-d][2105:0] ||
                        m_rx_data[1-d][2115:2111]!=3 || busy[n]) $fatal(1, "write place %d",rd);
                    busy[n]=1;
                    source[n]=expect_word[2111:2106];
                    acks.push_back({4'd2, 6'd0,4'd1,5'(d==0 ? 5 : 7),2'd0,3'b011,n,
                                    2'b00,17'd64,10'd512,576'd0});
                end
                rd++;
            end
            if (tx_valid[1-d] && tx_ready[1-d]) begin
                if (sent<SIZE) begin
                    pkt.push_back(tx_data[1-d] & ~(634'(1)<<603));
                    sent++;
                end else begin
                    automatic logic [4:0] n=tx_data[1-d][609:605];
                    if (!busy[n]) $fatal;
                    busy[n]=0;
                    pkt.push_back({4'd2,6'd0,4'd1,5'(d==0 ? 5 : 7),2'd1,2'd0,source[n],
                                   2'b00,17'd64,10'd8,576'd0});
                end
            end
            if (!tx_valid[1-d] || tx_ready[1-d]) begin
                tx_valid[1-d] <= 0;
                if (sent<SIZE) begin
                    tx_valid[1-d] <= 1;
                    for (int j=0; j<18; j++) tx_data[1-d][32*j+:32] <= $urandom;
                    tx_data[1-d][633:576] <= {4'd7,25'(sent),2'b01,17'd4,10'd2};
                end else if (acks.size()!=0 && rd>=SIZE+32) begin
                    tx_valid[1-d] <= 1;
                    tx_data[1-d] <= acks.pop_back();
                end
            end
            if (rx_valid[d] && rx_ready[d]) begin
                if (pkt.size()==0 || pkt[0]!==rx_data[d]) $fatal(1, "packet or ACK mismatch %d %d",got,answers);
                void'(pkt.pop_front());
                if (got<SIZE) got++;
                else answers++;
            end
        end
    end
    always @(posedge clk) if (rst_n && &done) begin
        if (dut.err_rate!=0) begin
            for (int i=0; i<2; i++) for (int j=0; j<2; j++) begin
                if (dut.replays[i][j]==0) $fatal(1, "no replay %d %d", i, j);
                $display("link %0d side %0d replays %0d",i,j,dut.replays[i][j]);
            end
        end
        $display("PEER each direction 4097 packets, 4097 memory words, 48 writes and 48 translated ACKs PASS");
        $finish;
    end
endmodule
`default_nettype wire
