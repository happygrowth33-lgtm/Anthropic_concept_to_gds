`timescale 1ns/1ps
`default_nettype none
// A single outstanding operation. The command, operands and results for die 1
// cross the existing bridge's memory plane. The small plane remains connected
// to the expert engine. HBM and the compute slices share the package clock.
module job_hub (
    input wire clk, rst_n,
    output wire [1:0] m_tx_valid, m_rx_ready,
    input wire [1:0] m_tx_ready, m_rx_valid,
    output wire [1:0][2115:0] m_tx_data,
    input wire [1:0][2115:0] m_rx_data
);
    // Cocotb fills the mailbox, then changes post. Only the bridge receivers
    // or the local hardware can write the reply mailbox.
    logic [2047:0] inbuf [2048], outbuf [512];
    int post = 0, complete, sent, delivered, returned, received;
    logic remote = 0;
    wire active = post != complete;
    wire [31:0] inputs_n = inbuf[0][63:32], outputs_n = inbuf[0][95:64];
    wire [1:0] ready, valid;
    wire [1:0][2047:0] result;
    wire pushing = active && sent < inputs_n;
    wire [2047:0] payload = inbuf[sent[10:0]];
    wire taking = active && received < outputs_n;
    wire push = pushing && (remote ? m_tx_ready[0] : ready[0]);
    wire pop = taking && (remote ? m_rx_valid[0] : valid[0]);
    wire [2047:0] incoming = remote ? m_rx_data[0][2047:0] : result[0];
    wire [1:0][31:0] jobs_done, memory_reads, memory_writes;
    wire [31:0] jobs0=jobs_done[0], jobs1=jobs_done[1];
    wire [31:0] hreads0=memory_reads[0], hreads1=memory_reads[1];
    int wide_out, wide_in;

    function automatic logic [67:0] header(input int index);
        return {10'd0,4'd0,25'(index),2'b01,17'd4,10'd2};
    endfunction
    assign m_tx_valid = {valid[1], pushing && remote};
    assign m_tx_data[0] = {header(sent),payload};
    assign m_tx_data[1] = {header(returned),result[1]};
    assign m_rx_ready = {ready[1], taking && remote};
    compute_slice local_unit (
        .clk, .rst_n, .v(pushing && !remote), .ready(ready[0]), .word(payload),
        .valid(valid[0]), .accept(taking && !remote), .answer(result[0]),
        .jobs(jobs_done[0]), .mem_r(memory_reads[0]), .mem_w(memory_writes[0]));
    compute_slice remote_unit (
        .clk, .rst_n, .v(m_rx_valid[1]), .ready(ready[1]), .word(m_rx_data[1][2047:0]),
        .valid(valid[1]), .accept(m_tx_ready[1]), .answer(result[1]),
        .jobs(jobs_done[1]), .mem_r(memory_reads[1]), .mem_w(memory_writes[1]));

    always @(posedge clk) begin
        if (!rst_n) begin
            complete <= 0;
            sent <= 0;
            received <= 0;
            delivered <= 0;
            returned <= 0;
            wide_in <= 0;
            wide_out <= 0;
        end else begin
            if (active && (post != complete+1 || inputs_n<2 || inputs_n>2048 || !outputs_n || outputs_n>512))
                $fatal(1,"arithmetic command out of bounds");
            if (push) sent <= sent+1;
            if (m_rx_valid[1] && m_rx_ready[1]) begin
                if (!active || !remote || delivered>=sent ||
                    m_rx_data[1] !== {header(delivered) & ~(68'(1)<<27),inbuf[delivered[10:0]]})
                    $fatal(1,"die 1 command or operand corrupted, job %d word %d",post,delivered);
                delivered <= delivered+1;
                wide_out <= wide_out+1;
            end
            if (valid[1] && m_tx_ready[1]) returned <= returned+1;
            if (pop) begin
                if (remote) begin
                    if (m_rx_data[0][2115:2048] !== (header(received) & ~(68'(1)<<27)))
                        $fatal(1,"wrong result destination or order");
                    wide_in <= wide_in+1;
                end
                outbuf[received[8:0]] <= incoming;
                received <= received+1;
                if (received+1 == outputs_n) begin
                    if (sent!=inputs_n || (remote && (delivered!=inputs_n || returned!=outputs_n)))
                        $fatal(1,"short transfer");
                    complete <= post;
                    sent <= 0;
                    received <= 0;
                    returned <= 0;
                    delivered <= 0;
                end
            end
            if (!active && (|valid || |m_rx_valid)) $fatal(1,"unsolicited compute traffic");
        end
    end
endmodule
`default_nettype wire
