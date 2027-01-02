// AXI4 read master, 128 bits: one command {buffer offset, number of 16-byte beats} becomes a stream of beats.
//
// Bursts end at every border of 256 bytes, so they have at most 16 beats and never cross a border of 4 KiB or of a chunk. One ID.
// A burst is asked for only when the buffer has room for all of it; so `m_rready` is always 1 and the logic behind the stream
// may stop for as long as it likes without holding up the memory port.
//
// The end of a command:
//   - `fin` for one cycle: the last beat has been taken from the stream;
//   - or `run` falls without `fin`: `stop`, or one of the sticky bits. What was in the buffer is thrown away, answers still to come are
//     taken and thrown away, no new burst starts.
// `quiet` = no request stands on the bus and no answer is owed. After a time-out it stays 0 until the memory has answered after all;
// AXI has no way to take a request back. Do not unload the image before `quiet`.
`default_nettype none
module xs_rd #(
    parameter integer CHUNK_LG = 21,
    parameter integer PA_W     = 40,
    parameter integer BUF_LG   = 6              // beats of the buffer, as a power of two; at least 5
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire                         stop,           // level
    input  wire                         clear,          // takes the sticky bits back; only while quiet
    input  wire  [31:0]                 limit,          // cycles without any progress until `e_time`; 0 = never
    input  wire                         cmd_valid,
    output logic                        cmd_ready,
    input  wire  [31:4]                 cmd_off,
    input  wire  [28:0]                 cmd_beats,      // not 0
    output logic                        q_valid,
    input  wire                         q_ready,
    output logic [127:0]                q_data,
    output logic                        q_last,
    output logic                        run,
    output logic                        fin,
    output logic                        quiet,
    output logic                        e_resp,         // the memory answered with an error
    output logic                        e_time,         // no progress for `limit` cycles
    output logic                        e_map,          // offset without an entry in the chunk table
    output logic                        e_proto,        // RLAST at the wrong beat, or an answer nobody asked for
    output logic                        burst,          // one cycle per burst started (for a counter)
    output logic [31:CHUNK_LG]          idx,            // chunk table
    input  wire                         map_ok,
    input  wire  [PA_W-CHUNK_LG-1:0]    map_base,
    output logic                        m_arvalid,
    input  wire                         m_arready,
    output logic [PA_W-1:0]             m_araddr,
    output logic [7:0]                  m_arlen,
    input  wire                         m_rvalid,
    output logic                        m_rready,
    input  wire  [127:0]                m_rdata,
    input  wire  [1:0]                  m_rresp,
    input  wire                         m_rlast
);
    localparam integer          DEPTH = 1 << BUF_LG;
    localparam [BUF_LG+1:0]     FULL  = {2'b01, {BUF_LG{1'b0}}};

    (* ram_style = "distributed" *) logic [127:0] mem [0:DEPTH-1];
    logic [BUF_LG-1:0] wp, rp;
    logic [BUF_LG:0]   have;                    // beats in the buffer
    logic [BUF_LG:0]   due;                     // beats asked for and not yet answered
    logic [31:4]       off;
    logic [28:0]       ask;                     // beats still to ask for
    logic [28:0]       get;                     // beats the memory still has to bring, over the whole command
    logic [28:0]       give;                    // beats still to hand over
    logic [3:0]        pos;                     // place of the next answer in its block of 256 bytes
    logic              looked;                  // the table's answer belongs to `off`
    logic [31:0]       wait_cnt;
    logic [4:0]        room16, len;             // beats up to the next border of 256 bytes; beats of the next burst
    logic [BUF_LG+1:0] need;
    logic              err, take, good, pop, go, want_last;

    assign err       = e_resp || e_time || e_map || e_proto;
    assign quiet     = !m_arvalid && due == '0;
    assign m_rready  = 1'b1;
    assign cmd_ready = !run && quiet && !stop && !err;
    assign idx       = off[31:CHUNK_LG];
    assign room16    = 5'd16 - {1'b0, off[7:4]};
    assign len       = (ask < {24'd0, room16}) ? ask[4:0] : room16;
    assign need      = {1'b0, have} + {1'b0, due} + {{(BUF_LG-3){1'b0}}, len};
    assign go        = run && !stop && !err && looked && ask != '0 && map_ok && !m_arvalid && need <= FULL;
    assign burst     = go;
    assign take      = m_rvalid && due != '0;
    assign want_last = pos == 4'd15 || get == 29'd1;
    assign good      = take && run && !err && m_rresp[1] == 1'b0 && m_rlast == want_last;
    assign q_valid   = run && have != '0;
    assign q_data    = mem[rp];
    assign q_last    = give == 29'd1;
    assign pop       = q_valid && q_ready;

    always_ff @(posedge clk) if (good) mem[wp] <= m_rdata;

    always_ff @(posedge clk)
        if (!rst_n) begin
            run       <= 1'b0;
            fin       <= 1'b0;
            e_resp    <= 1'b0;
            e_time    <= 1'b0;
            e_map     <= 1'b0;
            e_proto   <= 1'b0;
            m_arvalid <= 1'b0;
            m_araddr  <= '0;
            m_arlen   <= '0;
            wp        <= '0;
            rp        <= '0;
            have      <= '0;
            due       <= '0;
            off       <= '0;
            ask       <= '0;
            get       <= '0;
            give      <= '0;
            pos       <= '0;
            looked    <= 1'b0;
            wait_cnt  <= '0;
        end else begin
            fin    <= 1'b0;
            looked <= run && !go;                                       // `off` changes with `go` only: the answer is right one cycle later
            if (clear && quiet) begin
                e_resp  <= 1'b0;
                e_time  <= 1'b0;
                e_map   <= 1'b0;
                e_proto <= 1'b0;
            end

            // requests
            if (m_arvalid && m_arready) m_arvalid <= 1'b0;
            if (go) begin
                m_arvalid <= 1'b1;
                m_araddr  <= {map_base, off[CHUNK_LG-1:4], 4'd0};
                m_arlen   <= {3'd0, len} - 8'd1;
                off       <= off + {23'd0, len};
                ask       <= ask - {24'd0, len};
            end
            if (run && looked && ask != '0 && !map_ok) e_map <= 1'b1;

            // answers
            due <= due + (go ? {{(BUF_LG-4){1'b0}}, len} : '0) - {{BUF_LG{1'b0}}, take};
            if (take) begin
                pos <= pos + 4'd1;
                get <= get - 29'd1;
                if (m_rresp[1])           e_resp  <= 1'b1;
                if (m_rlast != want_last) e_proto <= 1'b1;
            end
            if (m_rvalid && due == '0) e_proto <= 1'b1;

            // time-out: any handshake is progress
            if (quiet || (m_arvalid && m_arready) || m_rvalid) wait_cnt <= '0;
            else if (wait_cnt < limit)                         wait_cnt <= wait_cnt + 32'd1;
            else if (limit != '0)                              e_time   <= 1'b1;

            // buffer and stream
            if (good) wp <= wp + 1'b1;
            if (pop) begin
                rp   <= rp + 1'b1;
                give <= give - 29'd1;
            end
            have <= have + {{BUF_LG{1'b0}}, good} - {{BUF_LG{1'b0}}, pop};
            if (pop && q_last) begin
                fin <= 1'b1;
                run <= 1'b0;
            end else if (stop || err) run <= 1'b0;
            if (!run) begin
                have <= '0;
                rp   <= wp;
            end

            if (cmd_valid && cmd_ready) begin
                run    <= 1'b1;
                off    <= cmd_off;
                ask    <= cmd_beats;
                get    <= cmd_beats;
                give   <= cmd_beats;
                pos    <= cmd_off[7:4];
                looked <= 1'b0;
            end
        end
endmodule
`default_nettype wire
