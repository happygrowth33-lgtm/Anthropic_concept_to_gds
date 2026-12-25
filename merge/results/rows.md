### hbf_csr_tests.json

- `python tb/hbf_csr/run.py all PL_LG=4 MGT=2`: 1 passed; no date; 0ed1ea98; merge/runs/s2/results
- `python tb/hbf_csr/run.py cmd PL_LG=4 MGT=2`: 17 passed; no date; 5ea2ecd3; merge/runs/s2/results
- `python tb/hbf_csr/run.py log PL_LG=4 MGT=2`: 16 passed; no date; 3c22dc3a; merge/runs/s2/results
- `python tb/hbf_csr/run.py regs PL_LG=4 MGT=2`: 11 passed; no date; 3d217dde; merge/runs/s2/results
- `python tb/hbf_csr/run.py route PL_LG=4 MGT=2`: 18 passed; no date; 90e52959; merge/runs/s2/results
- tests of this folder without a row on these files: 2 of 65: test_cmd.py::jobs_that_do_not_end, test_tmr.py::every_unit

### hbf_wr_tests.json

- `python tb/hbf_wr/run.py write PL_LG=4 BLK_LG=3 LB_W=3`: 46 passed; no date; b4546325; merge/runs/s2/results
- tests of this folder without a row on these files: 9 of 55: test_wr_places.py::no_places, test_wr_places.py::places_come_back, test_wr_places.py::storm_few_places, test_wr_places.py::storm_few_places_faults, test_wr_places.py::storm_few_places_reads, test_wr_rate.py::beside_reads, test_wr_rate.py::nothing_to_wait_for, test_wr_rate.py::program, test_wr_rate.py::short

### hbf_blk_tests.json

- `SEED=1-10 CASE=resets python tb/hbf_blk/run.py blk PL_LG=4`: 1 passed; 2026-12-25 20:35 UTC; 6aac6ece; push_new/results
- `SEED=1-3 python tb/hbf_blk/run.py blk PL_LG=4`: 28 passed; 2026-12-25 20:23 UTC; 6aac6ece; push_new/results
- `SEED=1-4 CASE=any_mix|old_block|erase_of_no python tb/hbf_blk/run.py blk PL_LG=5 LB_W=4 BLK_LG=4 SPARES=3`: 3 passed; 2026-12-25 19:12 UTC; 6aac6ece; push_new/results
- `SEED=1-6 CASE=any_mix python tb/hbf_blk/run.py blk PL_LG=4 SPARES=1`: 1 passed; 2026-12-25 19:23 UTC; 6aac6ece; push_new/results
- `SEED=11-14 CASE=random|resets|settings python tb/hbf_blk/run.py blk PL_LG=4`: 4 passed; 2026-12-25 21:01 UTC; 6aac6ece; push_new/results
- `SEED=4-10 CASE=random|settings_at python tb/hbf_blk/run.py blk PL_LG=4`: 2 passed; 2026-12-25 21:13 UTC; 6aac6ece; push_new/results
- `SEED=4-20 CASE=any_mix python tb/hbf_blk/run.py blk PL_LG=4`: 1 passed; 2026-12-25 19:48 UTC; 6aac6ece; push_new/results
- `python tb/hbf_blk/run.py cmd PL_LG=4 STAGES=4 MR_LAT=2`: 8 passed; 2026-12-25 20:12 UTC; cbd6cdfe; merge/runs/s2/results
- tests of this folder without a row on these files: 7 of 43: test_hbf_reset.py::reset_in_every_step, test_hbf_reset.py::resets_one_after_the_other, test_hbf_reset.py::walk_cut_short, test_hbf_size.py::erase_and_swap, test_hbf_size.py::questions, test_hbf_size.py::walk_and_bitmap, test_hbf_wear.py::wear

### hbf_boot_tests.json

- `SEED=1-1 CASE='first_start|service|warm|cuts' python tb/hbf_boot/run.py boot PL_LG=4 BLK_LG=3 LB_W=3 SPARES=2`: 4 passed; no date; 6ca480ea; work_hbf_boot/mg/results
- `python tb/hbf_boot/run.py therm`: 8 passed; no date; ddeb4a5f; push_new/results
- tests of this folder without a row on these files: 40 of 52: test_hbf_boot.py::all_fail_and_back, test_hbf_boot.py::cattrip_stays, test_hbf_boot.py::damage, test_hbf_boot.py::damaged_newest, test_hbf_boot.py::failing, test_hbf_boot.py::foreign, test_hbf_boot.py::half_a_stop, test_hbf_boot.py::known_not_read_back, test_hbf_boot.py::known_partner_lost, test_hbf_boot.py::last_pair, test_hbf_boot.py::lending, test_hbf_boot.py::levels, test_hbf_boot.py::life_1, test_hbf_boot.py::life_2, test_hbf_boot.py::life_3, test_hbf_boot.py::news_again, test_hbf_boot.py::program_fails, test_hbf_boot.py::ram_lost, test_hbf_boot.py::ram_lost_twice, test_hbf_boot.py::renewed, test_hbf_boot.py::reset_before_run, test_hbf_boot.py::reset_beside_a_command, test_hbf_boot.py::reset_forgets_nothing, test_hbf_boot.py::silent, test_hbf_boot.py::silent_again, test_hbf_boot.py::silent_and_back, test_hbf_boot.py::silent_lives, test_hbf_boot.py::silent_resets, test_hbf_boot.py::silent_times, test_hbf_boot_time.py::start_times, test_hbf_boot_time.py::stop_time, test_nand_full.py::back_door, test_nand_full.py::factory, test_nand_full.py::half_used, test_nand_full.py::misuse, test_nand_full.py::power_cut, test_nand_full.py::ready, test_nand_full.py::scrambled, test_nand_pair.py::same_pins, test_nand_pair.py::speed

