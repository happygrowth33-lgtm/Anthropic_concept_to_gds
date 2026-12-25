> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Expert engine: notes (work in progress, 25 Dec 00:15 UTC)

## Bug in weight_stage (dev9, dev10, commit cdc8071) that others should take over now

A slot of the part table keeps `p_st`/`p_rp` of its last user until the stream arrives at it (cleared in `S_NEXT`).
If the last user was a part that nobody wanted and some of its groups had already been written into the ring, `p_st != p_rp`
stays. When the tokens of the slot's next user come before the stream does, `want` is set and tile B fetches groups that are not there:
wrong results, and more of them than the part has groups. It needs a slot to be used twice, which the tests in `tb/test_m4.py` never do
(3 layers x 6 experts x 2 parts = 36 parts, 64 slots).

Fix (rtl/weight_stage.sv, table updates): clear both counters when the slot is given out, and not in `S_NEXT`:

    if (pt_valid && pt_ready) begin ... p_st[pt_slot] <= '0; p_rp[pt_slot] <= '0; end

Found by `TESTS=many_tokens python tb/engine/run.py engine NCH=2 ROWS=4` in `engine_repo` (96 tokens, first and last expert wanted by nobody).
