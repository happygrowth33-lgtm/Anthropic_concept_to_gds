// twin_random: random numbers made from the time, for the parts of the bench of which each of the two dies in die_twin holds its own copy:
// both have to draw the same.
`timescale 1ps/1ps
package twin_random;
    function automatic int unsigned draw();
        logic [63:0] x = 64'($time) + 64'h9E37_79B9_7F4A_7C15;
        x = (x ^ (x >> 30)) * 64'hBF58_476D_1CE4_E5B9;
        x = (x ^ (x >> 27)) * 64'h94D0_49BB_1331_11EB;
        return 32'(x >> 31);
    endfunction
    function automatic int unsigned below(int unsigned high);           // 0 to high
        return draw() % (high + 1);
    endfunction
endpackage
