# Layouts against the merged circuits

merge/repo at 25 Dec 22:15 UTC. A file counts as the same if the synthesis reads the same: comments and assertions do not count, and of a file with several modules or a package only what the block uses.

## Runs

| block | run | last change | database | verdict | modules and names that differ | in these files |
|---|---|---|---|---|---|---|
| attn_group | attn_group_asap7_1000_cg | 25 08:21 | - | OLDER circuit | attn_group | attn_group.sv |
| attn_head | attn_head_asap7_1000_cg | 25 09:52 | - | OLDER circuit | attn_head | attn_head.sv |
| attn_spine | attn_spine_asap7_1000_cg | 25 21:17 | - | OLDER circuit | attn_spine | attn_spine.sv |
| attn_trunk | attn_trunk_asap7_1000_cg | 25 21:17 | - | OLDER circuit | attn_trunk | attn_trunk.sv |
| attn_turn | attn_turn_asap7_1000_cg | 25 21:17 | - | OLDER circuit | attn_turn | attn_turn.sv |
| block_topk | block_topk_asap7_900_cg_hard | 25 22:12 | 3_2_place_iop.odb | of the merged circuit | - | - |
| eng_reduce | eng_reduce_asap7_900_cg_hard | 25 22:07 | 3_2_place_iop.odb | of the merged circuit | - | - |
| fp8_row_core | fp8_row_core_asap7_900_cg_hard | 25 16:19 | 3_2_place_iop.odb | of the merged circuit | - | - |
| hbf_base_die_ch | hbf_base_die_ch_asap7_1000_STAGES0_t6 | 25 22:00 | 1_synth-failed.odb | of the merged circuit | - | - |
| hbf_base_die_ch | hbf_base_die_ch_asap7_1000_STAGES0_t5 | 25 21:53 | 3_2_place_iop.odb | of the merged circuit | - | - |
| hbf_base_die_ch | hbf_base_die_ch_asap7_1000_STAGES0_t4 | 25 18:51 | 1_synth.odb | OLDER circuit | hbf_sbreg hbf_sbreg_mux | hbf_sbreg.sv hbf_sbreg_mux.sv |
| hbf_base_die_ch | hbf_base_die_ch_asap7_1000_STAGES0_t3 | 25 16:45 | - | OLDER circuit | hbf_base_die_ch hbf_channel hbf_sbreg hbf_sbreg_mux | hbf_base_die_ch.sv hbf_channel.sv hbf_sbreg.sv hbf_sbreg_mux.sv |
| hbf_base_die_ch | hbf_base_die_ch_asap7_1000_STAGES0_t2 | 25 13:28 | - | OLDER circuit | hbf_base_die_ch hbf_channel hbf_sbreg hbf_sbreg_mux | hbf_base_die_ch.sv hbf_channel.sv hbf_sbreg.sv hbf_sbreg_mux.sv |
| hbf_base_die_ch | hbf_base_die_ch_asap7_1000_STAGES0_t1 | 25 10:21 | - | OLDER circuit | hbf_base_die_ch hbf_base_die_fdi hbf_channel hbf_rst_way hbf_sbreg hbf_sbreg_mux hbf_sync hbf_sync_rst hbf_sbreg_pkg::b0 hbf_sbreg_pkg::sb_sound | hbf_base_die_ch.sv hbf_base_die_fdi.sv hbf_channel.sv hbf_sbreg.sv hbf_sbreg_mux.sv hbf_sbreg_pkg.sv hbf_sync.sv hbf_sync_rst.sv hbf_way.sv |
| hbf_base_die_fdi | hbf_base_die_fdi_asap7_900_cg | 25 22:00 | 3_2_place_iop.odb | of the merged circuit | - | - |
| hbf_blk | hbf_blk_asap7_1000_cg_v3 | 25 21:55 | 6_final.odb | of the merged circuit; hbf_blk_eng differs by one gate (ej_bad) that does not exist at full size: both versions read to the same 4,965 statements (blk 18:26, work_hbf_blk/same.py; repeated by integration 20:55) | - | - |
| hbf_blk | hbf_blk_asap7_1000_cg_v4 | 25 21:52 | 3_2_place_iop.odb | of the merged circuit | - | - |
| hbf_blk | hbf_blk_asap7_1000_cg_v2 | 25 13:28 | 1_synth.odb | of the merged circuit; hbf_blk_eng differs by one gate (ej_bad) that does not exist at full size: both versions read to the same 4,965 statements (blk 18:26, work_hbf_blk/same.py; repeated by integration 20:55) | - | - |
| hbf_blk | hbf_blk_asap7_1000_cg | 25 11:34 | 1_synth.odb | OLDER circuit | hbf_blk | hbf_blk.sv |
| hbf_blk_core | hbf_blk_core_asap7_1000_PL_LG7_blk2 | 25 17:28 | - | of the merged circuit | - | - |
| hbf_blk_core | hbf_blk_core_asap7_1000_PL_LG7_blk | 25 08:30 | 1_synth.odb | of the merged circuit; hbf_blk_eng differs by one gate (ej_bad) that does not exist at full size: both versions read to the same 4,965 statements (blk 18:26, work_hbf_blk/same.py; repeated by integration 20:55) | - | - |
| hbf_blk_eng | hbf_blk_eng_asap7_900_cg_syn | 25 06:23 | 1_synth.odb | OLDER circuit | hbf_blk_eng | hbf_blk_eng.sv |
| hbf_blk_look | hbf_blk_look_asap7_900_cg_syn | 25 06:22 | 1_synth.odb | OLDER circuit | hbf_blk_look | hbf_blk_look.sv |
| hbf_blk_rdc | hbf_blk_rdc_asap7_900_cg_syn | 25 06:23 | 1_synth.odb | OLDER circuit | hbf_blk_rdc | hbf_blk_rdc.sv |
| hbf_boot | hbf_boot_asap7_900_cg_hard | 25 21:43 | 3_2_place_iop.odb | of the merged circuit | - | - |
| hbf_boot | hbf_boot_asap7_900_cg_hard_nofa | 25 21:34 | - | of the merged circuit | - | - |
| hbf_cmd | hbf_cmd_asap7_900_cg | 25 19:50 | 3_2_place_iop.odb | of the merged circuit | - | - |
| hbf_cmd | hbf_cmd_asap7_1000_PL_LG7_blk | 25 10:13 | 1_synth.odb | OLDER circuit | hbf_cmd | hbf_cmd.sv |
| hbf_dat | hbf_dat_asap7_1000_cg_v4 | 25 21:34 | 3_2_place_iop.odb | of the merged circuit | - | - |
| hbf_die_aon | hbf_die_aon_asap7_5000_cg_hard | 25 20:13 | 3_2_place_iop.odb | of the merged circuit | - | - |
| hbf_die_band | hbf_die_band_asap7_1000_ODD0_hard_v2 | 25 21:14 | 5_1_grt.odb | of the merged circuit | - | - |
| hbf_die_band | hbf_die_band_asap7_1000_ODD1_hard | 25 18:36 | 3_2_place_iop.odb | of the merged circuit | - | - |
| hbf_die_pins | hbf_die_pins_asap7_1000_cg_hard | 25 22:09 | 5_1_grt.odb | of the merged circuit | - | - |
| hbf_ecc_dec | hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2 | 25 21:50 | 6_final.odb | of the merged circuit | - | - |
| hbf_ecc_dec | hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d1 | 25 15:03 | 6_final.odb | OLDER circuit | bch_dec bch_root_s0 bch_root_s1 bch_root_s2 bch_root_s3 | bch_dec.sv bch_root.sv |
| hbf_ecc_dec | hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_h237 | 25 07:03 | 4_cts.odb | OLDER circuit | bch_dec | bch_dec.sv |
| hbf_ecc_dec | hbf_ecc_dec_asap7_900_TAG_W7_cg_hard | 25 06:52 | - | OLDER circuit | bch_dec | bch_dec.sv |
| hbf_link_ctl | hbf_link_ctl_asap7_900_cg_syn | 25 08:25 | - | OLDER circuit | hbf_link_cfg hbf_link_ctl | hbf_link_cfg.sv hbf_link_ctl.sv |
| hbf_link_dev | hbf_link_dev_asap7_1000_RX_W168_cg_d19 | 25 21:15 | 3_2_place_iop.odb | of the merged circuit | - | - |
| hbf_link_dev | hbf_link_dev_asap7_1000_RX_W168_cg_d18 | 25 16:51 | - | OLDER circuit | hbf_link_rx hbf_link_rxq | hbf_link_rx.sv hbf_link_rxq.sv |
| hbf_link_dev | hbf_link_dev_asap7_1000_RX_W168_cg_d17 | 25 15:08 | - | OLDER circuit | hbf_link_cfg hbf_link_ctl hbf_link_rx hbf_link_rxq | hbf_link_cfg.sv hbf_link_ctl.sv hbf_link_rx.sv hbf_link_rxq.sv |
| hbf_link_rx | hbf_link_rx_asap7_900_cg_syn | 25 08:25 | - | OLDER circuit | hbf_link_rx hbf_link_rxq | hbf_link_rx.sv hbf_link_rxq.sv |
| hbf_link_tx | hbf_link_tx_asap7_900_cg_syn | 25 08:25 | - | OLDER circuit | hbf_link_tx | hbf_link_tx.sv |
| hbf_mgt | hbf_mgt_asap7_900_cg_hard | 25 19:30 | 3_2_place_iop.odb | of the merged circuit | - | - |
| hbf_rd_core | hbf_rd_core_asap7_1000_cg_c3 | 25 22:04 | 3_2_place_iop.odb | of the merged circuit | - | - |
| hbf_rd_core | hbf_rd_core_asap7_1000_cg_c2 | 25 21:26 | 4_cts.odb | of the merged circuit | - | - |
| hbf_rd_dir | hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3 | 25 14:11 | 6_final.odb | of the merged circuit | - | - |
| hbf_rd_dir | hbf_rd_dir_asap7_900_PL_LG7_cg_hard | 25 12:51 | 1_synth.odb | OLDER circuit | hbf_rd_dir hbf_rd_plane | hbf_rd_dir.sv hbf_rd_plane.sv |
| hbf_rd_lane_ctl | hbf_rd_lane_ctl_asap7_900_cg_syn | 25 09:11 | - | OLDER circuit | hbf_rd_lane_ctl | hbf_rd_lane_ctl.sv |
| hbf_rd_port | hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3 | 25 14:47 | 6_final.odb | of the merged circuit | - | - |
| hbf_rd_port | hbf_rd_port_asap7_900_PL_LG7_cg_hard | 25 12:58 | 1_synth.odb | OLDER circuit | hbf_rd_port | hbf_rd_port.sv |
| hbf_route | hbf_route_asap7_900_cg_hard | 25 16:56 | 3_2_place_iop.odb | of the merged circuit | - | - |
| hbf_sbreg | hbf_sbreg_asap7_900_cg | 25 22:01 | 3_2_place_iop.odb | of the merged circuit | - | - |
| hbf_sbreg_host | hbf_sbreg_host_asap7_900_cg | 25 22:03 | 3_2_place_iop.odb | of the merged circuit | - | - |
| hbf_sync_all | hbf_sync_all_asap7_900 | 25 21:19 | 6_final.odb | of the merged circuit | - | - |
| hbf_wr_ans | hbf_wr_ans_asap7_900_cg_syn | 25 06:19 | 1_synth.odb | OLDER circuit | hbf_wr_ans | hbf_wr_ans.sv |
| hbf_wr_ctl | hbf_wr_ctl_asap7_1000_cg_v2_e1 | 25 21:57 | 6_final.odb | of the merged circuit | - | - |
| hbf_wr_ctl | hbf_wr_ctl_asap7_1000_cg_v3 | 25 21:04 | 5_1_grt.odb | of the merged circuit | - | - |
| hbf_wr_ctl | hbf_wr_ctl_asap7_1000_cg_v2 | 25 20:45 | 6_final.odb | of the merged circuit | - | - |
| hbf_wr_ctl | hbf_wr_ctl_asap7_1000_cg | 25 13:20 | 1_synth.odb | OLDER circuit | hbf_wr_ans hbf_wr_ctl hbf_wr_in | hbf_wr_ans.sv hbf_wr_ctl.sv hbf_wr_in.sv |
| hbf_wr_dir | hbf_wr_dir_asap7_900_cg_hard_v4 | 25 20:47 | 6_final.odb | of the merged circuit | - | - |
| hbf_wr_dir | hbf_wr_dir_asap7_900_cg_hard | 25 12:45 | - | OLDER circuit | hbf_wr_dir | hbf_wr_dir.sv |
| hbf_wr_dir | hbf_wr_dir_asap7_900_cg_syn | 25 06:20 | 1_synth.odb | OLDER circuit | hbf_wr_dir | hbf_wr_dir.sv |
| hbf_wr_fw | hbf_wr_fw_asap7_900_cg_syn | 25 06:19 | 1_synth.odb | OLDER circuit | hbf_wr_fw | hbf_wr_fw.sv |
| hbf_wr_in | hbf_wr_in_asap7_900_cg_syn | 25 06:18 | 1_synth.odb | OLDER circuit | hbf_wr_in | hbf_wr_in.sv |
| hbf_wr_ld | hbf_wr_ld_asap7_900_cg_syn | 25 06:22 | 1_synth.odb | OLDER circuit | hbf_wr_ld | hbf_wr_ld.sv |
| hbf_wr_pln | hbf_wr_pln_asap7_900_cg_syn | 25 06:22 | 1_synth.odb | OLDER circuit | hbf_wr_pln | hbf_wr_pln.sv |
| lec_test | lec_test_asap7_1000_TRAP1_cg | 25 18:45 | 1_synth.odb | OLDER circuit | lec_test | lec_test.sv |
| lec_test | lec_test_asap7_1000_TRAP0_cg | 25 18:43 | 1_synth.odb | OLDER circuit | lec_test | lec_test.sv |
| lec_test | lec_test_asap7_1000_cg | 25 17:07 | 1_synth.odb | OLDER circuit | lec_test | lec_test.sv |
| norm_rope_unit | norm_rope_unit_asap7_1000_cg | 25 10:21 | - | of the merged circuit | - | - |
| npu_act_seg | npu_act_seg_asap7_1000_cg | 25 21:28 | 3_2_place_iop.odb | of the merged circuit | - | - |
| npu_disp | npu_disp_asap7_1000_cg | 25 10:19 | - | of the merged circuit | - | - |
| npu_edge_a | npu_edge_a_asap7_1000_cg | 25 09:00 | - | of the merged circuit | - | - |
| npu_edge_b | npu_edge_b_asap7_1000_cg | 25 09:00 | - | of the merged circuit | - | - |
| npu_flash_end | npu_flash_end_asap7_1000_cg | 25 21:56 | 3_2_place_iop.odb | of the merged circuit | - | - |
| npu_hbm_end | npu_hbm_end_asap7_1000_cg | 25 14:57 | - | of the merged circuit | - | - |
| npu_link_host | npu_link_host_asap7_1000_cg | 25 10:49 | - | of the merged circuit | - | - |
| npu_mid_core | npu_mid_core_asap7_1000_cg | 25 09:08 | - | of the merged circuit | - | - |
| npu_rd_lane | npu_rd_lane_asap7_1000_cg | 25 07:46 | - | of the merged circuit | - | - |
| npu_spine | npu_spine_asap7_1000_cg | 25 21:23 | 3_2_place_iop.odb | of the merged circuit | - | - |
| npu_strip | npu_strip_asap7_1000_cg | 25 16:20 | - | of the merged circuit | - | - |
| pe_group_fp4 | pe_group_fp4_asap7_1000_v2 | 25 14:01 | - | of the merged circuit | - | - |
| pe_row_fp4 | pe_row_fp4_asap7_800_cg_hard_v2 | 25 14:34 | 3_2_place_iop.odb | of the merged circuit | - | - |
| router_top4 | router_top4_asap7_900_cg_hard | 25 22:11 | 3_2_place_iop.odb | of the merged circuit | - | - |
| swiglu_lane | swiglu_lane_asap7_900_cg_hard | 25 20:06 | 3_2_place_iop.odb | of the merged circuit | - | - |
| ucie_adapter_wrap | ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | 25 19:19 | 3_2_place_iop.odb | of the merged circuit | - | - |
| weight_stage_ctl | weight_stage_ctl_asap7_900_cg_hard | 25 20:46 | 3_2_place_iop.odb | of the merged circuit | - | - |
| weight_stage_ctl | weight_stage_ctl_asap7_900_PART_LG7TAG_W4XA_W12HM_W24_cg_syn | 25 09:11 | - | OLDER circuit | weight_stage_ctl | weight_stage_ctl.sv |

