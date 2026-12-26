// hbf_mcu_fw: takes a program from the host into the image that is not in use, checks it and changes over with the next start of the processor.
// All of it is a circuit: it works while the processor is held in reset, and no program can spoil it.
//
//   host: H_FWS number of bytes -> H_FWD word after word -> H_FWC -> H_FWR says when and how it ended
//   image: word 0 "HBFW" (0x57464248), 1 number of bytes, 2 version, 3 first instruction, ..., last word: CRC-32 of all words before it (the usual
//   one of zlib, lowest byte first)
// The checks read the image back from the memory. Only when all are passed it becomes the next one (`next`); otherwise it is thrown away, and the
// image in use, or the ROM, stays (specification 8.8). While a download is under way there is no next one but the one in use.
// The processor reads its image like a ROM: writes have no effect and are told. An image that does not work is dropped by the program in the ROM:
// then the other one, if there is a good one, is the next, and the dropped one does not come back.
//
// H_FWR: [3:0] 0 nothing yet, 1 good, 2 words are expected, 3 it is being checked; 8 wrong number of bytes, 9 too many words, 10 too few,
//   11 not an image, 12 the number of bytes in the image is another one, 13 CRC, 14 a word or a check without a start (or after a loss of
//   supply). An error stands until the next start, whatever is sent behind it
//   [5:4] image 1, 0 good, [6] image in use, [7] image of the next start, [31:16] words that have come
`default_nettype none
module hbf_mcu_fw #(
    parameter int BANK_LG = 15,                             // bytes of an image, a power of two
    localparam int AW     = BANK_LG - 2
) (
    input  wire                     clk,
    input  wire                     rst_n,
    input  wire                     kept_n,                 // low: the memories have lost what stood in them. rst_n falls in step with clk (hbf_rst)
    input  wire                     lost,                   // the same as a level: the core is held in reset, a download is over
    // host, one cycle each
    input  wire                     start,
    input  wire                     put,
    input  wire                     check,
    input  wire  [31:0]             d,
    output logic [31:0]             result,
    output logic                    over,                   // one cycle: a download has ended, good or bad
    // processor
    input  wire                     off,                    // it is in reset: the next image comes to its place
    input  wire                     drop,                   // one cycle: the image in use is not good after all; the other one is the next
    input  wire                     open,                   // writes are allowed (debugger)
    input  wire                     c_ce,
    input  wire                     c_we,
    input  wire  [3:0]              c_be,
    input  wire  [AW-1:0]           c_a,
    input  wire  [31:0]             c_d,
    output logic [31:0]             c_q,
    output logic                    c_bad,                  // one cycle: it has tried to write
    // memories, one port each, data one cycle after the address
    output logic [1:0]              m_ce,
    output logic [1:0]              m_we,
    output logic [1:0][3:0]         m_be,
    output logic [1:0][AW-1:0]      m_a,
    output logic [1:0][31:0]        m_d,
    input  wire  [1:0][31:0]        m_q
);
    localparam logic [31:0] MAGIC = 32'h5746_4248;
    typedef enum logic [3:0] {C_NONE = 0, C_GOOD = 1, C_TAKE = 2, C_READ = 3,
                              C_LEN = 8, C_MANY = 9, C_FEW = 10, C_MAGIC = 11, C_SIZE = 12, C_CRC = 13, C_ORDER = 14} code_t;
    code_t              code;
    logic [1:0]         good;
    logic               active, next;
    logic [AW:0]        words, n;                           // announced; taken, then read back
    logic               q_v, q_first, q_second, q_last, bad_magic, bad_size;
    logic [31:0]        crc, w;
    assign result = {16'(n), 8'd0, next, active, good, code};

    function automatic logic [31:0] crc32(input logic [31:0] c, input logic [31:0] x);
        logic [31:0] r;
        r = c ^ x;
        for (int i = 0; i < 32; i++) r = (r >> 1) ^ (32'hEDB8_8320 & {32{r[0]}});
        return r;
    endfunction

    // ------------------------------------------------------------ download
    logic writing, reading, len_ok;
    assign writing = put && code == C_TAKE && n != words;
    assign reading = code == C_READ && n != words;
    assign len_ok  = d[1:0] == 2'd0 && d >= 32'd32 && d <= 32'(1 << BANK_LG);
    assign w       = m_q[!active];
    always_ff @(posedge clk or negedge kept_n)
        if (!kept_n) begin
            good <= '0; active <= 1'b0; next <= 1'b0;
        end else begin
            if (off) active <= next;
            if (drop) begin
                good[active] <= 1'b0;
                next         <= good[!active] ? !active : active;
            end
            if (start && len_ok) begin                      // also a good one that has never been started goes
                next                        <= off ? next : active;
                good[off ? !next : !active] <= 1'b0;
            end else if (q_v && q_last && w == ~crc && !bad_magic && !bad_size) begin
                good[!active] <= 1'b1;
                next          <= !active;
            end
        end
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            code <= C_NONE; n <= '0; words <= '0; q_v <= 1'b0; over <= 1'b0;
        end else begin
            over <= 1'b0;
            q_v  <= reading;
            if (lost) begin
                code <= C_NONE;
                n    <= '0;
                q_v  <= 1'b0;
            end else if (start) begin
                n     <= '0;
                words <= d[2 +: AW + 1];
                code  <= len_ok ? C_TAKE : C_LEN;
                over  <= !len_ok;
                q_v   <= 1'b0;
            end else if (code == C_TAKE) begin
                if (writing)      n <= n + 1'b1;
                else if (put)   begin code <= C_MANY; over <= 1'b1; end
                else if (check) begin
                    n    <= '0;
                    code <= n == words ? C_READ : C_FEW;
                    over <= n != words;
                    if (n != words) n <= n;
                end
            end else if (code == C_READ) begin
                if (reading) n <= n + 1'b1;
                if (q_v && q_last) begin
                    code <= bad_magic ? C_MAGIC : bad_size ? C_SIZE : w != ~crc ? C_CRC : C_GOOD;
                    over <= 1'b1;
                end
            end else if ((put || check) && code < C_LEN) begin code <= C_ORDER; over <= 1'b1; end
        end
    always_ff @(posedge clk) begin
        q_first  <= n == '0;
        q_second <= n == (AW+1)'(1);
        q_last   <= n == words - 1'b1;
        if (code == C_TAKE) {crc, bad_magic, bad_size} <= {32'hFFFF_FFFF, 2'b00};
        else if (q_v) begin
            crc <= crc32(crc, w);
            if (q_first)  bad_magic <= w != MAGIC;
            if (q_second) bad_size  <= w != 32'({words, 2'b00});
        end
    end

    // ------------------------------------------------------------ memories: the processor has the image in use, the download the other one
    always_comb
        for (int b = 0; b < 2; b++) begin
            automatic logic mine = active == b[0];
            m_ce[b] = mine ? c_ce : writing || reading;
            m_we[b] = mine ? c_we && open : writing;
            m_be[b] = mine ? c_be : '1;
            m_a[b]  = mine ? c_a : n[AW-1:0];
            m_d[b]  = mine ? c_d : d;
        end
    assign c_q = m_q[active];
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) c_bad <= 1'b0;
        else        c_bad <= c_ce && c_we && !open;
endmodule
`default_nettype wire
