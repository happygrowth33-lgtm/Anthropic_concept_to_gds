#!/bin/bash
# Puts the layout runs of the NPU blocks into the queue, all of them or only the blocks named:   queue.sh [block ...]
# A run takes a copy of the sources and of the flow folder when it is added; after a change of either, add it again (same name, old one goes).
# Each run waits for the macros it uses and for the run before it in one of two chains, so that never more than two are under way.
# IO_LATENCY: ps from the clock pin to the tick of the registers, measured after the quick step (sta.sh <run> 4_1_cts "source /t/depth.tcl"): npu_act_seg
# 425, swiglu_lane 142, fp8_row_core 131; the other cores have the same tree settings as npu_act_seg and take its number until they are measured.
# PRIO=84 FREE=1 queue.sh <block>: this block out of its turn (macros are waited for all the same). FRESH=1: throws away the results of the run.
S=$S; R=lay/npu_rams; E=rtl/engine; N=rtl/npu; V=rtl/vec
want=" $* "; cd lay/flow
run() { # <block> <ps> <MB> <runs to wait for, or - for none> <key=value ...>
  local b=$1 ps=$2 mem=$3 after=$4; shift 4
  [ "$want" = "  " ] || [[ "$want" == *" $b "* ]] || return 0
  python3 lay.py add $b $ps GATE=1 "$@" --prio ${PRIO:-30} --mem $mem $([ $after = - ] || [ "$FREE" ] || echo --after $after) $([ "$FRESH" ] && echo --fresh) --src lay/rtl_npu
}
# a block of the level below for a run of level 3: the finished run, else its outline (outline.py; the adapter's from the base die's strip)
part() { local r=$1; case $(cat lay/runs/$r/state 2>/dev/null) in done*) echo $r;; *) [ -d lay/npu/outl/${r%%_asap7*} ] && echo lay/npu/outl/${r%%_asap7*} || echo lay/chan/outl/${r%%_asap7*};; esac; }
# a hard macro inside a level-2 core: always the finished run. OUTL=1: its outline from the clock tree stage (quick_macro.sh), so that the FIRST PHASE of the core
# need not wait; before the core is routed add it again without OUTL (FRESH=1).
mac() { [ "$OUTL" ] && part $1 || echo $1; }
# --- hard macros of the expert engine
run swiglu_lane       900 1100 - FILES="$V/vec_tables.sv $V/vec_fix2f.sv $V/vec_sigmoid.sv $V/vec_silu.sv $V/swiglu_lane.sv" HARD="93.312 60.48" IO_LATENCY=140
run weight_stage_ctl  900 2200 - FILES="rtl/weight_stage_ctl.sv" HARD="194.4 99.36" IO_LATENCY=130
run eng_reduce        900 1300 weight_stage_ctl_asap7_900_cg_hard FILES="$E/eng_pkg.sv $V/vec_queue.sv $E/eng_ramq.sv $E/eng_fadd.sv $E/eng_reduce.sv" HARD="94.608 94.608" IO_LATENCY=110
# --- cores of the channel strip
run npu_rd_lane      1000 2300 swiglu_lane_asap7_900_cg_hard FILES="$N/npu_link_tx.sv $E/eng_fifo.sv rtl/hbf_rd_lane_ctl.sv rtl/hbf_rd_lane_dp.sv $N/npu_rd_lane.sv" RAMS=$R/rd IO_LATENCY=425
A=third_party/tt-oca-harness-aou/RTL; K=rtl/link
run npu_link_host    1000 2200 npu_rd_lane_asap7_1000_cg \
  FILES="$A/packet_def_pkg.sv $A/AOU_FDI_BRINGUP_CTRL.sv $A/AOU_TX_FDI_IF.sv $A/AOU_ACTIVATION_CTRL.sv $A/AOU_CORE_SFR.v $A/AOU_SYNC_FIFO_NS1M.sv \
         rtl/hbf/hbf_sync_iso.sv rtl/hbf/hbf_base_die_fdi.sv $K/hbf_link_slice.sv $K/hbf_link_cfg.sv $K/npu_host_give.sv $K/npu_host_ctl.sv $K/npu_host_rx.sv $K/npu_host_tx.sv $K/npu_host_wr.sv $K/npu_link_events.sv $K/npu_host.sv $K/npu_link_host.sv" IO_LATENCY=425
