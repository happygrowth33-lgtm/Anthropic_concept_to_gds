// way: a bundle of wires that takes HBF_WAY_PS, for tests of the die (run.py with WAY_PS=<ps> puts it into the inputs of hbf_die_band
// that belong to the always-on part). Bit CK is a clock; the other bits arrive 1 ns before it and 1 ns after it in turns.
// So the few channels of a test stand as far from the always-on part as the last ones on the die.
`default_nettype none
module way #(parameter int W = 1, parameter int CK = -1) (input wire [W-1:0] d, output logic [W-1:0] q);
    /* verilator lint_off SYNCASYNCNET */               // resets go along, some registers sample them as data
    logic [W-1:0] early, exact, late;
    /* verilator lint_on SYNCASYNCNET */
    initial begin early = d; exact = d; late = d; end
    always @(d) if ($realtime < 200ns) begin            // before power-up nothing is defined yet: the start values are no signals
        early <= d; exact <= d; late <= d;
    end else begin
        early <= #((`HBF_WAY_PS - 1000) * 1ps) d;
        exact <= #(`HBF_WAY_PS * 1ps) d;
        late  <= #((`HBF_WAY_PS + 1000) * 1ps) d;
    end
    for (genvar i = 0; i < W; i++) begin : g
        assign q[i] = i == CK ? exact[i] : i % 2 == 0 ? early[i] : late[i];
    end
endmodule
`default_nettype wire
