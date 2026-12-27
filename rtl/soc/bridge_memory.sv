// Memory plane, one direction at each end of the compute bridge.
// There are 133 units of 16 bits in one mesh word including its validity
// and 125 in the payload of a streaming flit. Concatenate adjacent words.
// Bit 2127 marks a short final flit so an idle transmitter can drain.
// The second plane carries the cumulative number of words retired, mod 256.
`default_nettype none
module bridge_memory (
    input wire clk, rst_n,
    input wire tx_valid,
    input wire [2115:0] tx_data,
    output wire tx_ready,
    output wire rx_valid,
    output wire [2115:0] rx_data,
    input wire rx_ready,
    output logic send,
    output wire [2047:0] frame,
    input wire accepted,
    input wire receive, cancel,
    input wire [2047:0] incoming,
    input wire [7:0] returned,
    output logic [7:0] retired,
    output logic fault
);
    localparam int WORD=2128, FLIT=2000;
    logic [7:0] issued, written;
    logic [7:0] remaining, partial;
    logic [WORD-1:0] outgoing, buffer_q;
    logic [FLIT-1:0] sending, captured;
    logic valid_q;
    logic [2115:0] queue [32];
    wire available = !send || accepted;
    assign tx_ready = available && remaining < 125 && 8'(issued-returned)<32;
    wire push = tx_ready && tx_valid;
    wire flush = remaining != 0 && remaining < 125 && !push;
    // The last bit of the pending word always lies in its last 16-bit unit.
    wire [WORD+FLIT-1:0] together = (WORD+FLIT)'(outgoing) |
        ((WORD+FLIT)'(push ? {11'd0,1'b1,tx_data} : '0) << (remaining*16));
    wire [FLIT-1:0] part = together[FLIT-1:0] |
        (flush ? (FLIT'(1) << (remaining*16-1)) : '0);
    assign frame = {16'd0, sending[1999:992], 16'd0, sending[991:0], 16'h00c0};
    wire [WORD+FLIT-1:0] joined = (WORD+FLIT)'(buffer_q) |
        ((WORD+FLIT)'(captured) << (partial*16));
    wire pop = rx_valid && rx_ready;
    assign rx_valid = written != retired;
    assign rx_data = queue[retired[4:0]];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            {issued, written, retired, remaining, partial, send, valid_q, fault} <= '0;
            outgoing <= '0;
            buffer_q <= '0;
        end else begin
            if (push) issued <= issued + 1'b1;
            if (available) begin
                send <= push || remaining != 0;
                sending <= part;
                outgoing <= together[WORD+FLIT-1:FLIT];
                if (push) remaining <= remaining + 8'd8;
                else if (remaining >= 125) remaining <= remaining - 8'd125;
                else remaining <= 0;
            end
            valid_q <= receive && incoming[7:6]==2'b11;
            if (receive) captured <= {incoming[2031:1024], incoming[1007:16]};
            if (valid_q && !cancel) begin
                if (partial < 8) begin
                    buffer_q <= joined[WORD-1:0];
                    partial <= partial + 8'd125;
                end else begin
                    if (8'(written-retired) >= 32 || !joined[2116]) fault <= 1;
                    queue[written[4:0]] <= joined[2115:0];
                    written <= written + 1'b1;
                    buffer_q <= joined[2127] ? '0 : WORD'(joined[WORD+FLIT-1:WORD]);
                    partial <= joined[2127] ? 0 : partial - 8'd8;
                end
            end
            if (pop) retired <= retired + 1'b1;
        end
endmodule
`default_nettype wire