run npu_act_seg      1000 2200 npu_link_host_asap7_1000_cg FILES="$N/npu_act_seg.sv" RAMS=$R/act IO_LATENCY=425
run npu_hbm_end      1000 1600 npu_act_seg_asap7_1000_cg FILES="$E/eng_pkg.sv $E/eng_fifo.sv rtl/npu_ramfifo.sv $N/npu_link_tx.sv $N/npu_hbm_end.sv" RAMS=$R/hbm IO_LATENCY=425
run npu_edge_a       1000 2200 eng_reduce_asap7_900_cg_hard FILES="$E/eng_pkg.sv $E/eng_fifo.sv $E/eng_ramq.sv rtl/npu_ramfifo.sv $N/npu_results.sv $N/npu_edge_a.sv" RAMS=$R/mid IO_LATENCY=425
run npu_edge_b       1000 2300 npu_edge_a_asap7_1000_cg,eng_reduce_asap7_900_cg_hard \
  FILES="$E/eng_pkg.sv $E/eng_fifo.sv $E/eng_ramq.sv rtl/npu_ramfifo.sv $N/npu_link_tx.sv $N/npu_results.sv $N/npu_edge_b.sv" RAMS=$R/mid MACROS="$(mac eng_reduce_asap7_900_cg_hard)" IO_LATENCY=425
run npu_mid_core     1000 2300 npu_act_seg_asap7_1000_cg,weight_stage_ctl_asap7_900_cg_hard,swiglu_lane_asap7_900_cg_hard \
  FILES="$E/eng_pkg.sv $E/eng_fifo.sv $E/eng_join.sv $E/eng_xnet.sv $E/eng_gather.sv $E/eng_out.sv $V/vec_queue.sv $V/vec_fix2f.sv $V/fp4_quant.sv $V/swiglu_q4.sv $N/npu_link_tx.sv $N/npu_mid_copy.sv $N/npu_mid_core.sv" \
  MACROS="$(mac weight_stage_ctl_asap7_900_cg_hard) $(mac swiglu_lane_asap7_900_cg_hard)" IO_LATENCY=425
run npu_disp         1000 2300 npu_mid_core_asap7_1000_cg \
  FILES="$E/eng_pkg.sv $E/eng_fifo.sv $E/eng_announce.sv $E/eng_maker.sv $E/eng_lots.sv $E/eng_retire.sv $E/eng_root.sv $E/eng_dispatch.sv $E/eng_lists.sv $V/vec_queue.sv $N/npu_disp.sv" RAMS=$R/disp IO_LATENCY=425
run npu_spine        1000 1200 - FILES="$N/npu_kit.sv $N/npu_spine.sv" IO_LATENCY=2600
# --- level 3
H=rtl/hbf
run npu_flash_end    1000 2600 - FILES="$H/hbf_pkg.sv $H/hbf_mgt_pkg.sv $H/hbf_csr_pkg.sv $H/hbf_sbreg_pkg.sv $H/hbf_sync_iso.sv $H/hbf_sbreg_mux.sv $H/hbf_sbreg_host.sv \
  $K/npu_link_csr.sv $E/eng_fifo.sv $N/npu_wr_back.sv $N/npu_rd_core.sv $N/npu_flash_end.sv" MACROS="$(part npu_rd_lane_asap7_1000_cg) $(part npu_link_host_asap7_1000_cg) $(part ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard)" IO_LATENCY=${TICK:-800}
run npu_strip        1000 3000 npu_spine_asap7_1000_cg,npu_act_seg_asap7_1000_cg,npu_edge_a_asap7_1000_cg,npu_edge_b_asap7_1000_cg,npu_mid_core_asap7_1000_cg,npu_hbm_end_asap7_1000_cg FILES="$E/eng_pkg.sv $N/npu_strip.sv" IO_LATENCY=2600 \
  MACROS="$(part npu_spine_asap7_1000_cg) $(part npu_act_seg_asap7_1000_cg) $(part npu_edge_a_asap7_1000_cg) $(part npu_edge_b_asap7_1000_cg) $(part npu_mid_core_asap7_1000_cg) $(part npu_hbm_end_asap7_1000_cg) $(part mac_tile_fp4_core_asap7_1000)"
