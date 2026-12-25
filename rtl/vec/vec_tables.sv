// Written by rtl/vec/gen_tables.py. Do not edit.
`default_nettype none
// sigmoid(-a) * 2**n, 13 fraction bits; index {n, 3 bits of fraction} of a * log2(e)
module vec_tab_sigmoid (
    input  wire  [6:0] i,
    output logic [12:0] base,
    output logic [9:0] slope
);
    always_comb
        unique case (i)
            7'd0: {base, slope} = 23'h4000b2;
            7'd1: {base, slope} = 23'h3d38b0;
            7'd2: {base, slope} = 23'h3a78b0;
            7'd3: {base, slope} = 23'h37b8ad;
            7'd4: {base, slope} = 23'h3504ab;
            7'd5: {base, slope} = 23'h3258a8;
            7'd6: {base, slope} = 23'h2fb8a4;
            7'd7: {base, slope} = 23'h2d28a0;
            7'd8: {base, slope} = 23'h555137;
            7'd9: {base, slope} = 23'h50792e;
            7'd10: {base, slope} = 23'h4bc122;
            7'd11: {base, slope} = 23'h473918;
            7'd12: {base, slope} = 23'h42d90c;
            7'd13: {base, slope} = 23'h3ea900;
            7'd14: {base, slope} = 23'h3aa4f4;
            7'd15: {base, slope} = 23'h36d4e9;
            7'd16: {base, slope} = 23'h665dba;
            7'd17: {base, slope} = 23'h5f75a3;
            7'd18: {base, slope} = 23'h58e98c;
            7'd19: {base, slope} = 23'h52b976;
            7'd20: {base, slope} = 23'h4ce15f;
            7'd21: {base, slope} = 23'h47654a;
            7'd22: {base, slope} = 23'h423d36;
            7'd23: {base, slope} = 23'h3d6522;
            7'd24: {base, slope} = 23'h71ba1e;
            7'd25: {base, slope} = 23'h6941fa;
            7'd26: {base, slope} = 23'h6159d7;
            7'd27: {base, slope} = 23'h59fdb8;
            7'd28: {base, slope} = 23'h532199;
            7'd29: {base, slope} = 23'h4cbd7b;
            7'd30: {base, slope} = 23'h46d161;
            7'd31: {base, slope} = 23'h415147;
            7'd32: {base, slope} = 23'h786a5d;
            7'd33: {base, slope} = 23'h6ef630;
            7'd34: {base, slope} = 23'h663606;
            7'd35: {base, slope} = 23'h5e1ddf;
            7'd36: {base, slope} = 23'h56a1ba;
            7'd37: {base, slope} = 23'h4fb998;
            7'd38: {base, slope} = 23'h495979;
            7'd39: {base, slope} = 23'h43755b;
            7'd40: {base, slope} = 23'h7c0e81;
            7'd41: {base, slope} = 23'h720e4f;
            7'd42: {base, slope} = 23'h68d220;
            7'd43: {base, slope} = 23'h6051f4;
            7'd44: {base, slope} = 23'h5881cd;
            7'd45: {base, slope} = 23'h514da8;
            7'd46: {base, slope} = 23'h4aad86;
            7'd47: {base, slope} = 23'h449566;
            7'd48: {base, slope} = 23'h7df694;
            7'd49: {base, slope} = 23'h73a65e;
            7'd50: {base, slope} = 23'h6a2e2d;
            7'd51: {base, slope} = 23'h617a00;
            7'd52: {base, slope} = 23'h5979d7;
            7'd53: {base, slope} = 23'h521db0;
            7'd54: {base, slope} = 23'h4b5d8d;
            7'd55: {base, slope} = 23'h45296c;
            7'd56: {base, slope} = 23'h7ef29e;
            7'd57: {base, slope} = 23'h747a67;
            7'd58: {base, slope} = 23'h6ade34;
            7'd59: {base, slope} = 23'h620e06;
            7'd60: {base, slope} = 23'h59f5db;
            7'd61: {base, slope} = 23'h5289b5;
            7'd62: {base, slope} = 23'h4bb991;
            7'd63: {base, slope} = 23'h45756f;
            7'd64: {base, slope} = 23'h7f6ea3;
            7'd65: {base, slope} = 23'h74e26a;
            7'd66: {base, slope} = 23'h6b3a38;
            7'd67: {base, slope} = 23'h625a09;
            7'd68: {base, slope} = 23'h5a35de;
            7'd69: {base, slope} = 23'h52bdb6;
            7'd70: {base, slope} = 23'h4be593;
            7'd71: {base, slope} = 23'h459970;
            7'd72: {base, slope} = 23'h7faea5;
            7'd73: {base, slope} = 23'h751a6d;
            7'd74: {base, slope} = 23'h6b663a;
            7'd75: {base, slope} = 23'h627e0a;
            7'd76: {base, slope} = 23'h5a55e0;
            7'd77: {base, slope} = 23'h52d9b8;
            7'd78: {base, slope} = 23'h4bf993;
            7'd79: {base, slope} = 23'h45ad72;
            7'd80: {base, slope} = 23'h7fcea7;
            7'd81: {base, slope} = 23'h75326d;
            7'd82: {base, slope} = 23'h6b7e3b;
            7'd83: {base, slope} = 23'h62920b;
            7'd84: {base, slope} = 23'h5a65e0;
            7'd85: {base, slope} = 23'h52e5b8;
            7'd86: {base, slope} = 23'h4c0594;
            7'd87: {base, slope} = 23'h45b571;
            7'd88: {base, slope} = 23'h7feea8;
            7'd89: {base, slope} = 23'h754e6f;
            7'd90: {base, slope} = 23'h6b923b;
            7'd91: {base, slope} = 23'h62a60c;
            7'd92: {base, slope} = 23'h5a75e1;
            7'd93: {base, slope} = 23'h52f1b8;
            7'd94: {base, slope} = 23'h4c1194;
            7'd95: {base, slope} = 23'h45c173;
            7'd96: {base, slope} = 23'h7feea8;
            7'd97: {base, slope} = 23'h754e6f;
            7'd98: {base, slope} = 23'h6b923b;
            7'd99: {base, slope} = 23'h62a60c;
            7'd100: {base, slope} = 23'h5a75e1;
            7'd101: {base, slope} = 23'h52f1b8;
            7'd102: {base, slope} = 23'h4c1194;
            7'd103: {base, slope} = 23'h45c173;
            7'd104: {base, slope} = 23'h7feea8;
            7'd105: {base, slope} = 23'h754e6f;
            7'd106: {base, slope} = 23'h6b923b;
            7'd107: {base, slope} = 23'h62a60c;
            7'd108: {base, slope} = 23'h5a75e1;
            7'd109: {base, slope} = 23'h52f1b8;
            7'd110: {base, slope} = 23'h4c1194;
            7'd111: {base, slope} = 23'h45c173;
            7'd112: {base, slope} = 23'h7feea8;
            7'd113: {base, slope} = 23'h754e6f;
            7'd114: {base, slope} = 23'h6b923b;
            7'd115: {base, slope} = 23'h62a60c;
            7'd116: {base, slope} = 23'h5a75e1;
            7'd117: {base, slope} = 23'h52f1b8;
            7'd118: {base, slope} = 23'h4c1194;
            7'd119: {base, slope} = 23'h45c173;
            7'd120: {base, slope} = 23'h7feea8;
            7'd121: {base, slope} = 23'h754e6f;
            7'd122: {base, slope} = 23'h6b923b;
            7'd123: {base, slope} = 23'h62a60c;
            7'd124: {base, slope} = 23'h5a75e1;
            7'd125: {base, slope} = 23'h52f1b8;
            7'd126: {base, slope} = 23'h4c1194;
            7'd127: {base, slope} = 23'h45c173;
        endcase
endmodule

// 1/sqrt(a), 14 fraction bits; index {a >= 2, 5 bits of fraction}
module vec_tab_rsqrt (
    input  wire  [5:0] i,
    output logic [13:0] base,
    output logic [7:0] slope
);
    always_comb
        unique case (i)
            6'd0: {base, slope} = 22'h3ffffa;
            6'd1: {base, slope} = 22'h3f05ef;
            6'd2: {base, slope} = 22'h3e16e4;
            6'd3: {base, slope} = 22'h3d32dc;
            6'd4: {base, slope} = 22'h3c56d2;
            6'd5: {base, slope} = 22'h3b84c9;
            6'd6: {base, slope} = 22'h3abbc3;
            6'd7: {base, slope} = 22'h39f8ba;
            6'd8: {base, slope} = 22'h393eb4;
            6'd9: {base, slope} = 22'h388aad;
            6'd10: {base, slope} = 22'h37dda8;
            6'd11: {base, slope} = 22'h3736a2;
            6'd12: {base, slope} = 22'h36949c;
            6'd13: {base, slope} = 22'h35f897;
            6'd14: {base, slope} = 22'h356192;
            6'd15: {base, slope} = 22'h34cf8e;
            6'd16: {base, slope} = 22'h344189;
            6'd17: {base, slope} = 22'h33b885;
            6'd18: {base, slope} = 22'h333381;
            6'd19: {base, slope} = 22'h32b27e;
            6'd20: {base, slope} = 22'h323479;
            6'd21: {base, slope} = 22'h31bb77;
            6'd22: {base, slope} = 22'h314473;
            6'd23: {base, slope} = 22'h30d170;
            6'd24: {base, slope} = 22'h30616d;
            6'd25: {base, slope} = 22'h2ff46a;
            6'd26: {base, slope} = 22'h2f8a68;
            6'd27: {base, slope} = 22'h2f2265;
            6'd28: {base, slope} = 22'h2ebd62;
            6'd29: {base, slope} = 22'h2e5b61;
            6'd30: {base, slope} = 22'h2dfa5d;
            6'd31: {base, slope} = 22'h2d9d5c;
            6'd32: {base, slope} = 22'h2d41b1;
            6'd33: {base, slope} = 22'h2c90a9;
            6'd34: {base, slope} = 22'h2be7a2;
            6'd35: {base, slope} = 22'h2b459b;
            6'd36: {base, slope} = 22'h2aaa94;
            6'd37: {base, slope} = 22'h2a168f;
            6'd38: {base, slope} = 22'h298789;
            6'd39: {base, slope} = 22'h28fe84;
            6'd40: {base, slope} = 22'h287a7f;
            6'd41: {base, slope} = 22'h27fb7b;
            6'd42: {base, slope} = 22'h278076;
            6'd43: {base, slope} = 22'h270a72;
            6'd44: {base, slope} = 22'h26986f;
            6'd45: {base, slope} = 22'h26296a;
            6'd46: {base, slope} = 22'h25bf68;
            6'd47: {base, slope} = 22'h255764;
            6'd48: {base, slope} = 22'h24f361;
            6'd49: {base, slope} = 22'h24925e;
            6'd50: {base, slope} = 22'h24345b;
            6'd51: {base, slope} = 22'h23d959;
            6'd52: {base, slope} = 22'h238056;
            6'd53: {base, slope} = 22'h232a54;
            6'd54: {base, slope} = 22'h22d651;
            6'd55: {base, slope} = 22'h228550;
            6'd56: {base, slope} = 22'h22364e;
            6'd57: {base, slope} = 22'h21e84b;
            6'd58: {base, slope} = 22'h219d49;
            6'd59: {base, slope} = 22'h215447;
            6'd60: {base, slope} = 22'h210d46;
            6'd61: {base, slope} = 22'h20c744;
            6'd62: {base, slope} = 22'h208342;
            6'd63: {base, slope} = 22'h204141;
        endcase
endmodule

// sine of a quarter turn, 12 fraction bits
module vec_tab_sine (
    input  wire  [5:0] i,
    output logic [11:0] base,
    output logic [6:0] slope
);
    always_comb
        unique case (i)
            6'd0: {base, slope} = 19'h00065;
            6'd1: {base, slope} = 19'h032e4;
            6'd2: {base, slope} = 19'h064e5;
            6'd3: {base, slope} = 19'h096e5;
            6'd4: {base, slope} = 19'h0c964;
            6'd5: {base, slope} = 19'h0fb63;
            6'd6: {base, slope} = 19'h12ce3;
            6'd7: {base, slope} = 19'h15e63;
            6'd8: {base, slope} = 19'h18fe3;
            6'd9: {base, slope} = 19'h1c161;
            6'd10: {base, slope} = 19'h1f1e2;
            6'd11: {base, slope} = 19'h222e0;
            6'd12: {base, slope} = 19'h252e0;
            6'd13: {base, slope} = 19'h282df;
            6'd14: {base, slope} = 19'h2b25e;
            6'd15: {base, slope} = 19'h2e15e;
            6'd16: {base, slope} = 19'h3105c;
            6'd17: {base, slope} = 19'h33e5b;
            6'd18: {base, slope} = 19'h36bdb;
            6'd19: {base, slope} = 19'h39959;
            6'd20: {base, slope} = 19'h3c5d8;
            6'd21: {base, slope} = 19'h3f1d7;
            6'd22: {base, slope} = 19'h41d56;
            6'd23: {base, slope} = 19'h447d5;
            6'd24: {base, slope} = 19'h47253;
            6'd25: {base, slope} = 19'h49bd1;
            6'd26: {base, slope} = 19'h4c450;
            6'd27: {base, slope} = 19'h4ec4f;
            6'd28: {base, slope} = 19'h513cd;
            6'd29: {base, slope} = 19'h53a4b;
            6'd30: {base, slope} = 19'h55fca;
            6'd31: {base, slope} = 19'h584c7;
            6'd32: {base, slope} = 19'h5a847;
            6'd33: {base, slope} = 19'h5cbc4;
            6'd34: {base, slope} = 19'h5edc3;
            6'd35: {base, slope} = 19'h60f40;
            6'd36: {base, slope} = 19'h62fbe;
            6'd37: {base, slope} = 19'h64ebd;
            6'd38: {base, slope} = 19'h66d3b;
            6'd39: {base, slope} = 19'h68ab9;
            6'd40: {base, slope} = 19'h6a737;
            6'd41: {base, slope} = 19'h6c2b4;
            6'd42: {base, slope} = 19'h6dcb3;
            6'd43: {base, slope} = 19'h6f630;
            6'd44: {base, slope} = 19'h70e2f;
            6'd45: {base, slope} = 19'h725ac;
            6'd46: {base, slope} = 19'h73baa;
            6'd47: {base, slope} = 19'h750a7;
            6'd48: {base, slope} = 19'h76426;
            6'd49: {base, slope} = 19'h77723;
            6'd50: {base, slope} = 19'h788a0;
            6'd51: {base, slope} = 19'h7989f;
            6'd52: {base, slope} = 19'h7a81c;
            6'd53: {base, slope} = 19'h7b619;
            6'd54: {base, slope} = 19'h7c298;
            6'd55: {base, slope} = 19'h7ce94;
            6'd56: {base, slope} = 19'h7d893;
            6'd57: {base, slope} = 19'h7e210;
            6'd58: {base, slope} = 19'h7ea0d;
            6'd59: {base, slope} = 19'h7f08b;
            6'd60: {base, slope} = 19'h7f609;
            6'd61: {base, slope} = 19'h7fa86;
            6'd62: {base, slope} = 19'h7fd84;
            6'd63: {base, slope} = 19'h7ff81;
        endcase
endmodule
`default_nettype wire
