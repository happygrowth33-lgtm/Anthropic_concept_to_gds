> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# One set of files for tests, layouts and the repository

Kept by the coordinator. S = $S, M = this repository (shared folder of the base-die engineers).

## Why
The layouts were made from changed copies of the circuits. Today there are up to four versions of one file, tests run on one of them and layouts on another. The fail-closed builder of the ontology therefore confirms none of
our 20 requirements any more (0 confirmed, 10 conditional, 2 older than the circuit, 8 missed). A result only counts when circuit, test bench, layout and stored row are the same state.

## What has to come out
1. `merge/repo`: a git clone of `$S/push_new` (never push from it, never commit in push_new) in which `rtl/` and `tb/` hold ONE version of every file: the layout version of the circuit with every repair of the shared
   folder in it, and benches that fit it. Every bench of every block builds and passes on it.
2. `merge/merge.py` + `merge/table.toml`: the merge as a table that can be run again: for every file the source it is taken from, or "by hand" with the digests of all versions that went into it. When an owner changes a
   file later, `merge.py --check` names the files to look at again and nothing else.
3. `merge/report.md`: one line per file that had more than one version: which versions, what each side had changed, what was taken; and a list of open points with their owners.
4. The results of the runs on the merged set as rows with command, date and digest of the sources (the way of `rules/evidence.py` in `$S/rules_repo`), in `merge/results`.

## Where the versions are
| Copy | Owner (agent, address for SendMessage) | Owns |
|---|---|---|
| `M` | base die engineers wr, blk, csr, boot, die, top | everything not named below; newest `hbf_aon`, `hbf_base_die`, `hbf_sbreg*`, `hbf_rst`, `hbf_blk*`, `hbf_log`, `hbf_csr_job`, `hbf_csr_regs`, `hbf_wr_dir`, `hbf_wr_in`, `hbf_therm` |
| `lay/rtl_read` | read (ac73da4276cf8b9db) | `hbf_rd_*`, `hbf_ecc_dec`; bench tb/hbf |
| `lay/rtl_write` | write (a02122462f92cc775) | `hbf_wr_*` (split into ctl, dat, way), `hbf_dat`, `hbf_boot_dat`, `hbf_way`; bench tb/hbf_wr |
| `lay/rtl_host` | host (a43c40579067c1abd) | `hbf_route*`, `hbf_tap`, `hbf_adm_rt`, `hbf_mgt`, `hbf_csr`, `hbf_boot*`, `hbf_cmd`, `hbf_sync*`, `bch_dec_seq`; benches tb/hbf_csr, tb/hbf_boot, tb/hbf_blk (cmd), `hbf_sync_all` |
| `lay/rtl_link` | link (acd39013b13323965) | `rtl/link/hbf_link_*`; bench tb/link |
| `lay/rtl_dec2` | dec (ae3ddd484d51d0fc2) | `hbf_ecc/bch_dec`, `bch_root`, `gen_root.py` (dec2 is the final version, not dec); bench tb/hbf_ecc |
| `lay/rtl_die` | die, layout (a2e873327345944d6) | `hbf_die_{aon,band,chain,kit,pins,pkg}`, its `hbf_base_die` (registers to the core dies take data with the falling edge) |
| `lay/rtl_chan` | chan (af71bbf088a2c4b7d) | the strip: `hbf_base_die_ch`, `hbf_channel`; collects the others with `lay/chan/sync.sh`, `overlay.txt`, `tb_patch.py`: START FROM THIS, it is nearly the merged circuit already |
| `lay/rtl_npu` | npu (afb6b4daf3b5e598f) | NPU side: `npu_*`, `hbf_rd_lane*`, attention, vector, engine, tiles |
| `$S/ucie_repo` | adapter (a074463c5f6f72d80) | `rtl/ucie/ucie_adapter*`, tb/ucie/adapter; changes once more until the line "ucie_adapter final" in `docs/design/layout_news.md` |
| NPU/HBM findings | a1f2dda3f93e4f84a | last version of `rtl/hbf_rd_lane.sv` and of the HBM controller, soon |

Older states for a real three-way merge: the commits of `$S/push_new` (7d29c18 of 05:34, 63fb02e of 08:33, 3d981e5 of 09:27, a0997c3 of 16:20). The copies were taken at: link, npu 06:14; read 06:27; dec 09:34; die 13:45;
write 13:49; host 16:23. `git merge-file mine base theirs` with the commit nearest to the copy as base shows what each side has really changed.

## Rules
- Stage 1, the circuits: take chan's set, add dec2's decoder, the newest files of M, link's `hbf_link_rxq.sv` of 16:29, read's `hbf_rd_fill.sv` of 16:25, and for each file that both sides have changed check by a three-way comparison that NO change is
  lost (errata file `docs/design/hbf_die_errata.md`, news `docs/design/layout_news.md`, review answers `$S/pr1/answers/*.json` tell what each change was). In doubt ask the owner with a precise question; never decide a contradiction silently.
- Stage 2, the benches: owners of the layout have adapted their benches in their copies; the engineers in M have added tests since then. Merge both. A test that was in one of the versions must be in the merged one.
- Stage 3, run: first every bench built (a build that fails is a finding), then the quick lists, then the long ones, one process at a time, `nice 10`. Machine: 4 cores with a load of 50, 16 GB memory; look at `free -m` before each start, never
  more than 1.5 GB for one process, and at least 7 GB of free disk have to stay. The complete channel (tb/hbf_top) is run by top (a99fb18e53cb69b96) on your set, not by you: tell top when stage 1 and the bench of the channel are ready.
- Do not write into M, `$S/push_new` or anybody's copy. When everything passes, the coordinator makes the merged set the master and the owners take their files from there.
- Every number in a report comes from a run or a file. What was not run is written down as not run. Reports in plain English.
- Allowed to say "this cannot be merged yet, because ...": honest gaps are worth more than a set that only looks complete.
