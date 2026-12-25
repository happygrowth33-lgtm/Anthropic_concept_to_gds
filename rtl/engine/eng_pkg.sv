// eng_pkg: sizes of the expert engine and the messages from its dispatcher to the channels.
//
// All channels of a stack hang on one chain that starts at the dispatcher: four lanes of
// activation words and one lane of commands. A command is one of the records below.
`default_nettype none
package eng_pkg;
    localparam int TOK_W = 10;                  // tokens of a layer: 1,024
    localparam int K_W   = 3;                   // choices of a token: 8
    localparam int ID_W  = TOK_W + K_W;         // a choice {token, slot}; as many rows of results in a layer
    localparam int G_W   = 9;                   // experts of a layer: 512
    localparam int E_W   = 7;                   // of these on one stack: 128
    localparam int ROW_W = 5;                   // token rows of a tile: 32
    localparam int XB_W  = 10;                  // activation RAM of a row: 4 banks of 1,024 words
    localparam int LN_W  = 7;                   // inputs of an expert / 64: up to 128
    localparam int Q_W   = 3;                   // lots in work: 8
    localparam int S_W   = 2;                   // spaces for the inputs of gate and up: 4
    localparam int PN_W  = 10;                  // parts are numbered modulo 1,024
    localparam int PG_W  = 22;                  // flash page of a lane
    localparam int HM_W  = 24;                  // 256-byte word of a channel's HBM
    localparam int GD_W  = 4;                   // groups of a down part on one channel: 16
    localparam int PS_W  = 1 + ID_W + GD_W;     // store of the down results: {layer modulo 2, row, group}
    localparam int NQ    = 1 << Q_W;
    localparam int NS    = 1 << S_W;

    // PT: read this part from flash. TK: tokens for a part. RJ: tokens for a part that stays in HBM.
    // RD: a term of a token's sum, the last one marked.
    typedef enum logic [1:0] {PT, TK, RJ, RD} op_t;
    typedef struct packed {
        logic               kind;               // 0: gate and up, 1: down
        logic [1:0]         layer;              // modulo 4
        logic [PG_W-1:0]    page;
    } pt_t;
    typedef struct packed {
        logic               kind;
        logic [Q_W-1:0]     q;                  // the lot; results come back with {kind, q}
        logic [ROW_W:0]     tok;                // 0: nobody wants this part
        logic               last;               // no further lot for this part
        logic [XB_W-1:0]    x;                  // activations start here, address in a bank
        logic [ID_W:0]      row;                // where the results of the first token go
        logic [PN_W-1:0]    part;
    } tk_t;
    typedef struct packed {
        logic               kind;
        logic [Q_W-1:0]     q;
        logic [ROW_W:0]     tok;
        logic [1:0]         layer;
        logic [XB_W-1:0]    x;
        logic [ID_W:0]      row;
        logic [HM_W-1:0]    addr;
    } rj_t;
    typedef struct packed {
        logic [TOK_W-1:0]   token;
        logic               last;
        logic [15:0]        gate;
        logic [ID_W:0]      row;
    } rd_t;
    localparam int CM_W  = $bits(rj_t);         // the longest

    // Name of a row of results. A tile gives {kind, q} back with every row of a lot.
    typedef struct packed {
        logic               kind;
        logic [Q_W-1:0]     q;
        logic [5:0]         grp;
        logic [ROW_W-1:0]   row;
    } yr_t;

    // Places for commands in a channel. The dispatcher keeps count, so nothing is ever turned away.
    localparam int PT_LG = 2;
    localparam int TK_LG = 4;
    localparam int RD_LG = 4;

    // Events that the dispatcher sees once every channel has had them.
    localparam int EV_PT   = 0;                 // a part has been taken over by the channel
    localparam int EV_TK   = 1;                 // so have tokens
    localparam int EV_RD   = 2;                 // and a term
    localparam int EV_PART = 3;                 // a part has come from flash
    localparam int EV_DOWN = 4;                 // [EV_DOWN + q]: all down results of lot q are stored
    localparam int EV_W    = EV_DOWN + NQ;
endpackage
`default_nettype wire
