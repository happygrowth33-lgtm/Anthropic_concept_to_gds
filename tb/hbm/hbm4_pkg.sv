// Types of the HBM4 device model (simulation only).
package hbm4_pkg;
    typedef enum logic [2:0] {C_ACT, C_PRE, C_PREAB, C_REFPB, C_REFAB} row_e;

    typedef struct packed {
        logic        v;
        row_e        op;
        logic [1:0]  sid;           // stack ID
        logic        bg;            // bank group
        logic [2:0]  ba;            // bank in the group
        logic [13:0] row;
    } row_cmd_t;

    typedef struct packed {
        logic        v;
        logic        wr;
        logic        ap;            // auto-precharge
        logic [1:0]  sid;
        logic        bg;
        logic [2:0]  ba;
        logic [4:0]  col;
    } col_cmd_t;

    // One bit per rule. Several rules can be broken by one command.
    typedef enum int {
        V_ACT_OPEN, V_COL_CLOSED, V_REF_OPEN, V_ADDRESS, V_ROW_BUS,
        V_tRC, V_tRAS, V_tRP, V_tRCDRD, V_tRCDWR, V_tRRDS, V_tRRDL, V_tFAW,
        V_tCCDS, V_tCCDL, V_tCCDR, V_tRTW, V_tWTRS, V_tWTRL, V_tRTP, V_tWR, V_tPPD,
        V_tRFCab, V_tRFCpb, V_tRREFD, V_REF_SET, V_tREFI, V_WR_DATA, V_NUM
    } viol_e;

    typedef struct packed {
        logic [63:0] ck;            // device clocks since reset
        logic [63:0] act, pre, ap, rd, wr, refpb, refab;    // commands; ap: columns with auto-precharge
        logic [63:0] hit;           // columns that found their row open from an earlier column
        logic [63:0] busy;          // device clocks with data on the pins
        logic [63:0] raa;           // most activations of one bank between two of its refreshes
        logic [63:0] e_act, e_rd, e_wr, e_ref, e_bg;        // pJ
    } stat_t;

    // +pin_rate and +preset replace the parameters RATE and PRESET, so one program serves all of them.
    function automatic int run_rate(input int rate);
        if ($value$plusargs("pin_rate=%d", run_rate) == 0) run_rate = rate;
    endfunction
    function automatic int run_preset(input int preset);
        if ($value$plusargs("preset=%d", run_preset) == 0) run_preset = preset;
    endfunction

    // Contents of a cell that was never written: a function of its place in the stack.
    function automatic logic [255:0] init_cell(input int pc, input int key);
        logic [31:0] x;
        x = key * 32'h9E3779B1 ^ pc * 32'h85EBCA6B;
        x = (x ^ (x >> 15)) * 32'h2545F491;
        for (int i = 0; i < 8; i++) init_cell[32*i +: 32] = (x ^ (x >> 13)) + i * 32'h6C078965;
    endfunction

    function automatic int cell_key(input logic [1:0] sid, input logic bg, input logic [2:0] ba, input logic [13:0] row, input logic [4:0] col);
        return int'({7'd0, sid, bg, ba, row, col});
    endfunction

    // The cell of a word under the address map of the controller, written a second time with plain divisions
    function automatic int word_key(input int a, input int n_sid);
        int chunk;
        chunk = a / 64;
        word_key = cell_key(2'(chunk % n_sid), 1'(a % 2), 3'(chunk / n_sid % 8), 14'(chunk / n_sid / 8), 5'(a % 64 / 2));
    endfunction
endpackage
