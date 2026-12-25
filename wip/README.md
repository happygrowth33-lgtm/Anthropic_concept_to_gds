# Work whose merge with `rtl/` is still open

Two designers worked on copies of the repository. Their files replace the ones of the same name in `rtl/` and `tb/`, but not all at once yet.

## `expert_engine/`
All that happens between the flash and the finished output of an expert for a quarter of one stack: routing of tokens, activations in, FP4 tiles, SwiGLU, sum over experts. Four
channels run together. Started from an older state of the repository, so `m4_slice.sv`, `mac_tile_fp4.sv`, `weight_stage.sv` and `vec/` differ from those in `rtl/`; the ones here belong to the engine.
Run it from inside the folder, for example `cd wip/expert_engine && python tb/engine/run.py lists`; the text at the top of that file lists the commands.
Measured: 190.9 to 192.2 GB/s per channel of 192 for DeepSeek-V4.1-Flash, 191.5 for MiniMax M4. In these runs, stand-ins with the right timing but without arithmetic take the place of the FP4 tiles, SwiGLU and HBM
(`python tb/engine/run.py speed`). Their result file is not in the repository yet. Notes: `docs/notes/notes_engine.md`, task: `docs/design/engine.md`.

## `fp4_tile/`
The FP4 tile cut into groups of 32 rows that are laid out once and placed four times. `pe_group_fp4.sv` is new, `pe_row_fp4.sv` and `mac_tile_fp4.sv` have changed ports.
The group is done (`gds/pe_group_fp4_7nm_asap7.gds.gz`), the layout of the tile is under way. To run its tests, copy the three RTL files over those in `rtl/` and `tb/test_fp4.py`, `tb/run.py` over those in `tb/`, then
`python tb/run.py fp4 ROWS=8`.
