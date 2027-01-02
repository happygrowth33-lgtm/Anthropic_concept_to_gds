// Written by tb/hbm/hbm4_cfg.py from hbm4_params.json. Do not edit.
// Device timings in device clocks, controller settings in controller cycles of 1 ns.
package hbm4_cfg_pkg;
    typedef struct packed {
        int num;
        int den;
        int tCCDS;
        int tCCDL;
        int tCCDR;
        int tRCDRD;
        int tRCDWR;
        int tRP;
        int tRAS;
        int tRC;
        int tRRDS;
        int tRRDL;
        int tFAW;
        int tRTP;
        int tWR;
        int tWTRS;
        int tWTRL;
        int RL;
        int WL;
        int tPPD;
        int tREFI;
        int tRFCab;
        int tRFCpb;
        int tRREFD;
        int refresh_postpone;
        int refpb_set;
        int BL;
        int tRTW;
    } hbm4_dev_t;

    localparam int HBM4_SID   = 3;
    localparam int HBM4_ROWS  = 12288;
    localparam int PHY_CMD    = 4;
    localparam int PHY_RD     = 6;
    localparam real E_ACT      = 2028.60;   // pJ
    localparam real E_RD       = 1025.45;   // pJ
    localparam real E_WR       = 676.64;   // pJ
    localparam real E_REFAB    = 47958.75;   // pJ
    localparam real E_REFPB    = 2997.42;   // pJ
    localparam real E_STANDBY  = 93.35;   // pJ per ns

    // preset: 0 slow, 1 ccdl4, 2 fast
    function automatic hbm4_dev_t hbm4_dev(input int rate, input int preset);
        case (rate * 10 + preset)
            80000: return '{2, 1, 2, 5, 4, 39, 32, 33, 66, 96, 5, 7, 32, 12, 42, 9, 13, 32, 13, 2, 7800, 900, 480, 16, 8, 16, 2, 27};
            80001: return '{2, 1, 2, 4, 4, 39, 32, 33, 66, 96, 5, 7, 32, 12, 42, 9, 13, 32, 13, 2, 7800, 900, 480, 16, 8, 16, 2, 27};
            80002: return '{2, 1, 2, 4, 3, 32, 19, 30, 57, 90, 4, 4, 24, 8, 32, 9, 13, 20, 4, 2, 7800, 900, 480, 16, 8, 16, 2, 24};
            default: return '{75, 32, 2, 6, 4, 46, 38, 39, 78, 113, 6, 9, 38, 15, 50, 11, 16, 38, 16, 2, 9140, 1055, 563, 19, 8, 16, 2, 31};
            93751: return '{75, 32, 2, 4, 4, 46, 38, 39, 78, 113, 6, 9, 38, 15, 50, 11, 16, 38, 16, 2, 9140, 1055, 563, 19, 8, 16, 2, 31};
            93752: return '{75, 32, 2, 4, 3, 38, 23, 36, 67, 106, 5, 5, 29, 10, 38, 11, 16, 24, 5, 2, 9140, 1055, 563, 19, 8, 16, 2, 28};
            96000: return '{12, 5, 2, 6, 4, 47, 39, 40, 80, 116, 6, 9, 39, 15, 51, 11, 16, 39, 16, 2, 9360, 1080, 576, 20, 8, 16, 2, 32};
            96001: return '{12, 5, 2, 4, 4, 47, 39, 40, 80, 116, 6, 9, 39, 15, 51, 11, 16, 39, 16, 2, 9360, 1080, 576, 20, 8, 16, 2, 32};
            96002: return '{12, 5, 2, 4, 3, 39, 23, 36, 69, 108, 5, 5, 29, 10, 39, 11, 16, 24, 5, 2, 9360, 1080, 576, 20, 8, 16, 2, 28};
            110000: return '{11, 4, 2, 7, 4, 54, 44, 46, 91, 132, 7, 10, 44, 17, 58, 13, 18, 44, 18, 2, 10725, 1238, 660, 22, 8, 16, 2, 36};
            110001: return '{11, 4, 2, 4, 4, 54, 44, 46, 91, 132, 7, 10, 44, 17, 58, 13, 18, 44, 18, 2, 10725, 1238, 660, 22, 8, 16, 2, 36};
            110002: return '{11, 4, 2, 4, 3, 44, 27, 42, 79, 124, 6, 6, 33, 11, 44, 13, 18, 28, 6, 2, 10725, 1238, 660, 22, 8, 16, 2, 32};
        endcase
    endfunction

    function automatic hbm_pkg::hbm_cfg_t hbm4_ctl(input int rate, input int preset);
        case (rate * 10 + preset)
            80000: return '{7'd5, 7'd6, 7'd5, 7'd4, 7'd29, 7'd28, 4'd3, 5'd8, 4'd4, 6'd16, 6'd23, 6'd19, 7'd50, 6'd17, 7'd23, 7'd46, 5'd8, 9'd245, 9'd162, 6'd24, 8'd32, 8'd96, 8'd128, 8'd16, 8'd128, 5'd16, 8'd0, 1'd1};
            80001: return '{7'd4, 7'd6, 7'd4, 7'd4, 7'd29, 7'd28, 4'd3, 5'd8, 4'd4, 6'd16, 6'd23, 6'd19, 7'd50, 6'd17, 7'd23, 7'd46, 5'd8, 9'd245, 9'd162, 6'd24, 8'd32, 8'd96, 8'd128, 8'd16, 8'd128, 5'd16, 8'd0, 1'd0};
            80002: return '{7'd4, 7'd5, 7'd4, 7'd4, 7'd26, 7'd19, 4'd2, 5'd6, 4'd4, 6'd12, 6'd18, 6'd12, 7'd45, 6'd15, 7'd20, 7'd35, 5'd8, 9'd246, 9'd162, 6'd24, 8'd32, 8'd96, 8'd128, 8'd16, 8'd128, 5'd16, 8'd0, 1'd0};
            default: return '{7'd6, 7'd6, 7'd6, 7'd4, 7'd33, 7'd34, 4'd3, 5'd9, 4'd4, 6'd17, 6'd23, 6'd20, 7'd51, 6'd17, 7'd24, 7'd47, 5'd9, 9'd247, 9'd162, 6'd24, 8'd32, 8'd96, 8'd128, 8'd16, 8'd128, 5'd16, 8'd0, 1'd1};
            93751: return '{7'd4, 7'd6, 7'd4, 7'd4, 7'd33, 7'd34, 4'd3, 5'd9, 4'd4, 6'd17, 6'd23, 6'd20, 7'd51, 6'd17, 7'd24, 7'd47, 5'd9, 9'd247, 9'd162, 6'd24, 8'd32, 8'd96, 8'd128, 8'd16, 8'd128, 5'd16, 8'd0, 1'd0};
            93752: return '{7'd4, 7'd5, 7'd4, 7'd4, 7'd30, 7'd23, 4'd3, 5'd7, 4'd4, 6'd13, 6'd20, 6'd13, 7'd46, 6'd16, 7'd21, 7'd36, 5'd9, 9'd247, 9'd162, 6'd24, 8'd32, 8'd96, 8'd128, 8'd16, 8'd128, 5'd16, 8'd0, 1'd0};
            96000: return '{7'd6, 7'd6, 7'd6, 7'd4, 7'd34, 7'd34, 4'd3, 5'd9, 4'd4, 6'd17, 6'd23, 6'd20, 7'd51, 6'd17, 7'd24, 7'd47, 5'd9, 9'd246, 9'd162, 6'd24, 8'd32, 8'd96, 8'd128, 8'd16, 8'd128, 5'd16, 8'd0, 1'd1};
            96001: return '{7'd4, 7'd6, 7'd4, 7'd4, 7'd34, 7'd34, 4'd3, 5'd9, 4'd4, 6'd17, 6'd23, 6'd20, 7'd51, 6'd17, 7'd24, 7'd47, 5'd9, 9'd246, 9'd162, 6'd24, 8'd32, 8'd96, 8'd128, 8'd16, 8'd128, 5'd16, 8'd0, 1'd0};
            96002: return '{7'd4, 7'd5, 7'd4, 7'd4, 7'd30, 7'd23, 4'd3, 5'd7, 4'd4, 6'd13, 6'd20, 6'd13, 7'd45, 6'd15, 7'd20, 7'd35, 5'd9, 9'd246, 9'd162, 6'd24, 8'd32, 8'd96, 8'd128, 8'd16, 8'd128, 5'd16, 8'd0, 1'd0};
            110000: return '{7'd7, 7'd6, 7'd7, 7'd4, 7'd38, 7'd38, 4'd3, 5'd8, 4'd4, 6'd16, 6'd23, 6'd19, 7'd51, 6'd17, 7'd24, 7'd46, 5'd8, 9'd245, 9'd162, 6'd24, 8'd32, 8'd96, 8'd128, 8'd16, 8'd128, 5'd16, 8'd0, 1'd1};
            110001: return '{7'd4, 7'd6, 7'd4, 7'd4, 7'd38, 7'd38, 4'd3, 5'd8, 4'd4, 6'd16, 6'd23, 6'd19, 7'd51, 6'd17, 7'd24, 7'd46, 5'd8, 9'd245, 9'd162, 6'd24, 8'd32, 8'd96, 8'd128, 8'd16, 8'd128, 5'd16, 8'd0, 1'd0};
            110002: return '{7'd4, 7'd5, 7'd4, 7'd4, 7'd34, 7'd26, 4'd3, 5'd6, 4'd4, 6'd12, 6'd19, 6'd13, 7'd46, 6'd16, 7'd20, 7'd35, 5'd8, 9'd245, 9'd162, 6'd24, 8'd32, 8'd96, 8'd128, 8'd16, 8'd128, 5'd16, 8'd0, 1'd0};
        endcase
    endfunction
endpackage
