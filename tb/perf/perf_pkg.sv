// Numbers of the bench that are functions of what they belong to: nothing has to be stored, and tb/perf/ref_perf.py knows them, too.
package perf_pkg;
    function automatic logic [31:0] mix(input logic [31:0] k, input logic [31:0] salt);
        automatic logic [31:0] h = k ^ (salt * 32'h85EB_CA6B);
        h = h * 32'h9E37_79B1;
        h = h ^ (h >> 15);
        h = h * 32'h2545_F491;
        return h ^ (h >> 13);
    endfunction
    // An activation word {scale, 16 x E2M1}: any codes, any scale that is a number.
    function automatic logic [71:0] act(input logic [31:0] k);
        automatic logic [31:0] s = mix(k, 32'd3);
        act = {1'b0, s[6:0] == 7'h7F ? 7'h7E : s[6:0], mix(k, 32'd2), mix(k, 32'd1)};
    endfunction
    // inputs 16 n .. 16 n + 15 of the experts, for a token of a layer
    function automatic logic [71:0] x_word(input logic [3:0] layer, input logic [9:0] token, input logic [8:0] n);
        return act({9'd0, layer, token, n});
    endfunction
    // inputs 16 b .. 16 b + 15 of a down matrix, from one of the channels that are not here
    function automatic logic [71:0] far_word(input logic [3:0] layer, input logic [6:0] e, input logic [9:0] token, input logic [8:0] b);
        return act({2'b10, layer, e, token, b});
    endfunction
endpackage
