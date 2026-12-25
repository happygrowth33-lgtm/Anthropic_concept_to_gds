| run | command | state of the set | verdict | tests | time | on the files of the set (a95cbcf)? |
|---|---|---|---|---|---|---|
| top.build | `BUILD_ONLY=1 python3 tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4` | 9ddfa77, 25 17:51 UT | passed | 0 passed, 0 failed | 2468 s | older: hbf_csr_pkg.sv, hbf_dat.sv, hbf_wr_ld.sv, hbf_boot.sv, hbf_boot_io.sv, hbf_therm.sv and 5 more |
| top.first_start | `CASE=\.first_start$ python3 tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4` | 9ddfa77, 25 18:33 UT | passed | 1 passed, 0 failed | 163 s | older: hbf_csr_pkg.sv, hbf_dat.sv, hbf_wr_ld.sv, hbf_boot.sv, hbf_boot_io.sv, hbf_therm.sv and 5 more |
| top.mixture | `CASE=\.mixture$ python3 tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4` | 9ddfa77, 25 18:35 UT | passed | 1 passed, 0 failed | 747 s | older: hbf_csr_pkg.sv, hbf_dat.sv, hbf_wr_ld.sv, hbf_boot.sv, hbf_boot_io.sv, hbf_therm.sv and 5 more |
| link.model | `python3 tb/link/run.py model` | afb2bf7, 25 18:48 UT | passed | 14 passed, 0 failed | 293 s | older: hbf_link_rx.sv, d2d_model.sv, tb_link.sv, link_lib.py, test_link.py |
| link.fmodel | `python3 tb/link/run.py func HOST=model` | afb2bf7, 25 18:53 UT | passed | 33 passed, 0 failed | 107 s | older: hbf_link_rx.sv, d2d_model.sv, tb_link.sv, link_lib.py, test_link.py |
| csr.parts | `python3 tb/hbf_csr/run.py regs,cmd,route,log,all PL_LG=4` | afb2bf7, 25 18:54 UT | passed | 0 passed, 0 failed | 620 s | older: bench.py, test_log.py |
| read.sw | `DEC=sw python3 tb/hbf/run.py read PL_LG=4` | afb2bf7, 25 19:24 UT | passed | 30 passed, 0 failed | 883 s | yes, circuits e719bae2593c |
| link.func | `python3 tb/link/run.py func` | afb2bf7, 25 20:05 UT | FAILED | 0 passed, 0 failed | 117 s | older: hbf_link_rx.sv, d2d_model.sv, tb_link.sv, link_lib.py, test_link.py |
| blk.cmd | `python3 tb/hbf_blk/run.py cmd PL_LG=4 STAGES=4 MR_LAT=2` | db4ba0b, 25 20:07 UT | passed | 8 passed, 0 failed | 260 s | yes, circuits 87cbaa6ced25 |
| csr.mgt2 | `python3 tb/hbf_csr/run.py regs,cmd,route,log,all PL_LG=4 MGT=2` | db4ba0b, 25 20:12 UT | passed | 63 passed, 0 failed, 1 skipped | 641 s | yes, circuits 427fca705aac |
| wr.write | `python3 tb/hbf_wr/run.py write PL_LG=4 BLK_LG=3 LB_W=3` | db4ba0b, 25 20:22 UT | passed | 46 passed, 0 failed | 759 s | yes, circuits e9f6855dd44c |
| npu.flash | `python3 tb/npu/run.py` | db4ba0b, 25 20:43 UT | passed | 6 passed, 0 failed | 512 s | older: hbf_link_rx.sv, npu_host_rx.sv |
| npu.stage | `python3 tb/run.py stage` | 492bd44, 25 20:51 UT | passed | 2 passed, 0 failed, 1 skipped | 136 s | yes, circuits ee13aa876f59 |
| stage.all | `bash merge/stage_all.sh` | 492bd44, 25 20:53 UT | FAILED | 33 passed, 2 failed | 437 s | older: tb_stage.sv |
| wr.dat | `DAT=1 python3 tb/hbf_wr/run.py write PL_LG=4 BLK_LG=3 LB_W=3` | 492bd44, 25 21:01 UT | passed | 46 passed, 0 failed | 585 s | yes, circuits 371b446ca6cd |
| npu.channel | `python3 tb/run.py channel BANK_LG=4` | 492bd44, 25 21:10 UT | passed | 10 passed, 0 failed, 2 skipped | 140 s | yes, circuits ee13aa876f59 |
| stage.hbm | `bash merge/work/stage_hbm.sh` | 9de903b, 25 21:17 UT | passed | 4 passed, 0 failed | 134 s | yes, circuits 3c39b73997fe |
| npu.fp4 | `python3 tb/run.py fp4 ROWS=8` | 9de903b, 25 21:20 UT | passed | 8 passed, 0 failed | 458 s | yes, circuits ee13aa876f59 |
| npu.slice | `python3 tb/run.py slice ROWS=16` | 9de903b, 25 21:27 UT | passed | 7 passed, 0 failed | 550 s | yes, circuits ee13aa876f59 |
| eng.out | `python3 tb/engine/run.py out` | 9de903b, 25 21:36 UT | passed | 3 passed, 0 failed | 61 s | yes, circuits 1e98609b7f66 |
| eng.lists | `python3 tb/engine/run.py lists` | 9de903b, 25 21:38 UT | passed | 6 passed, 0 failed | 28 s | yes, circuits 1e98609b7f66 |
| vec.swiglu | `python3 tb/vec/run.py swiglu` | 9de903b, 25 21:38 UT | passed | 7 passed, 0 failed | 141 s | yes, circuits 3b65bae2db6a |
| vec.norm | `python3 tb/vec/run.py norm AW=7` | 9de903b, 25 21:40 UT | passed | 7 passed, 0 failed | 160 s | yes, circuits 3b65bae2db6a |
| vec.topk | `python3 tb/vec/run.py topk K=32` | 712fde2, 25 21:43 UT | passed | 6 passed, 0 failed, 1 skipped | 70 s | yes, circuits 3b65bae2db6a |
| vec.router | `python3 tb/vec/run.py router EXPERTS=40 TOK_W=4 ROWS=4` | 712fde2, 25 21:45 UT | passed | 7 passed, 0 failed | 90 s | yes, circuits 3b65bae2db6a |
| vec.fn | `python3 tb/vec/run.py fn` | 712fde2, 25 21:46 UT | passed | 3 passed, 0 failed | 155 s | yes, circuits 3b65bae2db6a |
| vec.expert | `python3 tb/vec/run.py expert ROWS=4` | 712fde2, 25 21:49 UT | passed | 1 passed, 0 failed | 767 s | yes, circuits 617a0f8669cf |
| npu.flash2 | `python3 tb/npu/run.py` | 712fde2, 25 22:01 UT | passed | 6 passed, 0 failed | 851 s | yes, circuits 32fadce4ae74 |
| link.model2 | `python3 tb/link/run.py model` | 712fde2, 25 22:16 UT | passed | 14 passed, 0 failed | 778 s | older: test_link.py |
| link.fmodel2 | `python3 tb/link/run.py func HOST=model` | a95cbcf, 25 22:34 UT | FAILED | 35 passed, 1 failed | 619 s | yes, circuits 7beb7f9418fc |
| attn.exp | `python3 tb/attn/run.py exp` | a95cbcf, 25 22:45 UT | passed | 4 passed, 0 failed | 168 s | yes, circuits 4c782ddb3c40 |
| attn.norm | `python3 tb/attn/run.py norm` | a95cbcf, 25 22:47 UT | passed | 1 passed, 0 failed | 105 s | yes, circuits 4c782ddb3c40 |
