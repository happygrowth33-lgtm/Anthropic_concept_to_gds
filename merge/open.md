## What is open, and with whom

| point | owner | state |
|---|---|---|
| Part 2 of the freeze (level of the die, link, adapter; 49 files, `frozen/die.candidate.md5`) | die bench, coordinator | waits for 1,024 starts with the open core as the other end (256 done; 1,024 with `npu_host` done; none dead) and the run with 16 channels on the repaired files: done on 25 December, 23:26 UTC, passed |
| The link after the repair | link | done by its owner (22:12): 36 of 36 with the open core and with `npu_host`, 34 of 34 with the model, wire format 14, bandwidth 12, 300 random starts, 50 of 50 planted bugs; of these the merge has repeated the wire format (14 of 14) and the function against the model (35 of 36: `second_session` is not made for this model and is started by its name although it is marked to be skipped); of the 18 planted bugs of the open core's end 14 are caught; the four others lie, by its owner's note, in parts that only the open core's own device end used |
| Rows of `tb/hbf_die` on the set: eight of twelve fit today (`python tb/hbf_die/run.py check`) | die bench | `stack`, `link`, `func` with 2 channels and `real` are to be repeated; the folder in the set is theirs of 22:03 (`work_hbf_die/mrg`) |
| `tb/hbf_boot` on the set | boot | first start, service, warm start, power cuts and silent planes passed (its note); open: 22 older tests (passed on the state before the last change), `time` at full size, all 76 planted bugs |
| `tb/hbf_strip` (strip of the channel against the RTL) | chan | not finished, not in the set |
| New attention tile (`attn_turn`, `attn_spine`, `attn_trunk`, new `attn_group`, `attn_head`, `attn_tile`) | npu | not in the set; its layouts of 21:17 were made from it. The set holds the older tile with its bench; `tb/attn/synth.py` names two files that no longer exist (`fp8_row`, `attn_gather`) |
| Text-only patch for round two (`round2/text_only.patch`, 8 files) | integration | ready; the synthesis reads the same circuit before and after (`round2/proof.json`); not simulated |
| Register JOB bits 15:0 show left-overs until the first Secure Erase | csr | round two: show 0 while SE = 0 |
| A copy of the tables is not read back after it was written; a silent plane takes its partner along | boot | round two, points 19 and 20; two marked tests show them (`known_*`) |
| `rules/evidence.py`: the class for `tb/hbf_csr` takes no notice of `MGT=`; `load()` does not find neighbours of a bench (`as_read`) | rules | not repaired; `rows.py` works around both |
| 114 stored results (60 files) ran on older circuits | owners of the benches | list below; four that decide confirmed requirements are in the queue |
| `results/link_slice.json` decides a requirement, its bench is not in the repository | npu | bench to be found, or the requirement judged from another result |
| Planted bugs on the set | each block | every planted text is found exactly once in the set; no list has run on it as a whole |
| Shared folder: 30 of the 59 files of the channel stand there in an older form | coordinator | settled when the set becomes the content of `main` |
| `tb/hbf_ecc/gates_ind.py` | dec | left out on its owner's word |

## False alarms of the simulator

- An assertion that joins two properties with `and` is not switched off by `disable iff` if both halves fail at the first clock edge (Verilator 5.054): `hbf_csr.sv` line 742, `hbf_wr_ld.sv` line 173. Split in the round-two patch.
- `tb/hbf/run.py read` with SEED=2 stops at 1,000 ps in `hbf_rd_dir.sv` line 261: random values before the first clock edge.
