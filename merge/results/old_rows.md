## Stored results whose circuits have changed

From `rules/rerun.py --list` on the set (114 rows of 60 files). "older": the files behind the row have changed; "unknown": nobody wrote down on which files it ran. Every row can be repeated with `python rules/rerun.py --run <file name>`; the full list with the commands stands in `results/old_rows.txt`. 15 stored results ran on the files of today, 114 on which something hangs did not; 10 of these cannot be repeated as they stand known times add up to about 11.9 h on one core, without the builds; 22 have no time.

| what hangs on it | file | rows | state | time on one core | values |
|---|---|---|---|---|---|
| stands between a requirement and `confirmed` | m4_ROWS2_HA_W17_MEM_LG21_3us_v41f_seq1.json | 1 | unknown | about 2 min | wrong_ds, ds_gap_n3_read |
| stands between a requirement and `confirmed` | m4_ROWS2_HA_W17_now_v41f.json | 1 | older | about 7 min | ds_gap_now, wrong_ds_now |
| stands between a requirement and `confirmed` | m4_ROWS2_HA_W17_now_m4.json | 1 | older | about 8 min | gap_now, wrong_now |
| stands between a requirement and `confirmed` | m4_ROWS2_HA_W17_MEM_LG21_3us_seq1.json | 1 | unknown | about 8 min | wrong, gap_n3_read |
| stands between a requirement and `confirmed` | link_slice.json | 1 | unknown | the bench that wrote it is not in the repository | npu_ucie, npu_ucie_rel, npu_ucie_rel3, npu_ucie_256 |
| decides a requirement that is conditional | whole_step.json | 1 | unknown | unknown | life, life_pub, life_ds, life_pub_ds, life_hot and 3 more |
| decides a requirement that is conditional | attention_gap.json | 1 | older | unknown | gap_all_off, gap_all_on, ds_gap_all_off, ds_gap_all_on, pin_third_all and 3 more |
| decides a requirement that is conditional | link_stack.json | 1 | older | unknown | mod16, mod16_n3, mod12, mod8, mod16_sg2 and 1 more |
| decides a requirement that is conditional | bandwidth_BANK_LG5_base_3us.json | 1 | older | unknown | ch_n3, ch_n4, stack_n3 |
| decides a requirement that is conditional | m4_ROWS2_BANK_LG2_HA_W17_blk.json | 1 | older | about 8 min | ch_nblk_m4, stack_nblk_m4 |
| decides a requirement that is conditional | m4_ROWS2_HA_W18_PART_LG7_slots7.json | 1 | unknown | about 10 min | gap_on45_full, ds_gap_on45_full |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_first.json | 1 | older | about 14 min | rule_on, gap_first |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_gap_b.json | 1 | older | about 28 min | gap_on45, gap_on50 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_gap_a.json | 1 | older | about 32 min | gap_off, gap_on |
| decides a requirement that is conditional | bandwidth_BANK_LG5_skh_2us.json | 1 | older | unknown | ch_n2, stack_n2 |
| decides a requirement that is conditional | hbf_top_rates.json | 2 | unknown | unknown | full_n2, full_64, full_regs |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_skew_c.json | 1 | older | about 6 min | skew_nil |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_skew_a.json | 1 | older | about 6 min | skew_2 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_skew_b.json | 1 | older | about 6 min | skew_4 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_first_big.json | 1 | older | about 6 min | gap_first_big |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_3us_seq0.json | 1 | unknown | about 9 min | gap_n3_expert |
| decides a requirement that is conditional | hbf_m4_channel.json | 1 | older | 9 min | gap_real_read |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_base3.json | 1 | older | about 9 min | gap_on_n3 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_res_v41f_half.json | 1 | older | about 11 min | pin_half |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_m4.json | 1 | older | about 12 min | open_minimax |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_glm5.json | 1 | older | about 13 min | open_glm5 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_v41f.json | 1 | older | about 13 min | open_v41flash |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_k2.json | 1 | older | about 13 min | open_k2 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_v4pro.json | 1 | older | about 13 min | open_v4pro |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_v4flash.json | 1 | older | about 13 min | open_v4flash |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_k3.json | 1 | older | about 14 min | open_k3 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_gptoss.json | 1 | older | about 14 min | open_gptoss |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_MEM_LG21_open_qwen35.json | 1 | older | about 14 min | open_qwen35 |
| decides a requirement that is conditional | m4_ROWS2_HA_W17_res_v41f.json | 1 | older | about 19 min | pin_third |
| decides a requirement that is conditional | bandwidth_BANK_LG4_skh_3us.json | 1 | older | unknown | ch_n3x64 |
| decides a requirement that is conditional | bandwidth_BANK_LG2_blk.json | 1 | older | unknown | ch_nblk |
| decides a requirement that is conditional | bandwidth_BANK_LG2_blk_serial.json | 1 | older | unknown | ch_nblk_serial |
| decides a requirement that is conditional | bandwidth_BANK_LG5_skh_20us.json | 1 | older | unknown | ch_nslc |
| decides a requirement that is conditional | hbf_read_bandwidth.json | 2 | older | unknown | die_n2, die_n3 |
| decides a requirement that is conditional | layout.json | 1 | unknown | the command is only a form: this layout has no line of its own | fp4_7_ss, fp4_7_tt_run |
| belongs to a requirement that is missed or open | explore.json | 1 | unknown | unknown | step294, ds_util294, ds_step294, pin_m4_user, pin_ds_user and 2 more |
| belongs to a requirement that is missed or open | m4_ROWS2_HA_W17_v41f.json | 1 | older | about 32 min | ds_gap_off, ds_gap_on, ds_gap_on45 |
| belongs to a requirement that is missed or open | heat.json | 1 | unknown | unknown | heat_limit_own, heat_limit_105, heat_limit_8 |
| belongs to a requirement that is missed or open | layout.json | 8 | older, unknown | the command is only a form: this layout has no line of its own + the command is only a form: this layout has no line of its own + the command is only a form: this layout has no line of its own + ... | fp4_7_tt, fp4_7_ss_wip, fp4_7_slow, fp8_7_tt, fp8_7_slow and 6 more |
| belongs to a requirement that is missed or open | m4_ROWS2_HA_W17_MEM_LG21_3us_v41f_seq0.json | 1 | unknown | about 3 min | ds_gap_n3_expert |
| belongs to a requirement that is missed or open | attn_performance.json | 1 | older | unknown | fp8_fit |
| belongs to a requirement that is missed or open | ppa.json | 1 | unknown | flow/ppa.py is not in the repository | base_tt, base_ss, base_watt |
| only tests of rules, statements and findings | hbf_wr_tests.json | 1 | older | about 8 min | one_page, singles, all_planes, at_once, fields and 3 more |
| only tests of rules, statements and findings | ucie_adapter_tests.json | 3 | older | unknown | reference, bring_up, late_answer, old_answer, gapless and 11 more |
| only tests of rules, statements and findings | hbf_read_tests.json | 2 | older | about 16 min + about 34 s | pages, single_reads_outstanding, mixed, mixed_fast, shared and 4 more |
| only tests of rules, statements and findings | hbf_csr_tests.json | 6 | older | about 2 min + about 6 min + about 2 min + ... | unknown, erase, erase_and_reset, remap, exchange_waits_for_reads and 29 more |
| only tests of rules, statements and findings | hbf_boot_tests.json | 4 | older | about 38 min + about 28 min + about 9 min + ... | life_1, damage, levels, last_pair, half_a_stop and 9 more |
| only tests of rules, statements and findings | hbf_blk_tests.json | 4 | older | about 78 s + about 4 min + about 5 s + ... | one_by_one, traffic, resets, walk_and_bitmap, questions and 4 more |
| only tests of rules, statements and findings | lasting.json | 1 | unknown | unknown | chain_twelve_m4, chain_twelve_ds |
| only tests of rules, statements and findings | m4_ROWS32_v41f_roof.json | 1 | older | about 43 s | roof32_ds |
| only tests of rules, statements and findings | hbf_top_tests.json | 31 | older | about 71 s + about 84 s + about 2 min + ... | unfinished, batch_wait, all_fail, erase_under_reads, first_start and 26 more |
| only tests of rules, statements and findings | m4_ROWS32_roof.json | 1 | older | about 2 min | roof32 |
| only tests of rules, statements and findings | m4_ROWS2_HA_W17_res_v41f_none.json | 1 | older | about 3 min | pin_none |
| only tests of rules, statements and findings | m4_ROWS2_HA_W18_PART_LG6_slots6.json | 1 | unknown | about 11 min | gap_on45_64 |
| only tests of rules, statements and findings | m4_ROWS2_HA_W17_first_oldrule.json | 1 | older | about 22 min | rule_off |
| only tests of rules, statements and findings | bandwidth_BANK_LG4.json | 1 | older | unknown | stack_old |
