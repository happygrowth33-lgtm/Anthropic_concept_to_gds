// hbf_link_cfg: brings one end of the link up, then hands its registers to software.
//
// The link core wakes up with settings that do not fit HBF: it cuts bursts into
// pieces of 16 beats and renames the pieces with its own 10-bit IDs. So the burst
// limits are written first, then how often waiting credits may ask for a flit.
// The activation is requested last, because the other die may send its first
// 64-beat read right after it.
`default_nettype none
module hbf_link_cfg #(
    parameter int PORTS      = 4,
    parameter int CREDIT_GAP = 0                // 0: a flit leaves as soon as a credit waits; n: a flit with
                                                // nothing but credits leaves every n+1 cycles, also when idle
) (
    input  wire          clk,
    input  wire          rst_n,

    // register bus of the link core (APB)
    output logic         psel,
    output logic         penable,
    output logic         pwrite,
    output logic [15:0]  paddr,
    output logic [31:0]  pwdata,
    input  wire          pready,
    input  wire  [31:0]  prdata,

    output logic         wake,                  // ask the PHY side for the link, a level
    input  wire          lost,                  // the link went down while in use
    output logic         ready,                 // both dies agreed: traffic may start
    output logic         down,                  // sticky until reset

    // the same registers for software, from the moment the activation has been
    // requested: a link that does not come up can be looked into
    input  wire          csr_valid,             // hold until csr_ready
    output logic         csr_ready,
    input  wire          csr_write,
    input  wire  [15:0]  csr_addr,
    input  wire  [31:0]  csr_wdata,
    output logic [31:0]  csr_rdata              // valid with csr_ready
);
    // registers of the link core (its documentation, MAS chapter 7)
    localparam logic [15:0] A_MODE    = 16'h0004;       // [19:12] gap between credit flits, [11] no empty ones
    localparam logic [15:0] A_INIT    = 16'h0008;       // [0] start activation, [2] activated
    localparam logic [15:0] A_SPLIT   = 16'h0020;       // burst limits of port 0: {aw[15:8], ar[7:0]}
    localparam logic [15:0] A_STRIDE  = 16'h0018;       // to the next port
    localparam logic [31:0] NO_SPLIT  = 32'h0000_FFFF;  // 256 beats, the longest AXI burst
    localparam logic [31:0] MODE      = {12'd0, 8'(CREDIT_GAP), 1'b1, 11'd0};
    localparam logic [31:0] START     = 32'h0000_0001;
    localparam int          B_ACTIVE  = 2;

    typedef enum logic [2:0] {S_SPLIT, S_MODE, S_START, S_POLL, S_RUN} state_t;
    state_t                    state;
    logic [$clog2(PORTS+1)-1:0] port;
    logic [15:0]               split_addr;
    logic                      done;            // this transfer ends
    logic                      go;              // start one
    logic                      csr_turn;        // the next one may be software's
    logic                      csr_own;         // this one is

    assign done     = psel && penable && pready;
    assign csr_turn = csr_valid && !csr_ready && (state == S_RUN || (state == S_POLL && !csr_own));
    assign go       = !psel && (state != S_RUN || csr_turn);
    assign wake     = state != S_SPLIT && state != S_MODE && !down;     // no traffic before the settings are made

    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            state      <= S_SPLIT;
            port       <= '0;
            split_addr <= A_SPLIT;
            psel       <= 1'b0;
            penable    <= 1'b0;
            ready      <= 1'b0;
            down       <= 1'b0;
            csr_own    <= 1'b0;
            csr_ready  <= 1'b0;
        end else begin
            csr_ready <= done && csr_own;
            if (go) begin
                psel    <= 1'b1;
                csr_own <= csr_turn;
            end
            if (psel) penable <= 1'b1;
            if (done) begin
                psel    <= 1'b0;
                penable <= 1'b0;
                if (!csr_own) case (state)
                    S_SPLIT: begin
                        port       <= port + 1'b1;
                        split_addr <= split_addr + A_STRIDE;
                        if (32'(port) == PORTS - 1) state <= S_MODE;
                    end
                    S_MODE:  state <= S_START;
                    S_START: state <= S_POLL;
                    S_POLL:  if (prdata[B_ACTIVE]) begin
                        state <= S_RUN;
                        ready <= !down;
                    end
                    default: ;                  // S_RUN: only software comes here
                endcase
            end
            if (lost) begin
                ready <= 1'b0;
                down  <= 1'b1;
            end
        end

    // address and data are stable from the setup phase to the end of the access
    always_ff @(posedge clk) begin
        if (go) begin
            pwrite <= csr_turn ? csr_write : state != S_POLL;
            paddr  <= csr_turn ? csr_addr  : state == S_SPLIT ? split_addr : state == S_MODE ? A_MODE : A_INIT;
            pwdata <= csr_turn ? csr_wdata : state == S_SPLIT ? NO_SPLIT : state == S_MODE ? MODE : START;
        end
        if (done) csr_rdata <= prdata;
    end
endmodule
`default_nettype wire
