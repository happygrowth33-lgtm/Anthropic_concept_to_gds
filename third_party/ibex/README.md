# Ibex

RISC-V core of lowRISC, https://github.com/lowRISC/ibex, commit `35c95d7a1324bcb6cd0a89c4276949301e8b4823` (24 December 2026), Apache License 2.0 (`LICENSE`, `NOTICE`, `CREDITS.md`). Only the files that `ibex_top` needs:

- `rtl/`: from `rtl/` of the repository. Second core in step, cache, PMP, tracer and CHERI parts are never switched on here, but `ibex_top` names their modules, so the files are needed.
- `prim/`: from `vendor/lowrisc_ip/ip/prim`, `prim_generic` and `dv/sv/dv_utils` (one file with macros).

Used by `rtl/soc/ctl_core.sv`: RV32IMC, multiplier with one cycle, bit instructions "balanced", Zcb and Zcmp, write-back stage, adder for branches, debug trigger; no cache, no PMP, no second core.

## Changes

| File | Change | Why |
|---|---|---|
| `rtl/ibex_top.sv`, line 732 | declaration and assignment of `unused_scramble_inputs` in two statements | a declaration with a value inside a generate block that is read again is refused by yosys-slang ("not a constant") |

Everything else is as it was.
