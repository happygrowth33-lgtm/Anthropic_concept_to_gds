# Work whose merge with `rtl/` is still open

Two designers worked on copies of the repository. The files listed below will replace the ones of the same name in `rtl/` and `tb/`.

**Which files count.** Both folders are whole copies, so that each can be run on its own. Only these files are newer here than in `rtl/` and `tb/`:

| Folder | Files that belong to the merge |
|---|---|
| `expert_engine/` | `rtl/engine/`, `rtl/weight_stage.sv`, `rtl/m4_slice.sv`, `rtl/mac_tile_fp4.sv`, `tb/engine/`, `tb/tb_m4.sv` |
| `fp4_tile/` | `rtl/pe_group_fp4.sv`, `rtl/pe_row_fp4.sv`, `rtl/mac_tile_fp4.sv`, `rtl/weight_stage.sv` and their tests |

`mac_tile_fp4.sv` and `weight_stage.sv` differ between the two folders and have to be merged by hand. Every other file here is the same as in `rtl/` and `tb/`, or older; then the one there counts. The most important case is the flash
reader `hbf_rd_lane.sv` with its bench (`hbf_ch_model.sv`, `tb_channel.sv`, `test_channel.py`): the copies here date from before it learned to ask again when the base die says "not now". A merge must not bring them back. The expert
engine has not been run with the new reader yet; that belongs to the merge, too.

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
