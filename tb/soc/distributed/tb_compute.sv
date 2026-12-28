`timescale 1ns/1ps
`default_nettype none
// Focused replay of arithmetic and the wide plane without the flash startup.
module tb_compute;
    logic clk=0,rst_n=1;
    always #0.5 clk=!clk;
    initial begin #0.1 rst_n=0; #60 rst_n=1; end
    wire [1:0] m_tx_valid, m_tx_ready, m_rx_valid, m_rx_ready;
    wire [1:0][2115:0] m_tx_data, m_rx_data;
    job_hub hub (.*);
    peer link (.clk, .rst_n, .tx_valid('0), .rx_ready('1), .tx_data('0),
               .m_tx_valid, .m_tx_ready, .m_tx_data, .m_rx_valid, .m_rx_ready, .m_rx_data);
endmodule
`default_nettype wire
