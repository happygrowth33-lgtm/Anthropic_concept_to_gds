// AXI4 write master, 128 bits: one command {buffer offset, number of 16-byte beats} and a stream of beats with byte strobes.
//
// Bursts as in xs_rd. A burst starts only when all its beats are in the buffer, so a started burst never waits for the logic, and a
// stop in the middle of a command lets it end with the data it was promised. Address and first data are offered together; neither waits
// for the other to be taken.
//
// The end of a command: `fin` for one cycle when the memory has confirmed every burst, or `run` falls without `fin` (`stop`, a sticky
// bit). Bursts that had started are then still carried out to the end, also their data. `quiet` = nothing stands on the bus, no data
// of a started burst is left, no confirmation is owed.
`default_nettype none
module xs_wr #(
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
    input  wire                         d_valid,
    output logic                        d_ready,
    input  wire  [127:0]                d_data,
    input  wire  [15:0]                 d_strb,
    output logic                        run,
    output logic                        fin,
    output logic                        quiet,
    output logic                        e_resp,
    output logic                        e_time,
    output logic                        e_map,
    output logic                        e_proto,        // a confirmation nobody waits for
    output logic                        burst,
    output logic [31:CHUNK_LG]          idx,
    input  wire                         map_ok,
    input  wire  [PA_W-CHUNK_LG-1:0]    map_base,
    output logic                        m_awvalid,
    input  wire                         m_awready,
    output logic [PA_W-1:0]             m_awaddr,
    output logic [7:0]                  m_awlen,
    output logic                        m_wvalid,
    input  wire                         m_wready,
    output logic [127:0]                m_wdata,
    output logic [15:0]                 m_wstrb,
    output logic                        m_wlast,
    input  wire                         m_bvalid,
    output logic                        m_bready,
    input  wire  [1:0]                  m_bresp
);
    localparam integer DEPTH = 1 << BUF_LG;

    (* ram_style = "distributed" *) logic [143:0] mem [0:DEPTH-1];
    logic [BUF_LG-1:0] wp, rp;
    logic [BUF_LG:0]   have;                    // beats in the buffer
    logic [4:0]        w_left;                  // beats of the started burst still to send
    logic [3:0]        owed;                    // bursts started and not confirmed, at most 8
    logic [31:4]       off;
    logic [28:0]       ask;                     // beats still to start
    logic [28:0]       want;                    // beats still to take from the stream
    logic              looked;
    logic [31:0]       wait_cnt;
    logic [4:0]        room16, len;
    logic [BUF_LG:0]   free_have;               // beats of the buffer that belong to no started burst, if `w_free`
    logic              err, push, sent, w_free, aw_free, go, b_ok;

    assign err       = e_resp || e_time || e_map || e_proto;
    assign quiet     = !m_awvalid && w_left == '0 && owed == '0;
    assign m_bready  = 1'b1;
    assign cmd_ready = !run && quiet && !stop && !err;
    assign idx       = off[31:CHUNK_LG];
    assign room16    = 5'd16 - {1'b0, off[7:4]};
    assign len       = (ask < {24'd0, room16}) ? ask[4:0] : room16;
    assign m_wvalid  = w_left != '0;
    assign m_wlast   = w_left == 5'd1;
    assign m_wdata   = mem[rp][127:0];
    assign m_wstrb   = mem[rp][143:128];
    assign sent      = m_wvalid && m_wready;
    assign w_free    = w_left == '0 || (w_left == 5'd1 && m_wready);
    assign aw_free   = !m_awvalid || m_awready;
    assign free_have = have - {{BUF_LG{1'b0}}, sent};
    assign go        = run && !stop && !err && looked && ask != '0 && map_ok && aw_free && w_free && !owed[3] &&
                       free_have >= {{(BUF_LG-4){1'b0}}, len};
    assign burst     = go;
    assign d_ready   = run && want != '0 && !have[BUF_LG];
    assign push      = d_valid && d_ready;
    assign b_ok      = m_bvalid && owed != '0 && !(owed == 4'd1 && (w_left != '0 || m_awvalid));     // not before its address and data

    always_ff @(posedge clk) if (push) mem[wp] <= {d_strb, d_data};

    always_ff @(posedge clk)
        if (!rst_n) begin
            run       <= 1'b0;
            fin       <= 1'b0;
            e_resp    <= 1'b0;
            e_time    <= 1'b0;
            e_map     <= 1'b0;
            e_proto   <= 1'b0;
            m_awvalid <= 1'b0;
            m_awaddr  <= '0;
            m_awlen   <= '0;
            wp        <= '0;
            rp        <= '0;
            have      <= '0;
            w_left    <= '0;
            owed      <= '0;
            off       <= '0;
            ask       <= '0;
            want      <= '0;
            looked    <= 1'b0;
            wait_cnt  <= '0;
        end else begin
            fin    <= 1'b0;
            looked <= run && !go;
            if (clear && quiet) begin
                e_resp  <= 1'b0;
                e_time  <= 1'b0;
                e_map   <= 1'b0;
                e_proto <= 1'b0;
            end

            // bursts
            if (m_awvalid && m_awready) m_awvalid <= 1'b0;
            if (sent)                   w_left    <= w_left - 5'd1;
            if (go) begin
                m_awvalid <= 1'b1;
                m_awaddr  <= {map_base, off[CHUNK_LG-1:4], 4'd0};
                m_awlen   <= {3'd0, len} - 8'd1;
                w_left    <= len;
                off       <= off + {23'd0, len};
                ask       <= ask - {24'd0, len};
            end
            if (run && looked && ask != '0 && !map_ok) e_map <= 1'b1;

            // confirmations
            owed <= owed + {3'd0, go} - {3'd0, b_ok};
            if (b_ok && m_bresp[1]) e_resp  <= 1'b1;
            if (m_bvalid && !b_ok)  e_proto <= 1'b1;

            if (quiet || (m_awvalid && m_awready) || sent || m_bvalid) wait_cnt <= '0;
            else if (wait_cnt < limit)                                 wait_cnt <= wait_cnt + 32'd1;
            else if (limit != '0)                                      e_time   <= 1'b1;

            // buffer
            if (push) begin
                wp   <= wp + 1'b1;
                want <= want - 29'd1;
            end
            if (sent) rp <= rp + 1'b1;
            have <= have + {{BUF_LG{1'b0}}, push} - {{BUF_LG{1'b0}}, sent};

            if (run && !err && ask == '0 && quiet) begin
                fin <= 1'b1;
                run <= 1'b0;
            end else if (stop || err) run <= 1'b0;
            if (!run && w_left == '0) begin         // a started burst still needs its beats
                have <= '0;
                rp   <= wp;
            end

            if (cmd_valid && cmd_ready) begin
                run    <= 1'b1;
                off    <= cmd_off;
                ask    <= cmd_beats;
                want   <= cmd_beats;
                looked <= 1'b0;
            end
        end
endmodule
`default_nettype wire
