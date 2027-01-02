// die_vec: the programs of the vector tiles stand in the RAM of every cluster from the beginning (die.cpp, vec=FILE), so that a run need not load them over the network.
// Bound into vec_mem; only for a die with the real vector tile.
`default_nettype none
module die_vec_image #(parameter int NCL = 1);
    import "DPI-C" context function longint die_vec_word(input int a);                          // eight bytes at byte a of the RAM of a cluster
    for (genvar c = 0; c < NCL; c++) begin : g_c
        for (genvar b = 0; b < 32; b++) begin : g_b
            initial for (int r = 0; r < 512; r++) cl[c].bank[b].u_ram.mem[r] = die_vec_word(256 * r + 8 * b);
        end
    end
endmodule
bind vec_mem die_vec_image #(.NCL(NCL)) u_die_vec ();
`default_nettype wire
