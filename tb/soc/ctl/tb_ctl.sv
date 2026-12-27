// tb_ctl: ctl_core with everything that stands around it: ROM, RAM banks, memory of received packets, socket of the mesh, register bus, serial line, JTAG
// probe, pins of the base dies. The slow half of the models (what a node answers) is Python, bench.py; what has to happen in a certain cycle is here:
//   mesh out   every accepted packet goes to out_d / out_t [out_n % NQ]; si_ready falls at random; used[] counts places like the nodes would
//   mesh in    a packet in slot i is played at cycle in_t[i] or later, one per cycle, in the order of the slots from a running start; the ACKs of records come by
//              themselves (ack_auto), one per target, after a random time, but never from a node in ack_stop
//   register bus   answers after a random time or never; every access goes to rb_log
//   debugger   shifts j_n bits, clock of its own
// Memories give garbage in every cycle in which nobody has read them: whoever uses the output one cycle late finds out.
// With the macro TILE the block is ctl_tile, the controller with its own memories, the registers of the copy commands and the chains to the flash links. Then
// ram and rom here are a copy (written together with the real ones), and further models stand at the bottom: DMA of 32 channels, two chains, 1 GHz clock.
`timescale 1ns/1ps
`default_nettype none
`ifdef TILE
`define CORE dut.u_core
`else
`define CORE dut
`endif
module tb_ctl #(
    parameter bit MINI = 1'b0,              // soc.md section 18
    parameter bit PKT        = 1'b1,
    parameter int NSTK       = 2,
    parameter int UART_DIV   = 16,
    parameter int WD_START   = 60000,       // the ROM of the bench switches the watchdog off, the real one feeds it
    parameter int REG_LIMIT  = 2000,       // longer than two writes of the debugger over JTAG: an access from before a restart must live to see the new program
    parameter int SEND_LIMIT = 5000,
    parameter int READ_LIMIT = 5000,
    parameter bit SLOW_LIMITS = 1'b0        // 1: leave the limits of ctl_core as they are in the chip
) ();
`ifdef FAULTS
    initial if (!$value$plusargs("fault=%d", tb_fault::f)) tb_fault::f = 0;     // mutate.py
