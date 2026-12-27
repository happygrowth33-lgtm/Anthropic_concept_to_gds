// mesh_pkg: what the parts of the network share: order of the ports, header of a word, kinds, the way of a word through one router.
//
// A word is {header, extra, data}; the header is on top, so its place does not move when the data get wider or narrower. The positions of the
// fields come from soc_rec_pkg, which studies/soc_arch/records.py writes for the circuits, the firmware and the tools. Widths of the data,
// depths of the queues and the shape of the mesh are parameters of the modules, because the two planes and the studies need different ones.
`default_nettype none
package mesh_pkg;
    import soc_rec_pkg::*;

    localparam int N_PORT = 5;                  // of a router
    localparam int P_OWN = 0, P_NORTH = 1, P_SOUTH = 2, P_WEST = 3, P_EAST = 4;
    localparam int L_NORTH = 0, L_SOUTH = 1, L_WEST = 2, L_EAST = 3;    // links of a node: port less one

    localparam int PLANE_MEM = 0, PLANE_SEC = 1;                        // memory plane, second plane
    localparam int XM_W = HDR_XM_W, YM_W = HDR_YM_W;                    // masks: columns 0 to 9, rows 0 to 16
    localparam int HDR_MEM = HDR_PLACE_LSB + HDR_PLACE_W;               // 68: the second plane has no place
    localparam int HDR_SEC = HDR_KIND_LSB + HDR_KIND_W;                 // 58
    localparam int EXTRA_W = 64;                                        // second plane, between header and data

    function automatic int hdr_w(input int plane);
        return plane == PLANE_MEM ? HDR_MEM : HDR_SEC;
    endfunction

    // The way of one word through one router: the outputs that get a copy, and what happens to the masks in the copies
    typedef struct packed {
        logic [N_PORT-1:0] to;                  // copies, bit = port
        logic              keep;                // the masks stay as they are: words for the other die, writes to a memory port
        logic              turn;                // the word leaves its column: copies to west and east are for this row only
        logic              mid;                 // from the bridge, for other rows: copies to north, south and own are for this column only
    } way_t;
    localparam int WAY_W = $bits(way_t);

    // shape of the product (soc.md, section 4)
    localparam int Y_MID_DEF = 6, TURN_N_DEF = 5, TURN_S_DEF = 7;
endpackage
`default_nettype wire
