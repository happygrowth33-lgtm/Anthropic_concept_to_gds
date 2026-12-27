// Full read interface between the engine lanes and the AXI-over-UCIe hosts.
package connected_pkg;
    typedef struct packed {
        logic valid;
        logic [13:0] id;
        logic [35:0] addr;
        logic [7:0] len;
        logic [8:0] user;
    } req_t;
    typedef struct packed {
        logic valid;
        logic [13:0] id;
        logic [511:0] data;
        logic [8:0] user;
        logic [2:0] resp;
        logic last;
    } rsp_t;
endpackage