`endif
    localparam int NQ = 4096, NS = 256;
    logic clk = 1'b0, rst_n = 1'b1;
    always #1 clk = ~clk;                   // 500 MHz
    longint unsigned cyc = 0;
    always @(posedge clk) cyc <= cyc + 1;

    // ------------------------------------------------------------ memories
    logic               rom_re, pkm_we, pkm_re;
    logic [9:0]         rom_a;
    logic [31:0]        rom_q;
    logic [3:0]         ram_ce, ram_we;
    logic [3:0][3:0]    ram_be;
    logic [3:0][12:0]   ram_a;
    logic [3:0][31:0]   ram_d, ram_q;
    logic [6:0]         pkm_wa, pkm_ra;
    logic [604:0]       pkm_d, pkm_q;
    logic [31:0]        rom [0:1023], ram [0:32767];
    logic [604:0]       pkm [0:127];
    logic               load = 1'b0, dump = 1'b0, keep_q = 1'b1;
    logic [31:0]        mb_n = '0;
    string              f_rom, f_ram, f_dump;
    initial begin
        for (int i = 0; i < 32768; i++) ram[i] = $urandom;
        for (int i = 0; i < 1024; i++) rom[i] = 32'h0;
        for (int i = 0; i < 128; i++) for (int k = 0; k < 19; k++) pkm[i][32*k +: 32] = $urandom;
        if (!$value$plusargs("rom=%s", f_rom)) f_rom = "rom.hex";
        if (!$value$plusargs("ram=%s", f_ram)) f_ram = "ram.hex";
        if (!$value$plusargs("dump=%s", f_dump)) f_dump = "dump.hex";
    end
    logic [16:0] pk_a [0:63];               // words written from outside: for the memories of the tile
    logic [31:0] pk_d [0:63], pk_n = '0;
`ifdef TILE
    logic ld = 1'b0;
    always @(posedge load) begin
        $readmemh(f_rom, rom);
        $readmemh(f_ram, ram);
        for (int a = 0; a < 1024; a++) dut.u_mem.rom[a] = rom[a];
        ld = !ld;
    end
    for (genvar b = 0; b < 4; b++) begin : bank
        for (genvar i = 0; i < 4; i++) begin : lane
            int at = 0;
            always @(ld) for (int a = 0; a < 8192; a++) dut.u_mem.bank[b].lane[i].u_ram.mem[a] = ram[{2'(b), 13'(a)}][8*i +: 8];
            always @(pk_n) while (at != int'(pk_n)) begin
                if (pk_a[at % 64][16:15] == 2'(b)) dut.u_mem.bank[b].lane[i].u_ram.mem[pk_a[at % 64][14:2]] = pk_d[at % 64][8*i +: 8];
                at++;
            end
        end
    end
    assign {rom_re, rom_a, ram_ce, ram_we, ram_be, ram_a, ram_d}      = {dut.rom_re, dut.rom_a, dut.ram_ce, dut.ram_we, dut.ram_be, dut.ram_a, dut.ram_d};
    assign {pkm_we, pkm_re, pkm_wa, pkm_ra, pkm_d}                    = {dut.pkm_we, dut.pkm_re, dut.pkm_wa, dut.pkm_ra, dut.pkm_d};
`else
    always @(posedge load) begin $readmemh(f_rom, rom); $readmemh(f_ram, ram); end
`endif
    always @(posedge dump) $writememh(f_dump, ram);
    function automatic logic [604:0] junk();
        logic [607:0] j;
        for (int k = 0; k < 19; k++) j[32*k +: 32] = $urandom;
        return j[604:0];
    endfunction
    always @(posedge clk) begin
        rom_q <= rom_re ? rom[rom_a] : $urandom;
        for (int b = 0; b < 4; b++) begin
            ram_q[b] <= ram_ce[b] && !ram_we[b] ? ram[{2'(b), ram_a[b]}] : $urandom;
            if (ram_ce[b] && ram_we[b]) for (int i = 0; i < 4; i++) if (ram_be[b][i]) ram[{2'(b), ram_a[b]}][8*i +: 8] <= ram_d[b][8*i +: 8];
        end
        if (ram_ce[3] && ram_we[3] && ram_a[3] == 13'h1FFE) mb_n <= mb_n + 1;        // the program says something: a store to the last word but one
        if (pkm_we) pkm[pkm_wa] <= pkm_d;
        if (pkm_re) pkm_q <= pkm_we && pkm_wa == pkm_ra ? junk() : pkm[pkm_ra];
        else if (!keep_q) pkm_q <= junk();
    end

    // ------------------------------------------------------------ mesh, way out
    logic               si_valid, si_ready, so_valid;
    logic [633:0]       si_d, so_d;
    logic [633:0]       out_d [0:NQ-1];
    logic [63:0]        out_t [0:NQ-1];
    logic [31:0]        out_n = '0;
    int                 si_p = 256;                         // chance of ready, of 256
    int                 e_place = 0, e_ack = 0;             // packets without a place, ACKs of the bench without a packet (fault of the bench)
    logic [5:0]         used [0:16][0:9][0:2];
    logic               die = 1'b0;
    initial for (int y = 0; y < 17; y++) for (int x = 0; x < 10; x++) for (int k = 0; k < 3; k++) used[y][x][k] = '0;
    localparam int CTRL_Y = MINI ? 3 : 6;
    function automatic int room(input int x, input int y, input int k);         // soc.md 5.5
        if (MINI) begin
            if (y == 3 && x >= 1 && x <= 2) return k == 0 ? 16 : 0;
            if (y >= 1 && y <= 2 && x >= 1 && x <= 2) return k == 0 ? 4 : 0;
            if (x == 0 && y == 1) return k == 2 ? 1 : 4;
            return 0;
        end
        if (y == 6 && x >= 1 && x <= 8) return k == 0 ? 16 : 0;
        if (((y >= 1 && y <= 4) || (y >= 8 && y <= 11)) && x >= 1 && x <= 8) return k == 0 ? 4 : 0;
        if (x == 0 && (y == 4 || y == 8)) return k == 2 ? 1 : 4;
        if (x == 0 && y == 6) return k == 0 ? 8 : 0;        // the controller of the other die
        return 0;
    endfunction
    logic [9:0]  s_xm;                                      // the packet at the socket: header {kind, addr, bad, far, ym, xm}, extra, data
    logic [16:0] s_ym;
    logic [3:0]  s_kind, p_kind;
    logic [24:0] s_addr, p_addr;
    logic        s_far;
    assign {s_kind, s_addr} = si_d[576+29 +: 29];
    assign s_far = si_d[576+27];
    assign s_ym  = si_d[576+10 +: 17];
    assign s_xm  = si_d[576 +: 10];
    logic reply_valid, reply_ready, delivered;
    logic [633:0] reply, packet;
`ifdef DIE_MESH
    logic [3:0] in_src [0:NS-1], peer;
    wire [31:0] mesh_sent, mesh_received, mesh_copies;
    wire mesh_idle;
    mini_mesh u_mesh (.clk, .rst_n, .tx_valid(si_valid), .tx_ready(si_ready), .tx(si_d),
        .delivered, .packet, .reply_valid, .reply_ready, .reply, .src(peer), .rx_valid(so_valid), .rx(so_d),
        .sent(mesh_sent), .received(mesh_received), .copies(mesh_copies), .idle(mesh_idle));
`else
    assign {so_valid, so_d} = {reply_valid, reply};
    assign reply_ready = 1'b1;
    assign delivered = si_valid && si_ready;
    assign packet = si_d;
    always @(posedge clk) si_ready <= $urandom_range(255) < si_p;
`endif
    assign {p_kind, p_addr} = so_d[576+29 +: 29];
    always @(posedge clk) begin
        if (!rst_n) begin
            for (int y = 0; y < 17; y++) for (int x = 0; x < 10; x++) for (int k = 0; k < 3; k++) used[y][x][k] = '0;
        end else begin
            if (so_valid && p_kind == 4'd2 && p_addr[9:8] == 2'd2 && p_addr[21:19] < 3) begin     // a place is free again when its ACK is here
                if (used[p_addr[14:10]][p_addr[18:15]][p_addr[21:19]] == 0) e_ack++;
                else used[p_addr[14:10]][p_addr[18:15]][p_addr[21:19]]--;
            end
            if (delivered) begin
                out_d[out_n % NQ] <= packet;
                out_t[out_n % NQ] <= cyc;
                out_n <= out_n + 1;
            end
            if (si_valid && si_ready) begin
                if (s_kind == 4'd3 && ack_auto)
                    for (int y = 0; y < 17; y++) for (int x = 0; x < 10; x++) if (s_xm[x] && s_ym[y])
                        ak.push_back('{cyc + 64'($urandom_range(ack_hi, ack_lo)), 4'(x), 5'(y), s_addr[2:0]});
                if (s_kind == 4'd3 && s_far && !(s_xm == 10'd1 && s_ym == 17'd1 << CTRL_Y)) e_place++;       // nobody counts places at the other nodes of the other die
                if (s_kind == 4'd3 && s_addr[2:0] < 3)
                    for (int y = 0; y < 17; y++) for (int x = 0; x < 10; x++) if (s_xm[x] && s_ym[y]) begin
                        used[y][x][s_addr[2:0]]++;
                        if (int'(used[y][x][s_addr[2:0]]) > room(x, y, int'(s_addr[2:0]))) begin
                            e_place++;
                            if (e_place < 5) $display("%0t: record for node (%0d, %0d) queue %0d without a place", $time, x, y, s_addr[2:0]);
                        end
                    end
            end
        end
    end
    logic         was_v = 1'b0;
    logic [633:0] was_d;
    int           e_hold = 0;
    always @(posedge clk) begin
        if (rst_n && was_v && !(si_valid && si_d == was_d)) begin e_hold++; if (e_hold < 5) $display("%0t: packet taken back or changed before it was accepted", $time); end
        was_v <= rst_n && si_valid && !si_ready;
        was_d <= si_d;
    end

    // ------------------------------------------------------------ mesh, way in
    logic [633:0] in_d [0:NS-1];
    logic [63:0]  in_t [0:NS-1];
    logic         in_put [0:NS-1], in_got [0:NS-1];         // different: the slot is full
    logic [31:0]  in_n = '0, in_all = '0;                   // played, given by Python
    int           in_at = 0;
    typedef struct {logic [63:0] t; logic [3:0] x; logic [4:0] y; logic [2:0] q;} ack_t;
    ack_t         ak [$];
    logic         ack_auto = 1'b1, old_net = 1'b0;
    int           ack_lo = 20, ack_hi = 60, ak_n = 0;
    logic [9:0]   ack_stop [0:16];
    logic [29:0]  rl_d [0:1023];                            // places that Python gives back: {queue, ym, xm}, all nodes of the masks
    logic [31:0]  rl_n = '0;
    int           rl_at = 0;
    always @(posedge clk) while (rl_at != int'(rl_n)) begin
        for (int y = 0; y < 17; y++) for (int x = 0; x < 10; x++)
            if (rl_d[rl_at % 1024][x] && rl_d[rl_at % 1024][10 + y]) ak.push_back('{cyc, 4'(x), 5'(y), rl_d[rl_at % 1024][29:27]});
        rl_at++;
    end
    initial for (int y = 0; y < 17; y++) ack_stop[y] = '0;
    initial for (int i = 0; i < NS; i++) begin in_put[i] = 1'b0; in_got[i] = 1'b0; end
    always @(posedge clk) if (!rst_n || !reply_valid || reply_ready) begin
        automatic bit hit = 1'b0;
        reply_valid <= 1'b0;
        if (!rst_n && !old_net) begin                       // the network is reset together with the block; old_net: it is not, and old answers come later
            ak.delete();
            for (int i = 0; i < NS; i++) in_got[i] <= in_put[i];
            in_n <= in_all;
            hit = 1'b1;
        end
        ak_n <= ak.size();
        if (!hit && ak.size() != 0 && (in_n == in_all || $urandom_range(1) == 0))
            for (int i = 0; i < ak.size(); i++)
                if (!hit && ak[i].t <= cyc && !ack_stop[ak[i].y][ak[i].x]) begin
                    hit = 1'b1;
                    reply <= '0;
                    reply[511:0] <= {16{$urandom}};
                    reply[576 +: 58] <= {4'd2, 3'd0, ak[i].q, ak[i].x, ak[i].y, 2'd2, 8'd0, 2'd0, 17'd1 << CTRL_Y, 10'd1};          // {kind, addr {queue, x, y, what, place}, bad, far, ym, xm}
                    reply_valid <= 1'b1;
`ifdef DIE_MESH
                    peer <= ak[i].x == 0 ? 4'd8 : 4'(2*ak[i].y + ak[i].x - 1);
`endif
                    ak.delete(i);
                end
        if (!hit && in_n != in_all) for (int k = 0; k < NS; k++) begin
            automatic int i = (in_at + k) % NS;
            if (!hit && in_put[i] != in_got[i] && in_t[i] <= cyc) begin
                hit = 1'b1;
                in_got[i] <= in_put[i];
`ifdef DIE_MESH
                peer <= in_src[i];
`endif
                reply      <= in_d[i];
                reply_valid  <= 1'b1;
                in_n      <= in_n + 1;
                in_at     <= (i + 1) % NS;
            end
        end
        if (!hit || !rst_n) for (int k = 0; k < 20; k++) reply[31*k +: 31] <= 31'($urandom);
    end

    // ------------------------------------------------------------ register bus
    logic        reg_valid, reg_ready, reg_write;
    logic [23:0] reg_addr;
    logic [31:0] reg_wdata, reg_rdata;
    logic [3:0]  reg_strb;
    logic [31:0] rbm [int], rb_rom [0:32767];
    logic        rb_file = 1'b0;                            // slot 15 of the bus: a store with the contents of bus.hex
    logic        rb_clear = 1'b0;                           // every change empties the registers behind the bus
    always @(rb_clear) rbm.delete();
    string       f_bus;
    initial begin
        for (int i = 0; i < 32768; i++) rb_rom[i] = '0;
        if (!$value$plusargs("bus=%s", f_bus)) f_bus = "bus.hex";
    end
    always @(posedge rb_file) $readmemh(f_bus, rb_rom);
    logic [63:0] rb_log [0:1023];                           // {addr, strb, write, 3'b0, data}
    logic [31:0] rb_n = '0;
    int          rb_lat = 0, rb_cnt = 0, e_reg = 0;
    logic        rb_dead = 1'b0, rb_was = 1'b0;
    logic [60:0] rb_old;
    always @(posedge clk) begin
        reg_ready <= 1'b0;
        reg_rdata <= $urandom;
        rb_was    <= rst_n && reg_valid && !reg_ready;
        rb_old    <= {reg_write, reg_addr, reg_wdata, reg_strb};
        if (rst_n && rb_was && !(reg_valid && {reg_write, reg_addr, reg_wdata, reg_strb} == rb_old)) begin e_reg++; if (e_reg < 5) $display("%0t: register access taken back", $time); end
        if (rst_n && reg_valid && !reg_ready && !rb_dead) begin
            if (rb_cnt == 0) begin
                automatic int a = int'(reg_addr);
                automatic logic [31:0] w = rbm.exists(a) ? rbm[a] : reg_addr[23:20] == 4'hF && reg_addr[19:17] == 3'd0 ? rb_rom[reg_addr[16:2]] : 32'd0;
                reg_ready <= 1'b1;
                reg_rdata <= w;
                rb_cnt    <= $urandom_range(rb_lat);
                if (reg_write) begin
                    for (int i = 0; i < 4; i++) if (reg_strb[i]) w[8*i +: 8] = reg_wdata[8*i +: 8];
                    rbm[a] = w;
                end
                rb_log[rb_n % 1024] <= {reg_addr, reg_strb, reg_write, 3'd0, reg_write ? reg_wdata : w};
                rb_n <= rb_n + 1;
            end else rb_cnt <= rb_cnt - 1;
        end
    end

    // ------------------------------------------------------------ serial line
    logic       uart_rx = 1'b1, uart_tx, u_go = 1'b0, u_done = 1'b0, u_bad = 1'b0;
    int         u_div = UART_DIV, e_uart = 0;
    logic [7:0] u_byte, u_q [0:4095];
    logic [31:0] u_n = '0;
    always @(u_go) begin                                    // one byte towards the controller; u_bad: with a wrong stop bit
        uart_rx = 1'b0;
        #(2 * u_div);
        for (int i = 0; i < 8; i++) begin uart_rx = u_byte[i]; #(2 * u_div); end
        uart_rx = !u_bad;
        #(2 * u_div);
        uart_rx = 1'b1;
        u_done = !u_done;
    end
    always begin                                            // bytes from the controller
        automatic logic [7:0] b;
        @(negedge uart_tx);
        #(u_div);
        if (uart_tx == 1'b0) begin
            for (int i = 0; i < 8; i++) begin #(2 * u_div); b[i] = uart_tx; end
            #(2 * u_div);
            if (!uart_tx) e_uart++;
            u_q[u_n % 4096] = b;
            u_n = u_n + 1;
        end
    end

    // ------------------------------------------------------------ JTAG probe
    logic         tck = 1'b0, tms = 1'b1, trst_n = 1'b1, tdi = 1'b0, tdo, tdo_oe;
    logic         j_go = 1'b0, j_done = 1'b0;
    int           j_op = 0, j_n = 0, j_half = 7;            // 0: reset, 1: IR, 2: DR, 3: idle for j_n clocks
    logic [63:0]  j_in = '0, j_out = '0;
    task automatic tick(input logic ms, input logic di);
        tms = ms; tdi = di;
        #(j_half) tck = 1'b1;
        #(j_half) tck = 1'b0;
    endtask
    always @(j_go) begin
        if (j_op == 0) begin repeat (6) tick(1'b1, 1'b0); tick(1'b0, 1'b0); end
        else if (j_op == 3) repeat (j_n) tick(1'b0, 1'b0);
        else begin
            j_out = '0;
            tick(1'b1, 1'b0);
            if (j_op == 1) tick(1'b1, 1'b0);
            tick(1'b0, 1'b0);
            tick(1'b0, 1'b0);
            for (int i = 0; i < j_n; i++) begin
                tms = i == j_n - 1; tdi = j_in[i];
                #(j_half) j_out[i] = tdo; tck = 1'b1;
                #(j_half) tck = 1'b0;
            end
            tick(1'b1, 1'b0);
            tick(1'b0, 1'b0);
        end
        j_done = !j_done;
    end

    // ------------------------------------------------------------ the block
    logic [15:0]           strap = '0;
    logic [14:0]           irq_py = '0, irq_rnd = '0, irq_i;     // lines raised by a test; at random, taken back when the program writes 1 << cause to the last word of the RAM
    int                    irq_p = 0;                           // chance per cycle, of 65,536
    logic [NSTK-1:0]       st_resetsb_n, st_resetbd_n, st_refclk_en, st_ready = '0, st_cattrip = '0;
    logic [NSTK-1:0][3:0]  st_strap;
    logic [NSTK-1:0][2:0]  st_chipid;
    logic [NSTK-1:0][1:0]  st_temp = '0;
    logic                  hang, sleeping;
    logic                  dut_rst;
    assign dut_rst = `CORE.core_rst_n;
    assign irq_i = irq_py | irq_rnd;
    always @(posedge clk) begin
        automatic logic [14:0] n = irq_rnd;
        if (ram_ce[3] && ram_we[3] && ram_a[3] == '1) n &= ~ram_d[3][30:16];
        if (irq_p != 0 && $urandom_range(65535) < irq_p) n[$urandom_range(14)] = 1'b1;
        irq_rnd <= irq_p == 0 ? '0 : n;
    end
    localparam int RL = SLOW_LIMITS ? 4096 : REG_LIMIT, SL = SLOW_LIMITS ? 1 << 20 : SEND_LIMIT, DL = SLOW_LIMITS ? 1 << 16 : READ_LIMIT;
    logic [63:0] awake = '0;                                    // cycles in which the core was not asleep
    always @(posedge clk) if (rst_n && !sleeping) awake <= awake + 1;
`ifdef TILE
    logic s_clk = 1'b0, s_rst_n = 1'b0, s_r = 1'b0;
    initial begin #0.137; forever #0.5 s_clk = ~s_clk; end
    always @(posedge s_clk or negedge rst_n) if (!rst_n) {s_rst_n, s_r} <= '0; else {s_rst_n, s_r} <= {s_r, 1'b1};
    longint unsigned scyc = 0;
    always @(posedge s_clk) scyc <= scyc + 1;
    // DMA of the channels: takes a command when it likes; what it answers comes from Python, ev_d {0 end 1 error, channel 5, {code 4, lane 2, page 22} or {tag 8, err 4}}, one per channel and cycle
    localparam int NE = 8192;
    logic [31:0]        cp_valid, cp_ready = '0, dn_valid = '0, er_valid = '0;
    logic [75:0]        cp_d;
    logic [31:0][7:0]   dn_tag;
    logic [31:0][3:0]   dn_err, er_code;
    logic [31:0][21:0]  er_page;
    logic [31:0][1:0]   er_lane;
    logic [1:0]         win_open;
    logic [1:0][15:0]   win_close_in;
    logic [7:0]         share, cfg_open, cfg_erases;
    logic [15:0]        cfg_t_prog, cfg_t_erase, cfg_t_read;
    logic [24:0]        cfg_lo, cfg_hi;
    logic [83:0]        cp_log [0:1023];                        // {channel 8, command}
    logic [63:0]        cp_t [0:1023];
    logic [33:0]        ev_d [0:NE-1];
    logic [31:0]        cp_n = '0, ev_n = '0, ev_at = '0;
    int                 cp_p = 128;
    always @(posedge s_clk) begin
        automatic logic [31:0] had = '0;
        automatic int          at = int'(ev_at), n = 0;
        automatic bit          more = 1'b1;
        dn_valid <= '0;
        er_valid <= '0;
        for (int c = 0; c < 32; c++) begin
            cp_ready[c] <= $urandom_range(255) < cp_p;
            {dn_tag[c], dn_err[c], er_code[c]} <= 16'($urandom);
            {er_lane[c], er_page[c]}           <= 24'($urandom);
        end
        if (!s_rst_n) ev_at <= ev_n;
        else begin
            while (more && at != int'(ev_n)) begin
                automatic logic [33:0] e = ev_d[at % NE];
                automatic int          c = int'(e[32:28]);
                if (had[c]) more = 1'b0;
                else begin
                    had[c] = 1'b1;
                    if (e[33]) begin er_valid[c] <= 1'b1; {er_code[c], er_lane[c], er_page[c]} <= e[27:0]; end
                    else       begin dn_valid[c] <= 1'b1; {dn_tag[c], dn_err[c]} <= e[11:0]; end
                    at++;
                end
            end
            ev_at <= at;
            for (int c = 0; c < 32; c++) if (cp_valid[c] && cp_ready[c]) begin
                cp_log[(int'(cp_n) + n) % 1024] <= {8'(c), cp_d};
                cp_t[(int'(cp_n) + n) % 1024]   <= cyc;
                n++;
            end
            cp_n <= cp_n + n;
        end
    end
    // chains of the flash links: the answer comes from Python in the same moment, the way around takes some cycles; ln_dead: this chain is cut
    logic [1:0]         ch_v, ca_v = '0, link_irq = '0, ln_dead = '0;
    logic [1:0][52:0]   ch_o;
    logic [1:0][31:0]   ca_i;
    logic [52:0]        ln_c [0:1];
    logic [31:0]        ln_n [0:1], ln_a [0:1], ln_all = '0;    // commands so far of each chain, answer from Python, commands of both
    int                 ln_t [0:1];
    initial for (int w = 0; w < 2; w++) begin ln_t[w] = 0; ln_n[w] = '0; ln_a[w] = '0; end
    always @(posedge s_clk) if (ch_v != '0) ln_all <= ln_all + 1;
    always @(posedge s_clk) for (int w = 0; w < 2; w++) begin
        ca_v[w] <= 1'b0;
        ca_i[w] <= $urandom;
        if (ln_t[w] != 0) ln_t[w] <= ln_t[w] - 1;
        if (ln_t[w] == 1 && !ln_dead[w]) begin ca_v[w] <= 1'b1; ca_i[w] <= ln_a[w]; end
        if (ch_v[w]) begin ln_c[w] <= ch_o[w]; ln_n[w] <= ln_n[w] + 1; ln_t[w] <= $urandom_range(60, 18); end
        if (!s_rst_n) ln_t[w] <= 0;
    end
    ctl_tile #(
        .XN(MINI ? 3 : 10), .YN(MINI ? 4 : 13), .MY_Y(CTRL_Y),
        .ATT_X(MINI ? 10'h006 : 10'h1FE), .ATT_Y(MINI ? 17'h00006 : 17'h00F1E),
        .VEC_X(MINI ? 10'h006 : 10'h1FE), .VEC_Y(MINI ? 17'h00008 : 17'h00040),
        .ENG_Y(MINI ? 17'h00002 : 17'h00110), .PORT_LG(MINI ? 1 : 4),
        .NEAR0(MINI ? 0 : 5), .FAR0(0), .NEAR1(MINI ? 0 : 7), .FAR1(MINI ? 0 : 12),
        .UART_DIV(UART_DIV), .WD_START(WD_START), .REG_LIMIT(RL), .SEND_LIMIT(SL), .READ_LIMIT(DL)
    ) dut (
        .clk, .rst_n, .s_clk, .s_rst_n, .strap({strap[15:5], die, strap[3:0]}), .tck, .tms, .trst_n, .tdi, .tdo, .tdo_oe, .uart_rx, .uart_tx, .irq_i,
        .st_resetsb_n, .st_resetbd_n, .st_refclk_en, .st_strap, .st_chipid, .st_ready, .st_cattrip, .st_temp, .si_valid, .si_ready, .si_d, .so_valid, .so_d,
        .cp_valid, .cp_ready, .cp_d, .dn_valid, .dn_tag, .dn_err, .er_valid, .er_page, .er_lane, .er_code, .win_open, .win_close_in, .share,
        .cfg_t_prog, .cfg_t_erase, .cfg_t_read, .cfg_open, .cfg_lo, .cfg_hi, .cfg_erases, .ch_v, .ch_o, .ca_v, .ca_i, .link_irq, .hang, .sleeping);
    assign reg_valid = 1'b0;                                    // the register bus ends inside the tile
`else
    ctl_core #(.PKT(PKT), .NSTK(NSTK), .UART_DIV(UART_DIV), .WD_START(WD_START), .REG_LIMIT(RL), .SEND_LIMIT(SL), .READ_LIMIT(DL)) dut (
        .clk, .rst_n, .strap({strap[15:5], die, strap[3:0]}), .test_en(1'b0), .tck, .tms, .trst_n, .tdi, .tdo, .tdo_oe,
        .rom_re, .rom_a, .rom_q, .ram_ce, .ram_we, .ram_be, .ram_a, .ram_d, .ram_q, .pkm_we, .pkm_wa, .pkm_d, .pkm_re, .pkm_ra, .pkm_q,
        .uart_rx, .uart_tx, .reg_valid, .reg_ready, .reg_write, .reg_addr, .reg_wdata, .reg_strb, .reg_rdata, .irq_i,
        .st_resetsb_n, .st_resetbd_n, .st_refclk_en, .st_strap, .st_chipid, .st_ready, .st_cattrip, .st_temp,
        .si_valid, .si_ready, .si_d, .so_valid, .so_d, .hang, .sleeping);
`endif

    int p_pkt = int'(PKT), p_nstk = NSTK, p_div = UART_DIV, p_wd = WD_START, p_reg = RL, p_send = SL, p_read = DL;       // for Python

    // ------------------------------------------------------------ trace of the instructions, for check_isa.py
    logic        tr_on = 1'b0, tr_open = 1'b0;
    int          fd;
    string       f_trace;
    logic [31:0] lines;
    logic [31:0] pc_now;
    logic [63:0] n_insn = '0, int_t = '0;                   // instructions done; cycle in which the first instruction of the last handler was done
    initial if (!$value$plusargs("trace=%s", f_trace)) f_trace = "trace.txt";
    always @(posedge tr_on) begin fd = $fopen(f_trace, "w"); tr_open = 1'b1; end
    always @(negedge tr_on) if (tr_open) begin $fclose(fd); tr_open = 1'b0; end
    assign lines = {`CORE.nmi, `CORE.irq, 4'd0, `CORE.irq_uart, 3'd0, `CORE.irq_timer, 3'd0, `CORE.irq_soft, 3'd0};
    always @(posedge clk) if (rst_n && `CORE.core_rst_n && `CORE.u_core.rvfi_valid) begin
        pc_now <= `CORE.u_core.rvfi_pc_rdata;
        if (`CORE.u_core.rvfi_intr) int_t <= cyc;
        n_insn <= n_insn + 1;
        if (tr_open)                                        // order, pc, bits, trap, first of a trap, register, value, memory address, masks, data, pending, parts of a push, raw lines
            $fwrite(fd, "%x %x %x %x %x %x %x %x %x %x %x %x %x %x %x\n", `CORE.u_core.rvfi_order[31:0], `CORE.u_core.rvfi_pc_rdata, `CORE.u_core.rvfi_insn, `CORE.u_core.rvfi_trap, `CORE.u_core.rvfi_intr,
                    `CORE.u_core.rvfi_rd_addr, `CORE.u_core.rvfi_rd_wdata, `CORE.u_core.rvfi_mem_addr, `CORE.u_core.rvfi_mem_rmask, `CORE.u_core.rvfi_mem_wmask, `CORE.u_core.rvfi_mem_wdata, `CORE.u_core.rvfi_ext_pre_mip,
                    {`CORE.u_core.rvfi_ext_expanded_insn_valid, `CORE.u_core.rvfi_ext_expanded_insn_last}, `CORE.u_core.rvfi_ext_expanded_insn, lines);
    end
endmodule
`undef CORE
`default_nettype wire