### hbf_read_tests.json

- `DEC=sw python tb/hbf/run.py read PL_LG=4`: 30 passed; no date; 23fb5207; merge/runs/blocks/results
- `python tb/hbf/run.py read PL_LG=7`: 30 passed; no date; 66fc3b59; build/lay_read/s64/results
- tests of this folder without a row on these files: 8 of 38: test_hbf_latency.py::latency, test_nand.py::contents_and_code, test_nand.py::contents_from_a_file, test_nand.py::misuse, test_nand.py::moved_levels, test_nand.py::program_and_erase, test_nand.py::raw_errors, test_nand.py::timing

### hbf_top_tests.json

- `CASE=admin_beside_reads$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=all_fail$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=bad_from_the_maker$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=batch_wait$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=beside_registers python tb/hbf_top/run.py rate PL_LG=7 BLK_LG=10 LB_W=2 STAGES=4`: 1 passed; no date; c6570302; work_hbf_top/mgz/results
- `CASE=block_counters$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=data_held_back$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=erase_under_reads$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=exchange_cut_short$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=failures$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=fewer_ports$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=first_start$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=half_silent$ python tb/hbf_top/run.py start PL_LG=4 BLK_LG=4 LB_W=2 STAGES=0 BOOT_LIMIT=60000`: 1 passed; no date; f51ce655; work_hbf_top/mgz/results
- `CASE=heat$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=latency python tb/hbf_top/run.py rate PL_LG=7 BLK_LG=10 LB_W=2 STAGES=4`: 1 passed; no date; c6570302; work_hbf_top/mgz/results
- `CASE=link_lost$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=lost_pages$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=mixture$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=new_contents_under_reads$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=no_spares_left$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=rates python tb/hbf_top/run.py rate PL_LG=7 BLK_LG=10 LB_W=2 STAGES=4`: 1 passed; no date; c6570302; work_hbf_top/mgz/results
- `CASE=read_among_rewrites$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=read_codes$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=refresh$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=refresh_fails$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=refresh_loss python tb/hbf_top/run.py rate PL_LG=7 BLK_LG=10 LB_W=2 STAGES=4`: 1 passed; no date; c6570302; work_hbf_top/mgz/results
- `CASE=refused_then_shutdown$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=reset_before_ready$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=settings_beside_reads$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=silent$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=0 BOOT_LIMIT=60000`: 1 passed, FAILED: test_hbf_top.py::half_silent; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=stop_and_start$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=stop_taken_back$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=unfinished$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=warm_resets$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=weak_blocks$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=weights$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=write_codes$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=wrong_level$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- `CASE=zones_under_reads$ python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4`: 1 passed; no date; 42f2fecc; work_hbf_top/mgz/results
- tests of this folder without a row on these files: 0 of 40

### hbf_die_tests.json

- `python tb/hbf_die/run.py parts`: 3 passed; no date; 5e37ef94 with tests cfa92460; work_hbf_die/mrg/results
- `python tb/hbf_die/run.py review`: 2 passed; no date; 281cad93 with tests 005bed02; work_hbf_die/mrg/results
- `python tb/hbf_die/run.py rst NCH=3`: 9 passed; no date; b6bda653 with tests fb62d7e7; work_hbf_die/mrg/results
- tests of this folder without a row on these files: 37 of 51: test_die.py::test_always_on_registers, test_die.py::test_both_ways, test_die.py::test_bucr, test_die.py::test_bucr_with_commands, test_die.py::test_heat, test_die.py::test_interrupt, test_die.py::test_link_error, test_die.py::test_link_error_early, test_die.py::test_maddr, test_die.py::test_pins_during_bucr, test_die.py::test_power_down, test_die.py::test_power_up, test_die.py::test_random, test_die.py::test_ready, test_die.py::test_ready_without_links, test_die.py::test_second_bucr, test_die.py::test_sideband_errors, test_die.py::test_sideband_order, test_die.py::test_sideband_packets, test_die.py::test_silent_registers, test_die.py::test_steps_left_out, test_die.py::test_straps, test_die.py::test_two_sideband_resets, test_die_link.py::test_link_bucr, test_die_link.py::test_link_error, test_die_link.py::test_link_rate, test_die_link.py::test_link_single_writes, test_die_link.py::test_link_start, test_die_real.py::test_real_always_on, test_die_real.py::test_real_heat, test_die_real.py::test_real_link_counters, test_die_real.py::test_real_marks, test_die_real.py::test_real_resets, test_die_real.py::test_real_start, test_die_stack.py::test_stack, test_die_whole.py::test_whole, test_die_whole.py::test_whole_severe

### ucie_adapter_tests.json

- `SEED=1 python tb/ucie/adapter/run.py func`: 4 passed; no date; ; push_new/results
- `SEED=2 python tb/ucie/adapter/run.py func`: 4 passed; no date; ; push_new/results
- `SEED=3 python tb/ucie/adapter/run.py func`: 4 passed; no date; ; push_new/results
- `python tb/ucie/adapter/run.py func`: 45 passed; no date; ; push_new/results
- `python tb/ucie/adapter/run.py rate`: 6 passed; no date; ; push_new/results
- tests of this folder without a row on these files: 9 of 60: test_ucie_phy.py::clean_lanes, test_ucie_phy.py::lane_breaks, test_ucie_phy.py::link_error, test_ucie_phy.py::protocol_layer_wants_a_retrain, test_ucie_phy.py::sideband_errors, test_ucie_phy.py::valid_lane_disturbed, test_ucie_phy.py::wrong_bits, test_ucie_plain.py::plain_damage, test_ucie_plain.py::plain_silent_loss