## Circuit files

| file | md5 in the set | runs with the same code | runs with other code (md5) |
|---|---|---|---|
| rtl/attn/attn_exp.sv | 026c176a | 1: attn_group_asap7_1000_cg | 0: - |
| rtl/attn/attn_fifo.sv | f7d53326 | 1: attn_head_asap7_1000_cg | 0: - |
| rtl/attn/attn_group.sv | f42d1214 | 0: - | 1: attn_group_asap7_1000_cg (60faefbd) |
| rtl/attn/attn_head.sv | 87c7566b | 0: - | 1: attn_head_asap7_1000_cg (39c8baf8) |
| rtl/attn/attn_kvbuf.sv | e8f33d1f | 1: attn_head_asap7_1000_cg | 0: - |
| rtl/attn/attn_load.sv | c8751bfa | 1: attn_head_asap7_1000_cg | 0: - |
| rtl/attn/attn_norm.sv | 124f5391 | 1: attn_head_asap7_1000_cg | 0: - |
| rtl/attn/attn_pkg.sv | cb405603 | 5: attn_trunk_asap7_1000_cg attn_turn_asap7_1000_cg fp8_row_core_asap7_900_cg_hard attn_head_asap7_1000_cg ... | 0: - |
| rtl/attn/attn_seq.sv | 448eb588 | 1: attn_head_asap7_1000_cg | 0: - |
| rtl/attn/attn_tile.sv | d1d2f713 | 0: - | 0: - |
| rtl/attn/attn_yport.sv | 552da403 | 1: attn_head_asap7_1000_cg | 0: - |
| rtl/attn/fp8_dot16.sv | 9cba9110 | 1: fp8_row_core_asap7_900_cg_hard | 0: - |
| rtl/attn/fp8_row_core.sv | 93060c60 | 1: fp8_row_core_asap7_900_cg_hard | 0: - |
| rtl/engine/eng_announce.sv | 3050e4cf | 1: npu_disp_asap7_1000_cg | 0: - |
| rtl/engine/eng_channel.sv | 27c3e0e2 | 0: - | 0: - |
| rtl/engine/eng_dispatch.sv | c996c010 | 1: npu_disp_asap7_1000_cg | 0: - |
| rtl/engine/eng_fadd.sv | a2837eab | 1: eng_reduce_asap7_900_cg_hard | 0: - |
| rtl/engine/eng_fifo.sv | 81ac1c72 | 6: npu_hbm_end_asap7_1000_cg npu_disp_asap7_1000_cg npu_mid_core_asap7_1000_cg npu_edge_b_asap7_1000_cg ... | 0: - |
| rtl/engine/eng_gather.sv | d23a0487 | 1: npu_mid_core_asap7_1000_cg | 0: - |
| rtl/engine/eng_join.sv | 6fb13579 | 1: npu_mid_core_asap7_1000_cg | 0: - |
| rtl/engine/eng_lists.sv | 5e10246c | 1: npu_disp_asap7_1000_cg | 0: - |
| rtl/engine/eng_lots.sv | 572bdb8b | 1: npu_disp_asap7_1000_cg | 0: - |
| rtl/engine/eng_maker.sv | 524aef55 | 1: npu_disp_asap7_1000_cg | 0: - |
| rtl/engine/eng_out.sv | d25deaa2 | 1: npu_mid_core_asap7_1000_cg | 0: - |
| rtl/engine/eng_pkg.sv | fa34c0d4 | 7: eng_reduce_asap7_900_cg_hard npu_strip_asap7_1000_cg npu_hbm_end_asap7_1000_cg npu_disp_asap7_1000_cg ... | 0: - |
| rtl/engine/eng_ramq.sv | 96c82e75 | 3: eng_reduce_asap7_900_cg_hard npu_edge_b_asap7_1000_cg npu_edge_a_asap7_1000_cg | 0: - |
| rtl/engine/eng_reduce.sv | ce6e769c | 1: eng_reduce_asap7_900_cg_hard | 0: - |
| rtl/engine/eng_retire.sv | 46dba08c | 1: npu_disp_asap7_1000_cg | 0: - |
| rtl/engine/eng_root.sv | 2a64bb35 | 1: npu_disp_asap7_1000_cg | 0: - |
| rtl/engine/eng_xnet.sv | 4cbc37be | 1: npu_mid_core_asap7_1000_cg | 0: - |
| rtl/engine/expert_engine.sv | 4f602ab0 | 0: - | 0: - |
| rtl/hbf/hbf_adm_rt.sv | bd057039 | 1: hbf_route_asap7_900_cg_hard | 0: - |
| rtl/hbf/hbf_aon.sv | ae2c70f9 | 1: hbf_die_aon_asap7_5000_cg_hard | 0: - |
| rtl/hbf/hbf_base_die.sv | 68597c01 | 0: - | 0: - |
| rtl/hbf/hbf_base_die_ch.sv | 561fb0ad | 3: hbf_base_die_ch_asap7_1000_STAGES0_t6 hbf_base_die_ch_asap7_1000_STAGES0_t5 hbf_base_die_ch_asap7_1000_STAGES0_t4 | 3: hbf_base_die_ch_asap7_1000_STAGES0_t3 (a87f03d8) hbf_base_die_ch_asap7_1000_STAGES0_t2 (dfd64774) hbf_base_die_ch_asap7_1000_STAGES0_t1 (0bbe5e78) |
| rtl/hbf/hbf_base_die_fdi.sv | 5d62f96e | 7: hbf_base_die_fdi_asap7_900_cg hbf_base_die_ch_asap7_1000_STAGES0_t6 hbf_base_die_ch_asap7_1000_STAGES0_t5 hbf_base_die_ch_asap7_1000_STAGES0_t4 ... | 1: hbf_base_die_ch_asap7_1000_STAGES0_t1 (a3c65a41) |
| rtl/hbf/hbf_blk.sv | 2b31eb90 | 3: hbf_blk_asap7_1000_cg_v3 hbf_blk_asap7_1000_cg_v4 hbf_blk_asap7_1000_cg_v2 | 1: hbf_blk_asap7_1000_cg (8ddea44c) |
| rtl/hbf/hbf_blk_core.sv | a8eceb2d | 6: hbf_blk_asap7_1000_cg_v3 hbf_blk_asap7_1000_cg_v4 hbf_blk_core_asap7_1000_PL_LG7_blk2 hbf_blk_asap7_1000_cg_v2 ... | 0: - |
| rtl/hbf/hbf_blk_eng.sv | 01037ce5 | 6: hbf_blk_asap7_1000_cg_v3 hbf_blk_asap7_1000_cg_v2 hbf_blk_asap7_1000_cg hbf_blk_core_asap7_1000_PL_LG7_blk ... | 1: hbf_blk_eng_asap7_900_cg_syn (1305df54) |
| rtl/hbf/hbf_blk_look.sv | 5a4d4271 | 6: hbf_blk_asap7_1000_cg_v3 hbf_blk_asap7_1000_cg_v4 hbf_blk_core_asap7_1000_PL_LG7_blk2 hbf_blk_asap7_1000_cg_v2 ... | 1: hbf_blk_look_asap7_900_cg_syn (fa30ffba) |
| rtl/hbf/hbf_blk_ram.sv | 1d384afe | 4: hbf_blk_asap7_1000_cg_v3 hbf_blk_asap7_1000_cg_v4 hbf_blk_asap7_1000_cg_v2 hbf_blk_asap7_1000_cg | 0: - |
| rtl/hbf/hbf_blk_rdc.sv | 949db1b8 | 6: hbf_blk_asap7_1000_cg_v3 hbf_blk_asap7_1000_cg_v4 hbf_blk_core_asap7_1000_PL_LG7_blk2 hbf_blk_asap7_1000_cg_v2 ... | 1: hbf_blk_rdc_asap7_900_cg_syn (b8fb8e17) |
| rtl/hbf/hbf_boot.sv | 2a0d4e7d | 2: hbf_boot_asap7_900_cg_hard hbf_boot_asap7_900_cg_hard_nofa | 0: - |
| rtl/hbf/hbf_boot_dat.sv | 182f0c8d | 1: hbf_dat_asap7_1000_cg_v4 | 0: - |
| rtl/hbf/hbf_boot_io.sv | 8adab787 | 2: hbf_boot_asap7_900_cg_hard hbf_boot_asap7_900_cg_hard_nofa | 0: - |
| rtl/hbf/hbf_boot_pkg.sv | 7204bb61 | 9: hbf_base_die_ch_asap7_1000_STAGES0_t6 hbf_base_die_ch_asap7_1000_STAGES0_t5 hbf_boot_asap7_900_cg_hard hbf_boot_asap7_900_cg_hard_nofa ... | 0: - |
| rtl/hbf/hbf_boot_tab.sv | 006d1014 | 2: hbf_boot_asap7_900_cg_hard hbf_boot_asap7_900_cg_hard_nofa | 0: - |
| rtl/hbf/hbf_channel.sv | 4172ebd8 | 3: hbf_base_die_ch_asap7_1000_STAGES0_t6 hbf_base_die_ch_asap7_1000_STAGES0_t5 hbf_base_die_ch_asap7_1000_STAGES0_t4 | 3: hbf_base_die_ch_asap7_1000_STAGES0_t3 (b7b4adaa) hbf_base_die_ch_asap7_1000_STAGES0_t2 (84d731c6) hbf_base_die_ch_asap7_1000_STAGES0_t1 (99cec605) |
| rtl/hbf/hbf_cmd.sv | 2f098b04 | 2: hbf_dat_asap7_1000_cg_v4 hbf_cmd_asap7_900_cg | 1: hbf_cmd_asap7_1000_PL_LG7_blk (b0a56fda) |
| rtl/hbf/hbf_csr.sv | b4add034 | 1: hbf_mgt_asap7_900_cg_hard | 0: - |
| rtl/hbf/hbf_csr_job.sv | 3f66b286 | 1: hbf_mgt_asap7_900_cg_hard | 0: - |
| rtl/hbf/hbf_csr_pkg.sv | abd6a108 | 11: hbf_sbreg_host_asap7_900_cg hbf_sbreg_asap7_900_cg npu_flash_end_asap7_1000_cg hbf_die_aon_asap7_5000_cg_hard ... | 0: - |
| rtl/hbf/hbf_csr_regs.sv | de93bde5 | 1: hbf_mgt_asap7_900_cg_hard | 0: - |
| rtl/hbf/hbf_csr_tmr.sv | bdfc7bc7 | 1: hbf_mgt_asap7_900_cg_hard | 0: - |
| rtl/hbf/hbf_dat.sv | 5fa7a3c4 | 1: hbf_dat_asap7_1000_cg_v4 | 0: - |
| rtl/hbf/hbf_die_aon.sv | cb4bf23b | 1: hbf_die_aon_asap7_5000_cg_hard | 0: - |
| rtl/hbf/hbf_die_band.sv | 691184ae | 2: hbf_die_band_asap7_1000_ODD0_hard_v2 hbf_die_band_asap7_1000_ODD1_hard | 0: - |
| rtl/hbf/hbf_die_chain.sv | 096f7516 | 0: - | 0: - |
| rtl/hbf/hbf_die_kit.sv | f1e78689 | 1: hbf_die_pins_asap7_1000_cg_hard | 0: - |
| rtl/hbf/hbf_die_pins.sv | 18eb80df | 1: hbf_die_pins_asap7_1000_cg_hard | 0: - |
| rtl/hbf/hbf_die_pkg.sv | 55fc0fac | 3: hbf_die_band_asap7_1000_ODD0_hard_v2 hbf_die_aon_asap7_5000_cg_hard hbf_die_band_asap7_1000_ODD1_hard | 0: - |
| rtl/hbf/hbf_ecc_dec.sv | 4e6f1f5f | 4: hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2 hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d1 hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_h237 hbf_ecc_dec_asap7_900_TAG_W7_cg_hard | 0: - |
| rtl/hbf/hbf_fifo.sv | 5c348da5 | 37: hbf_die_pins_asap7_1000_cg_hard hbf_base_die_ch_asap7_1000_STAGES0_t6 hbf_wr_ctl_asap7_1000_cg_v2_e1 hbf_blk_asap7_1000_cg_v3 ... | 0: - |
| rtl/hbf/hbf_log.sv | c6cc8981 | 1: hbf_mgt_asap7_900_cg_hard | 0: - |
| rtl/hbf/hbf_mgt.sv | aff81ff3 | 1: hbf_mgt_asap7_900_cg_hard | 0: - |
| rtl/hbf/hbf_mgt_pkg.sv | 58ea2015 | 37: hbf_sbreg_host_asap7_900_cg hbf_sbreg_asap7_900_cg hbf_base_die_ch_asap7_1000_STAGES0_t6 hbf_wr_ctl_asap7_1000_cg_v2_e1 ... | 0: - |
| rtl/hbf/hbf_pins.sv | fd29a8bc | 6: hbf_base_die_ch_asap7_1000_STAGES0_t6 hbf_base_die_ch_asap7_1000_STAGES0_t5 hbf_base_die_ch_asap7_1000_STAGES0_t4 hbf_base_die_ch_asap7_1000_STAGES0_t3 ... | 0: - |
| rtl/hbf/hbf_pkg.sv | d70f0e53 | 48: hbf_rd_core_asap7_1000_cg_c3 hbf_sbreg_host_asap7_900_cg hbf_sbreg_asap7_900_cg hbf_base_die_ch_asap7_1000_STAGES0_t6 ... | 0: - |
| rtl/hbf/hbf_ram_bw.sv | 95ecd071 | 0: - | 0: - |
| rtl/hbf/hbf_rd_core.sv | 48d1bf89 | 2: hbf_rd_core_asap7_1000_cg_c3 hbf_rd_core_asap7_1000_cg_c2 | 0: - |
| rtl/hbf/hbf_rd_dir.sv | 787c9aa8 | 1: hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3 | 1: hbf_rd_dir_asap7_900_PL_LG7_cg_hard (4aeab7a8) |
| rtl/hbf/hbf_rd_fill.sv | 78f34fdc | 2: hbf_rd_core_asap7_1000_cg_c3 hbf_rd_core_asap7_1000_cg_c2 | 0: - |
| rtl/hbf/hbf_rd_plane.sv | ef405085 | 1: hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3 | 1: hbf_rd_dir_asap7_900_PL_LG7_cg_hard (61cbf50f) |
| rtl/hbf/hbf_rd_port.sv | 13289d48 | 1: hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3 | 1: hbf_rd_port_asap7_900_PL_LG7_cg_hard (34970647) |
| rtl/hbf/hbf_rd_sense.sv | d5d09950 | 2: hbf_rd_core_asap7_1000_cg_c3 hbf_rd_core_asap7_1000_cg_c2 | 0: - |
| rtl/hbf/hbf_rd_xbar.sv | 13feb548 | 2: hbf_rd_core_asap7_1000_cg_c3 hbf_rd_core_asap7_1000_cg_c2 | 0: - |
| rtl/hbf/hbf_route.sv | 234ecfae | 1: hbf_route_asap7_900_cg_hard | 0: - |
| rtl/hbf/hbf_route_join.sv | 9312f1b0 | 1: hbf_route_asap7_900_cg_hard | 0: - |
| rtl/hbf/hbf_route_ord.sv | ad0a38de | 1: hbf_route_asap7_900_cg_hard | 0: - |
| rtl/hbf/hbf_rr.sv | 8a10a616 | 26: hbf_rd_core_asap7_1000_cg_c3 hbf_wr_ctl_asap7_1000_cg_v2_e1 hbf_blk_asap7_1000_cg_v3 hbf_blk_asap7_1000_cg_v4 ... | 0: - |
| rtl/hbf/hbf_rst.sv | 174cc16e | 1: hbf_die_aon_asap7_5000_cg_hard | 0: - |
| rtl/hbf/hbf_sbreg.sv | f4a445ae | 3: hbf_sbreg_asap7_900_cg hbf_base_die_ch_asap7_1000_STAGES0_t6 hbf_base_die_ch_asap7_1000_STAGES0_t5 | 4: hbf_base_die_ch_asap7_1000_STAGES0_t4 (14c2266d) hbf_base_die_ch_asap7_1000_STAGES0_t3 (14c2266d) hbf_base_die_ch_asap7_1000_STAGES0_t2 (14c2266d) hbf_base_die_ch_asap7_1000_STAGES0_t1 (53b0df17) |
| rtl/hbf/hbf_sbreg_host.sv | 25b019a3 | 2: hbf_sbreg_host_asap7_900_cg npu_flash_end_asap7_1000_cg | 0: - |
| rtl/hbf/hbf_sbreg_mux.sv | 098476e4 | 5: hbf_sbreg_host_asap7_900_cg hbf_sbreg_asap7_900_cg hbf_base_die_ch_asap7_1000_STAGES0_t6 npu_flash_end_asap7_1000_cg ... | 4: hbf_base_die_ch_asap7_1000_STAGES0_t4 (a4ddbf11) hbf_base_die_ch_asap7_1000_STAGES0_t3 (330845e1) hbf_base_die_ch_asap7_1000_STAGES0_t2 (330845e1) hbf_base_die_ch_asap7_1000_STAGES0_t1 (9b0597fc) |
| rtl/hbf/hbf_sbreg_pkg.sv | b3339e8c | 9: hbf_sbreg_host_asap7_900_cg hbf_sbreg_asap7_900_cg hbf_base_die_ch_asap7_1000_STAGES0_t6 npu_flash_end_asap7_1000_cg ... | 1: hbf_base_die_ch_asap7_1000_STAGES0_t1 (428cfe31) |
| rtl/hbf/hbf_scr.sv | 4513f2f6 | 4: hbf_rd_core_asap7_1000_cg_c3 hbf_dat_asap7_1000_cg_v4 hbf_rd_core_asap7_1000_cg_c2 hbf_wr_ld_asap7_900_cg_syn | 0: - |
| rtl/hbf/hbf_sync.sv | 06b9618d | 7: hbf_base_die_ch_asap7_1000_STAGES0_t6 hbf_base_die_ch_asap7_1000_STAGES0_t5 hbf_sync_all_asap7_900 hbf_die_aon_asap7_5000_cg_hard ... | 1: hbf_base_die_ch_asap7_1000_STAGES0_t1 (aee8a74f) |
| rtl/hbf/hbf_sync_bus.sv | 5958db17 | 7: hbf_base_die_ch_asap7_1000_STAGES0_t6 hbf_base_die_ch_asap7_1000_STAGES0_t5 hbf_sync_all_asap7_900 hbf_base_die_ch_asap7_1000_STAGES0_t4 ... | 0: - |
| rtl/hbf/hbf_sync_iso.sv | 910e0a4c | 12: hbf_sbreg_host_asap7_900_cg hbf_sbreg_asap7_900_cg hbf_base_die_fdi_asap7_900_cg hbf_base_die_ch_asap7_1000_STAGES0_t6 ... | 0: - |
| rtl/hbf/hbf_sync_req.sv | 705439bc | 7: hbf_base_die_ch_asap7_1000_STAGES0_t6 hbf_base_die_ch_asap7_1000_STAGES0_t5 hbf_sync_all_asap7_900 hbf_base_die_ch_asap7_1000_STAGES0_t4 ... | 0: - |
| rtl/hbf/hbf_sync_rst.sv | 0a6615a0 | 7: hbf_base_die_ch_asap7_1000_STAGES0_t6 hbf_base_die_ch_asap7_1000_STAGES0_t5 hbf_sync_all_asap7_900 hbf_die_aon_asap7_5000_cg_hard ... | 1: hbf_base_die_ch_asap7_1000_STAGES0_t1 (4f2fa696) |
| rtl/hbf/hbf_tap.sv | 74545377 | 1: hbf_route_asap7_900_cg_hard | 0: - |
| rtl/hbf/hbf_therm.sv | 3e425b14 | 1: hbf_mgt_asap7_900_cg_hard | 0: - |
| rtl/hbf/hbf_way.sv | f948a0b1 | 7: hbf_base_die_ch_asap7_1000_STAGES0_t6 hbf_base_die_ch_asap7_1000_STAGES0_t5 hbf_base_die_ch_asap7_1000_STAGES0_t4 hbf_base_die_ch_asap7_1000_STAGES0_t3 ... | 1: hbf_base_die_ch_asap7_1000_STAGES0_t1 (66616a2d) |
| rtl/hbf/hbf_wr_ans.sv | 3816eea1 | 3: hbf_wr_ctl_asap7_1000_cg_v2_e1 hbf_wr_ctl_asap7_1000_cg_v3 hbf_wr_ctl_asap7_1000_cg_v2 | 2: hbf_wr_ctl_asap7_1000_cg (a63dd1e8) hbf_wr_ans_asap7_900_cg_syn (a63dd1e8) |
| rtl/hbf/hbf_wr_core.sv | bcb98899 | 0: - | 0: - |
| rtl/hbf/hbf_wr_ctl.sv | 4f76f5e1 | 3: hbf_wr_ctl_asap7_1000_cg_v2_e1 hbf_wr_ctl_asap7_1000_cg_v3 hbf_wr_ctl_asap7_1000_cg_v2 | 1: hbf_wr_ctl_asap7_1000_cg (42bf520a) |
| rtl/hbf/hbf_wr_dat.sv | e88cd3bc | 1: hbf_dat_asap7_1000_cg_v4 | 0: - |
| rtl/hbf/hbf_wr_dir.sv | 99b59a0b | 1: hbf_wr_dir_asap7_900_cg_hard_v4 | 2: hbf_wr_dir_asap7_900_cg_hard (3f0972e9) hbf_wr_dir_asap7_900_cg_syn (3f0972e9) |
| rtl/hbf/hbf_wr_fw.sv | 3370a5cb | 1: hbf_dat_asap7_1000_cg_v4 | 1: hbf_wr_fw_asap7_900_cg_syn (661d5fa4) |
| rtl/hbf/hbf_wr_in.sv | f837beb3 | 3: hbf_wr_ctl_asap7_1000_cg_v2_e1 hbf_wr_ctl_asap7_1000_cg_v3 hbf_wr_ctl_asap7_1000_cg_v2 | 2: hbf_wr_ctl_asap7_1000_cg (5075fb0d) hbf_wr_in_asap7_900_cg_syn (5075fb0d) |
| rtl/hbf/hbf_wr_ld.sv | 90eddafc | 1: hbf_dat_asap7_1000_cg_v4 | 1: hbf_wr_ld_asap7_900_cg_syn (3a38ed89) |
| rtl/hbf/hbf_wr_pkg.sv | 487d0dbd | 19: hbf_base_die_ch_asap7_1000_STAGES0_t6 hbf_wr_ctl_asap7_1000_cg_v2_e1 hbf_base_die_ch_asap7_1000_STAGES0_t5 hbf_dat_asap7_1000_cg_v4 ... | 0: - |
| rtl/hbf/hbf_wr_pln.sv | 7cd02147 | 1: hbf_dat_asap7_1000_cg_v4 | 1: hbf_wr_pln_asap7_900_cg_syn (78a9773c) |
| rtl/hbf/hbf_wr_way.sv | 5dcded93 | 6: hbf_base_die_ch_asap7_1000_STAGES0_t6 hbf_base_die_ch_asap7_1000_STAGES0_t5 hbf_base_die_ch_asap7_1000_STAGES0_t4 hbf_base_die_ch_asap7_1000_STAGES0_t3 ... | 0: - |
| rtl/hbf_ecc/bch_code_pkg.sv | 280aef4a | 8: hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2 hbf_boot_asap7_900_cg_hard hbf_boot_asap7_900_cg_hard_nofa hbf_dat_asap7_1000_cg_v4 ... | 0: - |
| rtl/hbf_ecc/bch_dec.sv | 2d9fc2ab | 1: hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2 | 3: hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d1 (29bf8ae2) hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_h237 (3748bc48) hbf_ecc_dec_asap7_900_TAG_W7_cg_hard (3748bc48) |
| rtl/hbf_ecc/bch_dec_seq.sv | 83bf85da | 2: hbf_boot_asap7_900_cg_hard hbf_boot_asap7_900_cg_hard_nofa | 0: - |
| rtl/hbf_ecc/bch_enc.sv | 6d23ecbb | 4: hbf_boot_asap7_900_cg_hard hbf_boot_asap7_900_cg_hard_nofa hbf_dat_asap7_1000_cg_v4 hbf_wr_ld_asap7_900_cg_syn | 0: - |
| rtl/hbf_ecc/bch_root.sv | 5410d1d3 | 1: hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d2 | 1: hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d1 (90bb8f79) |
| rtl/hbf_rd_lane.sv | 2adb0086 | 0: - | 0: - |
| rtl/hbf_rd_lane_ctl.sv | 53adcee2 | 1: npu_rd_lane_asap7_1000_cg | 1: hbf_rd_lane_ctl_asap7_900_cg_syn (5530d568) |
| rtl/hbf_rd_lane_dp.sv | 14d813c5 | 1: npu_rd_lane_asap7_1000_cg | 0: - |
| rtl/hbm/hbm_cols.sv | 8e336f63 | 0: - | 0: - |
| rtl/hbm/hbm_ctrl.sv | 6950ccd6 | 0: - | 0: - |
| rtl/hbm/hbm_ctrl_ram.sv | 7bba8a74 | 0: - | 0: - |
| rtl/hbm/hbm_front.sv | 19f75c73 | 0: - | 0: - |
| rtl/hbm/hbm_pkg.sv | f5e65527 | 0: - | 0: - |
| rtl/hbm/hbm_ret.sv | aa0f99d5 | 0: - | 0: - |
| rtl/hbm/hbm_rows.sv | 186e575f | 0: - | 0: - |
| rtl/link/hbf_link_cfg.sv | 7bfe3c07 | 3: hbf_link_dev_asap7_1000_RX_W168_cg_d19 hbf_link_dev_asap7_1000_RX_W168_cg_d18 npu_link_host_asap7_1000_cg | 2: hbf_link_dev_asap7_1000_RX_W168_cg_d17 (9c0aa722) hbf_link_ctl_asap7_900_cg_syn (7bc022cb) |
| rtl/link/hbf_link_core.sv | 35f1ffa1 | 0: - | 0: - |
| rtl/link/hbf_link_ctl.sv | b94543f9 | 2: hbf_link_dev_asap7_1000_RX_W168_cg_d19 hbf_link_dev_asap7_1000_RX_W168_cg_d18 | 2: hbf_link_dev_asap7_1000_RX_W168_cg_d17 (84107956) hbf_link_ctl_asap7_900_cg_syn (bf59ecd1) |
| rtl/link/hbf_link_dev.sv | 48ef54e9 | 3: hbf_link_dev_asap7_1000_RX_W168_cg_d19 hbf_link_dev_asap7_1000_RX_W168_cg_d18 hbf_link_dev_asap7_1000_RX_W168_cg_d17 | 0: - |
| rtl/link/hbf_link_fifo.sv | 8c0a30aa | 4: hbf_link_dev_asap7_1000_RX_W168_cg_d19 hbf_link_dev_asap7_1000_RX_W168_cg_d18 hbf_link_dev_asap7_1000_RX_W168_cg_d17 hbf_link_rx_asap7_900_cg_syn | 0: - |
| rtl/link/hbf_link_give.sv | b6396e38 | 3: hbf_link_dev_asap7_1000_RX_W168_cg_d19 hbf_link_dev_asap7_1000_RX_W168_cg_d18 hbf_link_dev_asap7_1000_RX_W168_cg_d17 | 0: - |
| rtl/link/hbf_link_host.sv | d6a0ea36 | 0: - | 0: - |
| rtl/link/hbf_link_rx.sv | 37ed890f | 1: hbf_link_dev_asap7_1000_RX_W168_cg_d19 | 3: hbf_link_dev_asap7_1000_RX_W168_cg_d18 (fb45e7cc) hbf_link_dev_asap7_1000_RX_W168_cg_d17 (f9f21a24) hbf_link_rx_asap7_900_cg_syn (7535eb5b) |
| rtl/link/hbf_link_rxq.sv | e92fcd54 | 1: hbf_link_dev_asap7_1000_RX_W168_cg_d19 | 3: hbf_link_dev_asap7_1000_RX_W168_cg_d18 (e2cae0c0) hbf_link_dev_asap7_1000_RX_W168_cg_d17 (e2cae0c0) hbf_link_rx_asap7_900_cg_syn (6089907f) |
| rtl/link/hbf_link_rxw.sv | 5a64017a | 4: hbf_link_dev_asap7_1000_RX_W168_cg_d19 hbf_link_dev_asap7_1000_RX_W168_cg_d18 hbf_link_dev_asap7_1000_RX_W168_cg_d17 hbf_link_rx_asap7_900_cg_syn | 0: - |
| rtl/link/hbf_link_slice.sv | 626643c7 | 6: hbf_link_dev_asap7_1000_RX_W168_cg_d19 hbf_link_dev_asap7_1000_RX_W168_cg_d18 hbf_link_dev_asap7_1000_RX_W168_cg_d17 npu_link_host_asap7_1000_cg ... | 0: - |
| rtl/link/hbf_link_tx.sv | ba21521e | 3: hbf_link_dev_asap7_1000_RX_W168_cg_d19 hbf_link_dev_asap7_1000_RX_W168_cg_d18 hbf_link_dev_asap7_1000_RX_W168_cg_d17 | 1: hbf_link_tx_asap7_900_cg_syn (206fa906) |
| rtl/link/npu_host.sv | b051a32d | 1: npu_link_host_asap7_1000_cg | 0: - |
| rtl/link/npu_host_ctl.sv | b136eeee | 1: npu_link_host_asap7_1000_cg | 0: - |
| rtl/link/npu_host_give.sv | 19198fca | 1: npu_link_host_asap7_1000_cg | 0: - |
| rtl/link/npu_host_rx.sv | d3bf79f7 | 1: npu_link_host_asap7_1000_cg | 0: - |
| rtl/link/npu_host_tx.sv | bb007d16 | 1: npu_link_host_asap7_1000_cg | 0: - |
| rtl/link/npu_host_wr.sv | a4c2fa4d | 1: npu_link_host_asap7_1000_cg | 0: - |
| rtl/link/npu_link_csr.sv | bf2d7246 | 1: npu_flash_end_asap7_1000_cg | 0: - |
| rtl/link/npu_link_events.sv | f8bb4fba | 1: npu_link_host_asap7_1000_cg | 0: - |
| rtl/link/npu_link_host.sv | 1b9cc274 | 1: npu_link_host_asap7_1000_cg | 0: - |
| rtl/link/synth/aou_tpsram_edge.sv | 3101020b | 0: - | 0: - |
| rtl/m4_slice.sv | 747f5482 | 0: - | 0: - |
| rtl/mac_tile.sv | d8350035 | 0: - | 0: - |
| rtl/mac_tile_fp4.sv | 5b94173b | 0: - | 0: - |
| rtl/npu/npu_act_seg.sv | fc7d26d2 | 1: npu_act_seg_asap7_1000_cg | 0: - |
| rtl/npu/npu_channel.sv | 67c3cf0e | 0: - | 0: - |
| rtl/npu/npu_disp.sv | c9d77485 | 1: npu_disp_asap7_1000_cg | 0: - |
| rtl/npu/npu_edge_a.sv | aa10ef20 | 1: npu_edge_a_asap7_1000_cg | 0: - |
| rtl/npu/npu_edge_b.sv | 1df79c25 | 1: npu_edge_b_asap7_1000_cg | 0: - |
| rtl/npu/npu_flash_end.sv | 7dd06870 | 1: npu_flash_end_asap7_1000_cg | 0: - |
| rtl/npu/npu_hbm_end.sv | ced31fca | 1: npu_hbm_end_asap7_1000_cg | 0: - |
| rtl/npu/npu_kit.sv | 28e17d3a | 3: npu_spine_asap7_1000_cg attn_spine_asap7_1000_cg attn_trunk_asap7_1000_cg | 0: - |
| rtl/npu/npu_link_tx.sv | 70ecf74d | 4: npu_hbm_end_asap7_1000_cg npu_mid_core_asap7_1000_cg npu_edge_b_asap7_1000_cg npu_rd_lane_asap7_1000_cg | 0: - |
| rtl/npu/npu_mid_core.sv | 28bf403b | 1: npu_mid_core_asap7_1000_cg | 0: - |
| rtl/npu/npu_rd_core.sv | 2ccde340 | 1: npu_flash_end_asap7_1000_cg | 0: - |
| rtl/npu/npu_rd_lane.sv | d7ea8bef | 1: npu_rd_lane_asap7_1000_cg | 0: - |
| rtl/npu/npu_results.sv | ac270763 | 2: npu_edge_b_asap7_1000_cg npu_edge_a_asap7_1000_cg | 0: - |
| rtl/npu/npu_spine.sv | 77145567 | 1: npu_spine_asap7_1000_cg | 0: - |
| rtl/npu/npu_strip.sv | a9d40b1c | 1: npu_strip_asap7_1000_cg | 0: - |
| rtl/npu_hbf_slice.sv | 7f3465f0 | 0: - | 0: - |
| rtl/npu_ramfifo.sv | 6c542c6e | 3: npu_hbm_end_asap7_1000_cg npu_edge_b_asap7_1000_cg npu_edge_a_asap7_1000_cg | 0: - |
| rtl/pe_group_fp4.sv | 5e40126f | 1: pe_group_fp4_asap7_1000_v2 | 0: - |
| rtl/pe_row.sv | 5df344ce | 0: - | 0: - |
| rtl/pe_row_fp4.sv | 83c4d8b7 | 1: pe_row_fp4_asap7_800_cg_hard_v2 | 0: - |
| rtl/ram_1r1w.sv | 010e5463 | 0: - | 0: - |
| rtl/ucie/ucie_adapter.sv | aec6b7e2 | 1: ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | 0: - |
| rtl/ucie/ucie_adapter_lsm.sv | 3172a28a | 1: ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | 0: - |
| rtl/ucie/ucie_adapter_pkg.sv | d1f06573 | 1: ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | 0: - |
| rtl/ucie/ucie_adapter_rx.sv | b434a51c | 1: ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | 0: - |
| rtl/ucie/ucie_adapter_sb.sv | 1b3e5de1 | 1: ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | 0: - |
| rtl/ucie/ucie_adapter_tx.sv | d1773439 | 1: ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | 0: - |
| rtl/ucie/ucie_adapter_wrap.sv | cdb9b7bd | 1: ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard | 0: - |
| rtl/ucie/ucie_logphy.sv | f8197a87 | 0: - | 0: - |
| rtl/ucie/ucie_logphy_align.sv | 26893038 | 0: - | 0: - |
| rtl/ucie/ucie_logphy_ltsm.sv | 29b111fa | 0: - | 0: - |
| rtl/ucie/ucie_logphy_rx.sv | af130718 | 0: - | 0: - |
| rtl/ucie/ucie_logphy_syn.sv | be04d3fc | 0: - | 0: - |
| rtl/ucie/ucie_logphy_tx.sv | aae01dfe | 0: - | 0: - |
| rtl/ucie/ucie_phy_pkg.sv | 53525247 | 0: - | 0: - |
| rtl/ucie/ucie_sideband_rx.sv | 37906725 | 0: - | 0: - |
| rtl/ucie/ucie_sideband_tx.sv | de974c62 | 0: - | 0: - |
| rtl/vec/block_topk.sv | cfbf2c01 | 1: block_topk_asap7_900_cg_hard | 0: - |
| rtl/vec/expert_lists.sv | 1d5460c2 | 0: - | 0: - |
| rtl/vec/fp4_quant.sv | dab483db | 2: norm_rope_unit_asap7_1000_cg npu_mid_core_asap7_1000_cg | 0: - |
| rtl/vec/norm_rope_q8.sv | 16bbd9bc | 1: norm_rope_unit_asap7_1000_cg | 0: - |
| rtl/vec/norm_rope_unit.sv | 053e7af8 | 1: norm_rope_unit_asap7_1000_cg | 0: - |
| rtl/vec/rope_angles.sv | 33af3aa6 | 1: norm_rope_unit_asap7_1000_cg | 0: - |
| rtl/vec/router_top4.sv | 365b7764 | 1: router_top4_asap7_900_cg_hard | 0: - |
| rtl/vec/router_unit.sv | 772a81b9 | 0: - | 0: - |
| rtl/vec/swiglu_lane.sv | 98713839 | 1: swiglu_lane_asap7_900_cg_hard | 0: - |
| rtl/vec/swiglu_q4.sv | 581efbf3 | 1: npu_mid_core_asap7_1000_cg | 0: - |
| rtl/vec/vec_e4m3.sv | f196da0c | 1: norm_rope_unit_asap7_1000_cg | 0: - |
| rtl/vec/vec_fix2f.sv | 1c3071b3 | 4: router_top4_asap7_900_cg_hard swiglu_lane_asap7_900_cg_hard norm_rope_unit_asap7_1000_cg npu_mid_core_asap7_1000_cg | 0: - |
| rtl/vec/vec_queue.sv | fdb6620a | 6: block_topk_asap7_900_cg_hard router_top4_asap7_900_cg_hard eng_reduce_asap7_900_cg_hard norm_rope_unit_asap7_1000_cg ... | 0: - |
| rtl/vec/vec_rsqrt.sv | 9afa9cfe | 1: norm_rope_unit_asap7_1000_cg | 0: - |
| rtl/vec/vec_score16.sv | 85464f75 | 1: block_topk_asap7_900_cg_hard | 0: - |
| rtl/vec/vec_sigmoid.sv | f125f225 | 2: router_top4_asap7_900_cg_hard swiglu_lane_asap7_900_cg_hard | 0: - |
| rtl/vec/vec_silu.sv | c462de47 | 1: swiglu_lane_asap7_900_cg_hard | 0: - |
| rtl/vec/vec_tables.sv | 8b46d612 | 3: router_top4_asap7_900_cg_hard swiglu_lane_asap7_900_cg_hard norm_rope_unit_asap7_1000_cg | 0: - |
| rtl/weight_stage.sv | 7a07e472 | 0: - | 0: - |
| rtl/weight_stage_ctl.sv | c33b90df | 1: weight_stage_ctl_asap7_900_cg_hard | 1: weight_stage_ctl_asap7_900_PART_LG7TAG_W4XA_W12HM_W24_cg_syn (190efcc8) |
