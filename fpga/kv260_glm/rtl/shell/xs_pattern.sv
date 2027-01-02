// The test pattern: word i (32 bits, little endian) of a run depends on seed and i alone, so that C and Python can make any part of it.
//   x = seed ^ i;  x ^= x << 13;  x ^= x >> 17;  x ^= x << 5
// The steps can be undone, so no two words of a run are equal: a beat in the wrong place is always seen.
`default_nettype none
module xs_pattern (
    input  wire  [31:0]  seed,
    input  wire  [28:0]  beat,                  // words 4 beat .. 4 beat + 3
    output logic [127:0] data
);
    function automatic logic [31:0] mix(input logic [31:0] v);
        logic [31:0] x;
        x = v;
        x = x ^ {x[18:0], 13'd0};
        x = x ^ {17'd0, x[31:17]};
        x = x ^ {x[26:0], 5'd0};
        return x;
    endfunction
    assign data = {mix(seed ^ {1'b0, beat, 2'd3}), mix(seed ^ {1'b0, beat, 2'd2}), mix(seed ^ {1'b0, beat, 2'd1}), mix(seed ^ {1'b0, beat, 2'd0})};
endmodule
`default_nettype wire
