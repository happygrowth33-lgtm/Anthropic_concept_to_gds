// hbf_wr_pkg: what the units of the write path of a channel (hbf_wr_core) have in common.
`default_nettype none
package hbf_wr_pkg;
    import hbf_pkg::*;

    // {information, status} of table 13. Status 0x3 has no information: AWUSER[1:0] is kept there on the way,
    // hbf_wr_ans puts it where it belongs.
    typedef logic [6:0] code_t;
    localparam code_t C_OK    = 7'h00;
    localparam code_t C_ADDR  = {3'd0, 4'h1};   // outside the capacity, or the block is retired
    localparam code_t C_OVER  = {3'd0, 4'h2};   // has been written already
    localparam code_t C_FIELD = {3'd0, 4'h3};
    localparam code_t C_LIMIT = {3'd0, 4'h4};   // too many pages are waiting
    localparam code_t C_TIME  = {3'd0, 4'h5};   // not complete in time
    localparam code_t C_SKIP  = {3'd1, 4'h6};   // a page before this one is missing
    localparam code_t C_PREV  = {3'd2, 4'h6};   // a page before this one could not be programmed
    localparam code_t C_PROG  = {3'd0, 4'h7};   // could not be programmed
    localparam code_t C_HEAT  = {3'd1, 4'h9};   // severe throttling
    localparam code_t C_STOP  = {3'd3, 4'hD};   // the channel is being stopped; like hbf_route

    // a write command as it waits at its port
    typedef struct packed {
        logic [ID_W-1:0]    id;
        logic [PAGE_W-1:0]  page;
        logic [BEAT_W-1:0]  beat;               // first beat
        logic [7:0]         len;                // beats - 1
        code_t              code;               // what is wrong with it before anybody has looked at the page
    } cmd_t;
endpackage
`default_nettype wire