# --- attention
run fp8_row_core      900 1300 npu_mid_core_asap7_1000_cg FILES="rtl/attn/attn_pkg.sv rtl/attn/fp8_dot16.sv rtl/attn/fp8_row_core.sv" HARD="90.72 63.504" IO_LATENCY=130
run attn_group       1000 2300 npu_edge_b_asap7_1000_cg,fp8_row_core_asap7_900_cg_hard FILES="rtl/attn/attn_pkg.sv rtl/attn/attn_exp.sv rtl/attn/attn_group.sv" RAMS=$R/attn MACROS="$(mac fp8_row_core_asap7_900_cg_hard)" IO_LATENCY=425
run attn_head        1000 2300 attn_group_asap7_1000_cg \
  FILES="rtl/attn/attn_pkg.sv rtl/attn/attn_fifo.sv rtl/attn/attn_seq.sv rtl/attn/attn_load.sv rtl/attn/attn_kvbuf.sv rtl/attn/attn_yport.sv rtl/attn/attn_norm.sv rtl/attn/attn_head.sv" RAMS=$R/head IO_LATENCY=425
A3=rtl/attn
run attn_turn        1000 1500 attn_group_asap7_1000_cg FILES="$A3/attn_pkg.sv $A3/attn_turn.sv"
run attn_trunk       1000 1300 attn_turn_asap7_1000_cg FILES="$N/npu_kit.sv $A3/attn_pkg.sv $A3/attn_trunk.sv" IO_LATENCY=${ATICK:-1600}
run attn_spine       1000 1000 attn_turn_asap7_1000_cg FILES="$N/npu_kit.sv $A3/attn_spine.sv" IO_LATENCY=${ATICK:-1600}
run attn_tile        1000 3000 attn_group_asap7_1000_cg,attn_head_asap7_1000_cg,attn_turn_asap7_1000_cg,attn_trunk_asap7_1000_cg,attn_spine_asap7_1000_cg FILES="$A3/attn_pkg.sv $A3/attn_tile.sv" \
  IO_LATENCY=${ATICK:-1600} MACROS="$(part attn_group_asap7_1000_cg) $(part attn_head_asap7_1000_cg) $(part attn_turn_asap7_1000_cg) $(part attn_trunk_asap7_1000_cg) $(part attn_spine_asap7_1000_cg)"
# --- vector units
run router_top4       900 1500 attn_head_asap7_1000_cg FILES="$V/vec_tables.sv $V/vec_fix2f.sv $V/vec_sigmoid.sv $V/vec_queue.sv $V/router_top4.sv" HARD="98.928 98.28" IO_LATENCY=130
run block_topk        900 2200 router_top4_asap7_900_cg_hard FILES="$V/vec_score16.sv $V/vec_queue.sv $V/block_topk.sv" HARD="132.624 132.3" IO_LATENCY=150
run norm_rope_unit   1000 2400 block_topk_asap7_900_cg_hard \
  FILES="$V/vec_tables.sv $V/vec_fix2f.sv $V/vec_rsqrt.sv $V/vec_e4m3.sv $V/fp4_quant.sv $V/vec_queue.sv $V/rope_angles.sv $V/norm_rope_q8.sv $V/norm_rope_unit.sv" RAMS=$R/norm IO_LATENCY=425
run router_unit      1000 2200 norm_rope_unit_asap7_1000_cg \
  FILES="$V/vec_tables.sv $V/vec_fix2f.sv $V/vec_sigmoid.sv $V/vec_queue.sv $V/router_top4.sv $V/expert_lists.sv $V/router_unit.sv" RAMS=$R/router IO_LATENCY=425
# --- HBM4 controller
run hbm_ctrl_ram     1000 2400 - \
  FILES="rtl/hbm/hbm_pkg.sv rtl/hbm/hbm_front.sv rtl/hbm/hbm_rows.sv rtl/hbm/hbm_cols.sv rtl/hbm/hbm_ret.sv rtl/hbm/hbm_ctrl.sv rtl/hbm/hbm_ctrl_ram.sv" RAMS=$R/hbm_ctrl IO_LATENCY=425
# --- level 4: complete NPU flash channel
run npu_channel      1000 3200 npu_strip_asap7_1000_cg,npu_flash_end_asap7_1000_cg \
  FILES="$E/eng_pkg.sv $N/npu_channel.sv" IO_LATENCY=2600 MACROS="$(part npu_strip_asap7_1000_cg) $(part npu_flash_end_asap7_1000_cg)"
