<!-- model/bus_widths.py writes the parts between the marks; change the rest here. -->

# How wide every bus has to be

The way of the data runs from the flash cells over the base die and the link to the expert tiles, from there to HBM and back, and from HBM over the network
to the attention and vector tiles, to the other die and to the host. This page lists every bus on that way: its width, what it can carry, what MiniMax M4 and
DeepSeek-V4.1-Flash ask for, and what half or twice the width would do to the speed.

## Answer

<!-- answer -->
1. **The widths of the plan are right, three widths of today's circuits are too small.** In the mean of all 38 model files (8K \| 114K) half of any one bus costs at least 1.2 \| 0.2 %, at most 21.7 \| 16.0 %. Twice any one brings +0.9 \| +1.0 % at most. Energy does not decide: all buses on the chip take 5 of the 191 J of an M4 step.
2. **The bottleneck today is the link to the flash stacks.** It is counted with the 192 GB/s per channel that the HBF standard promises. In the busiest millisecond the models use 100 \| 87 % of it (M4 \| V4.1-Flash), but only 75 \| 65 % of the buses before and behind it.
3. **The next one is the HBM port**: 98 \| 94 % of its time is taken. HBM4 fixes its width. Behind it, for V4.1-Flash, come the attention tiles. No bus that we could widen on the chip brings either model more than 1.8 %.
4. **First change, no wire: use the whole rate of the link.** Both link ends carry 219.4 GB/s in RTL, the base die behind them 256. That brings +12.2 \| +11.1 \| +9.0 % for M4 at 8K \| 114K \| 294K, +3.4 \| +3.2 \| +3.0 % for V4.1-Flash, +2.5 \| +3.6 % in the mean at 8K \| 114K, for 0 mm². The ring link (224 GB/s) stays wide enough. It counts only for our own base die (the standard promises 192) and for a sense of at most 2.4 µs with 128 planes.
5. **Second change: eight result ports in the attention tile** (`NR` = 16 in `rtl/attn/attn_tile.sv`, today 64). Today's two cost V4.1-Flash 12.4 \| 12.0 \| 11.6 %, M4 nothing, the mean 10.3 \| 6.4 %. Eight cost 0.34 mm² per die; in RTL an output of 1,024 inputs then takes 17.7 cycles instead of 75.2.
6. **Third change: the way of the activations**, 576 instead of 288 bits into their store (`xw_data` of `rtl/engine/expert_engine.sv`) and eight instead of four lanes of the chain (`eng_xnet.sv`). The first costs V4.1-Flash 3.7 \| 3.5 \| 3.4 %, the mean 2.9 \| 1.4 %; the second neither model, but the mean 3.5 \| 1.4 %, because of files with 8-bit activations. All three widths of today together cost V4.1-Flash 16.0 \| 15.5 \| 15.0 %, the mean 15.9 \| 8.8 %, M4 nothing.
7. **The network keeps its widths.** A memory plane of 1,024 bits costs M4 0.1 \| 0.6 \| 1.6 %, V4.1-Flash 8.2 \| 8.1 \| 7.8 %, the mean 11.2 \| 11.3 % and saves 8 mm² per die; one of 4,096 brings nothing. Half the second plane costs the mean 2.9 \| 1.4 %, half the bridge 3.9 \| 1.9 %. Open is where the wires go: finished layouts fill M1 to M7 of a tile. In channels beside the tiles every row needs 0.20 mm, with 1,024 bits 0.13 mm.
8. **The ring link needs its 1,792 bits in both directions**: 896 cost M4 9.0 \| 9.9 \| 11.5 % and V4.1-Flash 4.3 \| 4.1 \| 4.0 %. It never needs both at once: one set of wires would lose nothing and take 37 instead of 59 % of the tracks below the FP4 block, but our cell library has no driver that can let go of a wire.
9. **Nothing is so wide that a cut would pay.** Least used are the copies (1 \| 1 %, they share the wires of the weights), the writes to flash (7 \| 7), the results of the down matrices (6 \| 8) and the results into a memory port (12 \| 14). But half of the last costs the mean 1.5 \| 1.0 % (Qwen3.8-Flash-Next-125B-A6B: 12 %) and frees only 4,096 wires per die, 1.6 % of the tracks below the FP4 block; half the sums costs 1.2 \| 0.2 % (Ergo: 33 %).
10. **For hours heat counts, not width.** At 0.60 TB/s per stack half the core-die bus, the network or the ring link costs M4 at most 0.5 %. But V4.1-Flash then lives from experts in spare HBM, and the way back from HBM to the strip carries them: with 896 bits it loses 23.1 \| 22.1 \| 21.4 %.
<!-- end of answer -->

<img src="img/bus_widths.svg" alt="Use of every bus in the busiest millisecond of a step, as bars for MiniMax M4 and DeepSeek V4.1-Flash" width="900">

## The buses

One row for each bus, in the order of the way. "Carries" is what is left for data in one direction. "Today" means that the circuit of today carries less than the plan.

<!-- buses -->
| Bus | Bits | Where the width stands | Clock | Carries, GB/s | Overhead taken off | Measured in RTL, GB/s | What limits it | Fixed by a standard |
|---|---|---|---|---|---|---|---|---|
| Core-die bus, flash dies to base die | 2,304 | rtl/hbf/hbf_base_die_ch.sv:119 (nq_data, 2,304)<br>rtl/hbf/hbf_base_die_ch.sv:123 (ni_data, 2,304) | 1 GHz | 256 | 256 of the 2,304 bits are check bits | 256 whole channel, link without limit | 128 planes give 262 GB/s at 2 us | - |
| Decoders of the error correction, four in a channel | 512 | rtl/hbf/hbf_ecc_dec.sv:16 (o_data, 512)<br>rtl/hbf/hbf_rd_core.sv:404 (dq_data, 1,024) | 1 GHz | 64 | - | - | one word of 64 bytes per cycle | - |
| Read ports of a channel, 4 x 512 bits | 4 x 512 | rtl/hbf/hbf_channel.sv:56 (r_data, 2,048)<br>rtl/link/npu_link_host.sv:24 (r_data, 2,048) | 1 GHz | 256 | - | 219.4 four ports; 64 one port | 64 GB/s a port, so all four are needed | HBF: 1, 2 or 4 ports of 512 bits |
| Link to the flash stack: UCIe module of 64 lanes at 32 GT/s, a flit of 2,048 bits per cycle | 2,048 | rtl/hbf/hbf_base_die_ch.sv:80 (r_lp_data, 2,048)<br>rtl/link/hbf_link_dev.sv:75 (lp_data, 2,048)<br>rtl/npu/npu_flash_end.sv:16 (r_pl_data, 2,048) | 1 GHz | 192 | the standard counts 75 % of 256 GB/s | 219.43 both link ends; 219.4 with the reader; 218.8 with staging and attention | the 64 lanes | HBF: 64 lanes, 32 GT/s at most |
| Words of a strip: readers, staging, both expert tiles | 2,048 | rtl/npu/npu_strip.sv:81 (hw_data, 2,048)<br>rtl/npu/npu_strip.sv:72 (ul_d_i, 2,048)<br>rtl/weight_stage.sv:86 (i_data, 2,048)<br>rtl/npu/npu_hbm_end.sv:13 (hw_d, 2,048)<br>rtl/npu/npu_rd_core.sv:42 (l_d, 2,048) | 1 GHz | 256 | - | 191.5 M4; the bench gives 192 | one word of 256 bytes per cycle | - |
| Ring link, experts on their way to HBM | 1,792 | docs/design/soc.md:142 | 1 GHz | 224 | 7 words in 8 beats | - | HBM takes 256 GB/s if it only writes | - |
| Ring link, experts back from HBM | 1,792 | docs/design/soc.md:142 | 1 GHz | 224 | 7 words in 8 beats | - | HBM gives 200 GB/s if it only reads | - |
| Copies between flash and HBM (DMA), words from flash | 2,048 | planned, no file yet | 1 GHz | 256 | - | - | comes after everything else at the HBM port | - |
| HBM port of 8 pseudo-channels | 2,048 | rtl/hbm/hbm_ctrl.sv:46 (hw_data, 2,048)<br>rtl/hbm/hbm_ctrl.sv:60 (kd_data, 2,048) | 1 GHz | 230 | reads 200, writes 256 GB/s, both at once 230 | 200 reads; 256 writes | bank groups of HBM4 (reads), word per cycle (writes) | HBM4: 256 pins a port |
| Near link, words from HBM to the network | 1,792 | docs/design/soc.md:139 | 1 GHz | 224 | 7 words in 8 beats | - | HBM gives 200 GB/s | - |
| Near link, results into a port | 512 | docs/design/soc.md:137 | 1 GHz | 64 | - | - | four beats per word | - |
| Memory plane of the network, its busiest line | 2,048 | docs/design/soc.md:68 | 1 GHz | 248.3 | 3 % for the change of clock between tiles | - | one word per cycle and line | - |
| Second plane, its busiest line | 576 | docs/design/soc.md:68 | 1 GHz | 62.1 | 64 of 72 bytes, 3 % for the change of clock | - | one packet per cycle and line | - |
| Words into an attention tile | 2,048 | rtl/attn/attn_tile.sv:70 (kd_data, 2,048) | 1 GHz | 256 | - | - | the tile uses 64 bytes per cycle | - |
| Operands into the rows of an attention tile | 512 | rtl/attn/attn_tile.sv:45 (x_data, 512) | 1 GHz | 64 | - | - | one word of 64 bytes per cycle | - |
| Result ports of an attention tile | 8 x 52 (today 2 x 52) | rtl/attn/attn_tile.sv:28 (NR, 64)<br>docs/design/soc.md:230 | 1 GHz | 16 (today 4) | - | - | one sum per cycle and port, room for two outputs a port | - |
| Bridge to the other die, memory words | 2,117 | docs/design/soc.md:266 | 1 GHz | 236 | 250 of 256 bytes of a flit, 2,048 of 2,117 bits | - | one UCIe module each way | - |
| Bridge to the other die, small packets | 3 x 634 | docs/design/soc.md:266 | 1 GHz | 188 | three packets in a flit | - | one UCIe module each way | - |
| Activations into the store of a stack | 576 (today 288) | rtl/engine/expert_engine.sv:71 (xw_data, 288)<br>docs/design/soc.md:255 | 1 GHz | 72 (today 36) | scales counted | - | a packet of 128 activations per cycle | - |
| Chain of the activations past the expert tiles of a stack | 8 x 72 (today 4 x 72) | rtl/engine/eng_xnet.sv:26 (dn_data_o, 288)<br>rtl/engine/eng_xnet.sv:41 (up_data_o, 288)<br>docs/design/soc.md:256 | 1 GHz | 72 (today 36) | scales counted | 2.6 M4, four lanes, need of the bench; 6 V4.1-Flash, four lanes, need of the bench | eight words of 72 bits per cycle, four today | - |
| Sums of the experts of a stack to HBM | 256 | rtl/npu/npu_strip.sv:101 (o_data, 256)<br>docs/design/soc.md:302 | 1 GHz | 31 | places for words under way | - | 16 words a port under way | - |
| Results of the down matrices, strip to HBM and back | 128 | rtl/npu/npu_edge_b.sv:32 (pd_d, 128)<br>rtl/npu/npu_strip.sv:90 (pw_data, 512) | 1 GHz | 16 | - | - | a beat of 128 bits per cycle | - |
| Writes to flash, four lanes of 128 bits | 4 x 128 | rtl/link/npu_link_host.sv:30 (wr_d, 512)<br>rtl/npu/npu_rd_core.sv:46 (wr, 516) | 1 GHz | 51.2 | an address word for every four of data | 3.481 into the flash; 64 link, four ports | the flash: 64 pages of 4 KiB in 75 us | - |
| Registers: chain past the strips, sideband of the link | 32 | rtl/npu/npu_channel.sv:46 (ca_i, 32)<br>rtl/hbf/hbf_base_die_ch.sv:96 (r_lp_cfg, 32) | 1 GHz; sideband 800 MHz | 0.1 | one access at a time | - | sideband of UCIe: 800 Mb/s | - |
| Link to the host | 512 | docs/design/soc.md:267 | 1 GHz | 64 | - | - | a word of 64 bytes per cycle; matters only when a model is loaded | - |
<!-- end of buses -->

- **1 GHz and 256 bytes** are the measure of the flash side: a channel moves one word of 2,048 bits per cycle at most. The link counts with 75 % of that, the share that the
  HBF standard calls "maximum user bandwidth" for 64 lanes at 32 GT/s. The other widths up to the expert tiles have a quarter in reserve.
- **HBM** gives less when it reads (200 GB/s, limited by its bank groups) than the 256 GB/s that its port could pass on. So its row shows the share of its time that is taken.
- **The network** has no single bus. Its two rows show the line that is used most. For the memory plane that is a line between the attention tiles or one of row 6, for the
  second plane a line on which activations, sums and the messages of a quarter of the tiles meet.

## What the models ask for

Three numbers stand for requests of 8,000 \| 114,400 \| 294,000 tokens, 128 at a time. "Busiest ms" is the highest mean over any millisecond of a step. All needs are calculated:
the step model (`docs/step_model.md`) puts the work of a layer into its order, and `model/bus_widths.py` plays this order again and writes down what moves when.
An older script counted the same flows in another way (`studies/soc_arch/loads5.txt`, mean over the time between two streams of weights, without the end of the step). Against it the
replay gives 0.10 | 0.14 | 0.29 | 0.29 instead of 0.09 | 0.14 | 0.29 | 0.29 of a line for the words out of a port (M4 and V4.1-Flash at 8K and 114K each), and between -9 and +10 % for
results, bridge and sums.

<!-- needs -->
| Bus, one of them | Carries, GB/s | M4, mean | M4, busiest ms | use, % | V4.1-Flash, mean | V4.1-Flash, busiest ms | use, % |
|---|---|---|---|---|---|---|---|
| Core-die bus | 256 | 172.5 \| 172.4 \| 171.1 | 192.0 \| 192.0 \| 192.0 | **75 \| 75 \| 75** | 140.2 \| 132.1 \| 126.6 | 167.2 \| 167.2 \| 167.2 | **65 \| 65 \| 65** |
| Decoders of the error correction | 64 | 43.1 \| 43.1 \| 42.8 | 48.0 \| 48.0 \| 48.0 | **75 \| 75 \| 75** | 35.0 \| 33.0 \| 31.6 | 41.8 \| 41.8 \| 41.8 | **65 \| 65 \| 65** |
| Read ports of a channel | 256 | 172.5 \| 172.4 \| 171.1 | 192.0 \| 192.0 \| 192.0 | **75 \| 75 \| 75** | 140.2 \| 132.1 \| 126.6 | 167.2 \| 167.2 \| 167.2 | **65 \| 65 \| 65** |
| Link to the flash stack | 192 | 172.5 \| 172.4 \| 171.1 | 192.0 \| 192.0 \| 192.0 | **100 \| 100 \| 100** | 140.2 \| 132.1 \| 126.6 | 167.2 \| 167.2 \| 167.2 | **87 \| 87 \| 87** |
| Words of a strip | 256 | 172.5 \| 172.4 \| 171.1 | 192.0 \| 192.0 \| 192.0 | **75 \| 75 \| 75** | 140.2 \| 132.1 \| 126.6 | 167.2 \| 167.2 \| 167.2 | **65 \| 65 \| 65** |
| Ring link, experts to HBM | 224 | 78.1 \| 83.1 \| 81.5 | 181.9 \| 181.9 \| 181.9 | **81 \| 81 \| 81** | 67.1 \| 63.2 \| 60.6 | 94.5 \| 95.2 \| 95.9 | **42 \| 43 \| 43** |
| Ring link, experts back from HBM | 224 | 78.1 \| 83.1 \| 81.5 | 178.9 \| 178.7 \| 181.7 | **80 \| 80 \| 81** | 67.1 \| 63.2 \| 60.6 | 93.8 \| 93.8 \| 93.8 | **42 \| 42 \| 42** |
| Copies between flash and HBM (DMA) | 256 | 0.4 \| 0.4 \| 0.4 | 3.5 \| 3.5 \| 3.5 | **1 \| 1 \| 1** | 0.3 \| 0.3 \| 0.3 | 3.5 \| 3.5 \| 3.5 | **1 \| 1 \| 1** |
| HBM port of 8 pseudo-channels | 230 | 174.4 \| 189.4 \| 189.4 | 222.4 \| 224.8 \| 229.0 | **98 \| 98 \| 99** | 182.5 \| 174.4 \| 168.9 | 213.1 \| 213.1 \| 213.1 | **94 \| 94 \| 94** |
| Near link, words from HBM to the network | 224 | 15.1 \| 20.0 \| 23.2 | 124.1 \| 124.1 \| 124.1 | **55 \| 55 \| 55** | 40.8 \| 41.0 \| 41.0 | 152.5 \| 152.5 \| 152.5 | **68 \| 68 \| 68** |
| Near link, results into a port | 64 | 2.6 \| 2.3 \| 2.3 | 8.0 \| 7.7 \| 6.7 | **12 \| 12 \| 11** | 6.0 \| 5.6 \| 5.4 | 8.9 \| 8.9 \| 8.9 | **14 \| 14 \| 14** |
| Memory plane of the network | 248.3 | 36.0 \| 52.8 \| 53.3 | 142.1 \| 142.1 \| 142.1 | **57 \| 57 \| 57** | 49.1 \| 48.7 \| 48.6 | 152.5 \| 152.5 \| 152.5 | **61 \| 61 \| 61** |
| Second plane | 62.1 | 9.8 \| 9.9 \| 10.0 | 13.2 \| 13.1 \| 13.3 | **21 \| 21 \| 21** | 22.4 \| 21.2 \| 20.5 | 26.0 \| 26.0 \| 26.0 | **42 \| 42 \| 42** |
| Words into an attention tile | 256 | 23.7 \| 28.8 \| 29.7 | 64.0 \| 64.0 \| 64.0 | **25 \| 25 \| 25** | 24.6 \| 26.9 \| 28.5 | 62.7 \| 62.7 \| 63.6 | **24 \| 24 \| 25** |
| Operands into the rows of an attention tile | 64 | 2.3 \| 5.3 \| 5.1 | 17.8 \| 17.1 \| 13.6 | **28 \| 27 \| 21** | 8.9 \| 8.3 \| 8.0 | 15.4 \| 13.0 \| 13.0 | **24 \| 20 \| 20** |
| Result ports of an attention tile | 16 | 0.9 \| 0.8 \| 0.8 | 2.7 \| 2.6 \| 2.3 | **17 \| 16 \| 14** | 1.7 \| 1.6 \| 1.6 | 3.2 \| 3.2 \| 3.2 | **20 \| 20 \| 20** |
| Bridge to the other die, memory words | 236 | 32.6 \| 27.5 \| 27.3 | 124.1 \| 118.7 \| 103.7 | **53 \| 50 \| 44** | 47.4 \| 44.7 \| 42.8 | 84.3 \| 74.3 \| 74.3 | **36 \| 31 \| 31** |
| Bridge to the other die, small packets | 188 | 13.6 \| 12.4 \| 12.3 | 31.0 \| 29.7 \| 25.9 | **17 \| 16 \| 14** | 22.3 \| 21.0 \| 20.1 | 30.1 \| 29.1 \| 29.1 | **16 \| 15 \| 15** |
| Activations into the store of a stack | 72 | 1.9 \| 1.9 \| 1.9 | 4.1 \| 4.1 \| 4.1 | **6 \| 6 \| 6** | 5.5 \| 5.2 \| 4.9 | 8.8 \| 8.8 \| 8.8 | **12 \| 12 \| 12** |
| Chain of the activations past the expert tiles of a stack | 72 | 3.3 \| 3.3 \| 3.2 | 7.0 \| 7.0 \| 7.1 | **10 \| 10 \| 10** | 11.9 \| 11.2 \| 10.8 | 16.7 \| 16.7 \| 16.7 | **23 \| 23 \| 23** |
| Sums of the experts of a stack to HBM | 31 | 4.6 \| 4.6 \| 4.6 | 9.9 \| 10.0 \| 10.0 | **32 \| 32 \| 32** | 8.0 \| 7.5 \| 7.2 | 11.2 \| 11.2 \| 11.2 | **36 \| 36 \| 36** |
| Results of the down matrices | 16 | 0.4 \| 0.4 \| 0.4 | 0.9 \| 0.9 \| 0.9 | **6 \| 6 \| 6** | 0.9 \| 0.9 \| 0.8 | 1.3 \| 1.3 \| 1.3 | **8 \| 8 \| 8** |
| Writes to flash | 51.2 | 0.4 \| 0.4 \| 0.4 | 3.5 \| 3.5 \| 3.5 | **7 \| 7 \| 7** | 0.3 \| 0.3 \| 0.3 | 3.5 \| 3.5 \| 3.5 | **7 \| 7 \| 7** |
| Registers | 0.1 | 0.0 \| 0.0 \| 0.0 | 0.0 \| 0.0 \| 0.0 | **0 \| 0 \| 0** | 0.0 \| 0.0 \| 0.0 | 0.0 \| 0.0 \| 0.0 | **0 \| 0 \| 0** |
| Link to the host | 64 | 0.0 \| 0.0 \| 0.0 | 0.0 \| 0.0 \| 0.0 | **0 \| 0 \| 0** | 0.0 \| 0.0 \| 0.0 | 0.0 \| 0.0 \| 0.0 | **0 \| 0 \| 0** |
<!-- end of needs -->

A bus can slow a step down although its busiest millisecond is far from full. A layer of V4.1-Flash takes only 0.8 ms, and in it the words for the other die move in short bursts, at the full
speed of the bridge, while the tiles wait for them: it works a fifth of the step, but half its width costs 10 % of the speed. The table above does not show that, the next one does.

## Half and twice the width

The first row shows tokens per second of the whole package, the others the change in per cent. The mean is taken over all model files of the step model.
"Tracks" is the share of the wires that fit through the narrowest place of a bus, on the layers that the plan gives to it; the plan allows 60 %. Areas are cells at 60 % filling and
memories, for one compute die.
J per step holds memories, links, wires, routers and the power that flows without work, but not the arithmetic; 114,400 tokens.

<!-- sweep -->
| Width | M4, tok/s: 8K \| 114K \| 294K, change in % | V4.1-Flash, change in % | Mean of all model files, 8K \| 114K | Use of this bus, busiest ms, M4 \| V4.1-Flash, % | Wires | Tracks at its narrowest place, % | mm² per die | J per step, M4 \| V4.1-Flash |
|---|---|---|---|---|---|---|---|---|
| As planned | 3,850 \| 3,848 \| 3,818 | 13,903 \| 13,099 \| 12,555 | 0 | - | - | - | - | 191.5 \| 40.6 |
| Memory plane 512 bits | -28.4 \| -31.7 \| -36.2 | -41.9 \| -41.4 \| -41.0 | -45.9 \| -45.8 | 161 \| 211 | -3,072 | 39 to 17 | -12.7 | 202.4 \| 44.6 |
| Memory plane 1,024 bits | -0.1 \| -0.6 \| -1.6 | -8.2 \| -8.1 \| -7.8 | -11.2 \| -11.3 | 75 \| 115 | -2,048 | 39 to 25 | -8.0 | 190.5 \| 41.1 |
| Memory plane 4,096 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 | 29 \| 31 | +4,096 | 39 to 68 | +15.9 | 191.5 \| 40.6 |
| Second plane 288 bits | -0.0 \| -0.0 \| -0.1 | -3.7 \| -3.5 \| -3.4 | -2.9 \| -1.4 | 42 \| 80 | -576 | 39 to 35 | -2.0 | 191.7 \| 40.8 |
| Second plane 1,152 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 | 11 \| 21 | +1,152 | 39 to 47 | +5.8 | 191.5 \| 40.6 |
| Ring link 896 bits each way | -9.0 \| -9.9 \| -11.5 | -4.3 \| -4.1 \| -4.0 | -3.0 \| -3.6 | 100 \| 67 | -57,344 | 59 to 38 | -1.4 | 165.8 \| 39.4 |
| Ring link 896 bits to HBM, 1,792 back | -8.9 \| -9.8 \| -11.4 | -1.7 \| -1.7 \| -1.6 | -1.8 \| -2.1 | 100 \| 71 | -57,344 | 59 to 38 | -1.4 | 166.0 \| 40.4 |
| Ring link 1,792 bits to HBM, 896 back | -0.2 \| -0.5 \| -3.2 | -4.1 \| -4.0 \| -3.9 | -1.9 \| -2.0 | 100 \| 67 | - | - | 0 | 177.3 \| 39.4 |
| Ring link 2,048 bits each way | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 | 71 \| 37 | +16,384 | 59 to 66 | +0.4 | 191.4 \| 40.5 |
| Ring link, one set of 1,792 wires for both ways | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 | 81 \| 43 | -59,264 | 59 to 37 | -1.3 | 191.5 \| 40.6 |
| Near link, words 896 bits | -0.0 \| -0.0 \| -0.0 | -3.4 \| -3.6 \| -3.5 | -6.6 \| -8.7 | 57 \| 133 | -14,336 | 59 to 54 | -0.7 | 191.0 \| 40.8 |
| Near link, words 2,048 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 | 48 \| 60 | +4,096 | 59 to 61 | +0.2 | 191.5 \| 40.6 |
| Near link, results 256 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | -1.5 \| -1.0 | 55 \| 68 | -4,096 | 59 to 58 | -0.2 | 191.5 \| 40.6 |
| Near link, results 1,024 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.5 \| +0.3 | 55 \| 68 | +8,192 | 59 to 63 | +0.4 | 191.5 \| 40.6 |
| Bridge with one UCIe module instead of two | -0.0 \| -0.0 \| -0.2 | -10.4 \| -10.2 \| -9.8 | -3.9 \| -1.9 | 84 \| 47 | - | 3 to 2 | -0.4 | 191.5 \| 41.2 |
| Bridge with four UCIe modules | +0.0 \| +0.0 \| +0.0 | +1.5 \| +1.4 \| +1.3 | +0.6 \| +0.3 | 32 \| 16 | - | 3 to 6 | +0.9 | 191.7 \| 40.5 |
| Chain of the activations 4 lanes (RTL of today) | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | -3.5 \| -1.4 | 20 \| 46 | -704 | - | 0 | 191.5 \| 40.6 |
| Chain of the activations 16 lanes | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 | 5 \| 12 | +1,408 | - | +0.1 | 191.5 \| 40.6 |
| Activations into the store 288 bits (RTL of today) | -0.0 \| -0.0 \| -0.1 | -3.7 \| -3.5 \| -3.4 | -2.9 \| -1.4 | 11 \| 25 | -288 | - | 0 | 191.7 \| 40.8 |
| Sums of the experts 128 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | -1.2 \| -0.2 | 64 \| 72 | -128 | - | 0 | 191.5 \| 40.6 |
| Sums of the experts 512 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 | 16 \| 18 | +256 | - | 0 | 191.5 \| 40.6 |
| Operands of an attention tile 256 bits | -0.0 \| -0.0 \| -2.7 | -5.0 \| -6.4 \| -7.4 | -2.2 \| -2.5 | 53 \| 60 | - | - | 0 | 191.0 \| 40.8 |
| Operands of an attention tile 1,024 bits | -0.0 \| +0.0 \| +0.1 | +1.8 \| +1.7 \| +1.6 | +0.9 \| +1.0 | 7 \| 7 | - | - | 0 | 190.3 \| 40.4 |
| Attention tile with 2 result ports (RTL of today) | -0.0 \| -0.0 \| -0.1 | -12.4 \| -12.0 \| -11.6 | -10.3 \| -6.4 | 53 \| 59 | - | - | -0.3 | 191.4 \| 41.1 |
| Attention tile with 4 result ports | +0.0 \| +0.0 \| +0.0 | -3.9 \| -3.8 \| -3.7 | -3.0 \| -1.8 | 32 \| 40 | - | - | -0.2 | 191.5 \| 40.8 |
| Attention tile with 8 result ports (plan) | +0.0 \| +0.0 \| +0.0 | +0.1 \| +0.1 \| +0.1 | -0.6 \| -0.5 | 16 \| 20 | - | - | 0 | 191.5 \| 40.5 |
| Strip words 1,024 bits, expert tiles half as fast | -31.0 \| -31.0 \| -30.4 | -16.9 \| -15.4 \| -14.8 | -21.7 \| -16.0 | 100 \| 99 | -2,048 | 30 to 15 | 0 | 179.4 \| 43.6 |
| Core-die bus and decoders 1,024 bits | -31.0 \| -31.0 \| -30.4 | -15.1 \| -12.6 \| -12.0 | -11.6 \| -13.1 | 100 \| 100 | - | - | 0 | 179.4 \| 41.8 |
| Core-die bus and decoders 4,096 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 | 38 \| 33 | - | - | 0 | 191.5 \| 40.6 |
| Read ports of a flash channel: 2 | -31.0 \| -31.0 \| -30.4 | -15.1 \| -12.6 \| -12.0 | -11.6 \| -13.1 | 100 \| 100 | - | - | 0 | 179.4 \| 41.8 |
| Flash link used at 219.4 GB/s | +12.2 \| +11.1 \| +9.0 | +3.4 \| +3.2 \| +3.0 | +2.5 \| +3.6 | 100 \| 82 | - | - | 0 | 184.6 \| 39.4 |
<!-- end of sweep -->

Several changes at once:

<!-- pairs -->
| Width | M4, tok/s: 8K \| 114K \| 294K, change in % | V4.1-Flash, change in % | Mean of all model files, 8K \| 114K | Use of this bus, busiest ms, M4 \| V4.1-Flash, % | Wires | Tracks at its narrowest place, % | mm² per die | J per step, M4 \| V4.1-Flash |
|---|---|---|---|---|---|---|---|---|
| Flash link at 219.4 GB/s, ring link 2,048 bits | +12.2 \| +11.1 \| +9.0 | +3.4 \| +3.2 \| +3.0 | +2.5 \| +3.6 | - | +16,384 | 59 to 66 | +0.4 | 184.6 \| 39.4 |
| Flash link at 219.4 GB/s, bridge with four modules, operands 1,024 bits | +12.3 \| +11.8 \| +9.2 | +6.7 \| +6.3 \| +6.1 | +4.2 \| +5.1 | - | - | 3 to 6 | +0.9 | 184.4 \| 39.2 |
| Memory plane 1,024 bits, near link words 896 bits | -0.1 \| -0.6 \| -1.6 | -9.3 \| -9.1 \| -8.8 | -12.4 \| -13.0 | - | -16,384 | 59 to 54; 39 to 25 | -8.6 | 190.5 \| 41.2 |
| Memory plane 1,024 bits, second plane 288 bits | -0.1 \| -1.0 \| -2.8 | -11.2 \| -10.9 \| -10.5 | -13.5 \| -12.4 | - | -2,624 | 39 to 21 | -10.0 | 189.0 \| 41.3 |
| Memory plane 4,096 bits, operands 1,024 bits | -0.0 \| +0.0 \| +0.1 | +1.8 \| +1.7 \| +1.6 | +0.9 \| +1.0 | - | +4,096 | 39 to 68 | +15.9 | 190.3 \| 40.5 |
| Bridge with four modules, results 1,024 bits into a port | +0.0 \| +0.0 \| +0.0 | +1.5 \| +1.4 \| +1.3 | +1.0 \| +0.6 | - | +8,192 | 3 to 6; 59 to 63 | +1.3 | 191.7 \| 40.5 |
| Results 256 bits into a port, sums 128 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | -2.7 \| -1.2 | - | -4,224 | 59 to 58 | -0.2 | 191.5 \| 40.6 |
| Widths of today's RTL: 2 result ports, chain 4 lanes, store 288 bits | -0.0 \| -0.0 \| -0.1 | -16.0 \| -15.5 \| -15.0 | -15.9 \| -8.8 | - | -992 | - | -0.4 | 191.7 \| 41.4 |
| Widths of today's RTL, flash link at 219.4 GB/s | +11.9 \| +10.6 \| +8.8 | -13.7 \| -13.3 \| -12.8 | -14.5 \| -6.0 | - | -992 | - | -0.4 | 184.9 \| 40.3 |
<!-- end of pairs -->

- Widths that are fixed by a standard were not changed: 64 lanes of a UCIe module, read ports of 512 bits, 256 data pins of an HBM port. Two read ports instead of four are
  allowed by the standard, but every port passes 64 GB/s.
- **Where the wires of the network can go is open.** The plan (`docs/design/soc.md`, section 16) counts them on M6 and M7 over the tiles, and so does the table. But the finished layouts of the
  tile's parts fill M1 to M7. On M8 and M9 the rule file of the kit wants 1 µm between long wires, so 5,512 of them do not fit. What is left are channels on M4 and M6 beside every
  row of tiles: 0.20 mm high with 2,048 bits (1.6 mm for the eight rows of a die), 0.13 mm with 1,024 bits, 0.18 mm with 2,048 bits and half the second plane.
- Four lanes for writes to the flash, the store of the down results, the copies and the registers do not appear in the step model. Half their width would double their use: writes
  to flash and down results stay below 20 % even then.

## For hours

At 85 °C a stack of 16 flash dies can be read with 0.60 TB/s, a fifth of its peak (`docs/heat.md`). The flash then holds everything up. Left: every expert comes from flash. Right: as many
experts as are best stay in spare HBM.

<!-- hours -->
| Width | M4, every expert from flash, tok/s: 8K \| 114K \| 294K, change in % | M4, experts in spare HBM | V4.1-Flash, every expert from flash | V4.1-Flash, experts in spare HBM |
|---|---|---|---|---|
| As planned | 835 \| 834 \| 833 | 940 \| 928 \| 897 | 3,719 \| 3,719 \| 3,719 | 12,825 \| 12,096 \| 11,623 |
| Memory plane 1,024 bits | -0.5 \| -0.5 \| -0.5 | -0.5 \| -0.5 \| -0.5 | -0.3 \| -0.3 \| -0.3 | -9.4 \| -8.9 \| -8.6 |
| Second plane 288 bits | -0.0 \| -0.0 \| -0.0 | -0.0 \| -0.0 \| -0.0 | +0.0 \| +0.0 \| +0.0 | -3.1 \| -2.8 \| -2.6 |
| Ring link 896 bits to HBM, 1,792 back | -0.0 \| +0.0 \| +0.0 | -0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 |
| Ring link 1,792 bits to HBM, 896 back | -0.0 \| -0.0 \| -0.0 | -0.0 \| +0.0 \| -0.0 | +0.0 \| +0.0 \| +0.0 | -23.1 \| -22.1 \| -21.4 |
| Near link, words 896 bits | -0.0 \| -0.0 \| -0.0 | -0.0 \| -0.0 \| -0.0 | +0.0 \| +0.0 \| +0.0 | -5.1 \| -4.8 \| -4.7 |
| Bridge with one UCIe module instead of two | -0.1 \| -0.1 \| -0.1 | -0.1 \| -0.1 \| -0.1 | +0.0 \| +0.0 \| +0.0 | -11.3 \| -10.8 \| -10.4 |
| Attention tile with 2 result ports (RTL of today) | -0.0 \| -0.0 \| -0.0 | -0.0 \| -0.0 \| -0.0 | +0.0 \| +0.0 \| +0.0 | -13.1 \| -12.4 \| -12.0 |
| Strip words 1,024 bits, expert tiles half as fast | -0.1 \| -0.1 \| -0.1 | -0.1 \| -0.1 \| -0.1 | +0.0 \| +0.0 \| +0.0 | -24.7 \| -23.6 \| -22.9 |
| Core-die bus and decoders 1,024 bits | -0.1 \| -0.1 \| -0.1 | -0.1 \| -0.1 \| -0.1 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 |
| Read ports of a flash channel: 2 | -0.1 \| -0.1 \| -0.1 | -0.1 \| -0.1 \| -0.1 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 |
<!-- end of hours -->

## Rates measured for this page

<!-- rates -->
**Base die**: one complete channel, 128 planes, a sense of 2 µs, reads of whole pages through four ports. The link model takes as much as the column says.

| Link takes, GB/s | Pages from all planes in turn, GB/s | Pages in runs, GB/s | The planes could give, GB/s |
|---|---|---|---|
| 192 | 192 | 192 | 262.1 |
| 219 | 219 | 219 | 262.1 |
| 256 | 256 | 250.8 | 262.1 |
| no limit | 256 | 249.6 | 262.1 |

**Attention tile** of 128 rows, a matrix product with 40 outputs, every sum compared: cycles for an output. The rows need a cycle for every 64 inputs.

| Result ports | 64 inputs | 256 inputs | 512 inputs | 1,024 inputs | 2,048 inputs | 4,096 inputs | 4,864 inputs | 7,168 inputs |
|---|---|---|---|---|---|---|---|---|
| rows alone | 1 | 4 | 8 | 16 | 32 | 64 | 76 | 112 |
| 2 | 75.21 | 75.21 | 75.21 | 75.21 | 75.21 | 75.21 | 76 | 112.59 |
| 8 | 17.74 | 17.74 | 17.74 | 17.74 | 32 | 64 | 76 | 112 |
<!-- end of rates -->

## Memory plane in a cycle model

Half a die of the plan: 8 x 4 attention tiles, 16 ports with 200 GB/s each, every tile reads blocks of 4 KiB as fast as it can. "Own blocks": every tile reads others. The words of a
fixed weight go to four or eight tiles at once.

<!-- network -->
| Width of the memory plane | Blocks ahead | What the tiles read | Tiles busy | Busiest link | Time for a block, ns | pJ per bit |
|---|---|---|---|---|---|---|
| 512 | 32 | own blocks | 23 % | 58 % | 6,221 | 0.26 |
| 512 | 32 | M4 attention | 38 % | 55 % | 5,767 | 0.25 |
| 512 | 32 | words for 4 tiles | 24 % | 55 % | 2,127 | 0.20 |
| 512 | 32 | words for 8 tiles | 43 % | 58 % | 1,048 | 0.12 |
| 1,024 | 32 | own blocks | 62 % | 70 % | 2,319 | 0.23 |
| 1,024 | 32 | M4 attention | 95 % | 69 % | 1,931 | 0.25 |
| 1,024 | 32 | words for 4 tiles | 69 % | 72 % | 621 | 0.18 |
| 1,024 | 32 | words for 8 tiles | 99 % | 66 % | 204 | 0.12 |
| 2,048 | 32 | own blocks | 99 % | 59 % | 221 | 0.25 |
| 2,048 | 32 | M4 attention | 99 % | 42 % | 185 | 0.29 |
| 2,048 | 32 | words for 4 tiles | 99 % | 55 % | 182 | 0.19 |
| 2,048 | 32 | words for 8 tiles | 99 % | 36 % | 177 | 0.12 |
| 4,096 | 32 | own blocks | 99 % | 30 % | 182 | 0.25 |
| 4,096 | 32 | M4 attention | 99 % | 21 % | 172 | 0.29 |
| 4,096 | 32 | words for 4 tiles | 99 % | 28 % | 174 | 0.20 |
| 4,096 | 32 | words for 8 tiles | 99 % | 18 % | 164 | 0.13 |
| 512 | 8 | own blocks | 21 % | 60 % | 1,770 | 0.25 |
| 512 | 8 | M4 attention | 41 % | 65 % | 1,623 | 0.23 |
| 512 | 8 | words for 4 tiles | 27 % | 60 % | 1,112 | 0.18 |
| 512 | 8 | words for 8 tiles | 47 % | 56 % | 587 | 0.10 |
| 1,024 | 8 | own blocks | 57 % | 69 % | 521 | 0.23 |
| 1,024 | 8 | M4 attention | 95 % | 68 % | 423 | 0.23 |
| 1,024 | 8 | words for 4 tiles | 61 % | 70 % | 381 | 0.19 |
| 1,024 | 8 | words for 8 tiles | 97 % | 57 % | 229 | 0.10 |
| 2,048 | 8 | own blocks | 98 % | 52 % | 190 | 0.22 |
| 2,048 | 8 | M4 attention | 97 % | 38 % | 188 | 0.26 |
| 2,048 | 8 | words for 4 tiles | 98 % | 50 % | 206 | 0.18 |
| 2,048 | 8 | words for 8 tiles | 98 % | 32 % | 179 | 0.11 |
| 4,096 | 8 | own blocks | 98 % | 26 % | 180 | 0.23 |
| 4,096 | 8 | M4 attention | 97 % | 19 % | 172 | 0.26 |
| 4,096 | 8 | words for 4 tiles | 98 % | 26 % | 171 | 0.18 |
| 4,096 | 8 | words for 8 tiles | 98 % | 16 % | 168 | 0.11 |
<!-- end of network -->

With 512 bits the tiles wait most of the time. With 1,024 bits and 32 blocks ahead, weights that go to eight tiles still run at full speed and the attention of M4 at 95 % of it, but
blocks of their own at 64 bytes per cycle only at 62 % and weights that go to four tiles at 69 %. The sweep uses the runs with 32 blocks ahead, as planned; the attention tile of today
asks for eight, which costs 2 % at 2,048 bits.

Could one direction be narrower than the other? The same half die as a steady flow: load of the busiest link along the columns \| along the rows, in per cent of what it carries.

<!-- flow -->
| What the tiles read | 2,048 bits along the columns, 2,048 along the rows | 2,048 bits along the columns, 1,024 along the rows | 1,024 bits along the columns, 2,048 along the rows |
|---|---|---|---|
| own blocks | 38 \| 50 | 38 \| 100 | 75 \| 50 |
| M4 attention | 21 \| 29 | 21 \| 57 | 43 \| 29 |
| words for 4 tiles | 12 \| 50 | 12 \| 100 | 25 \| 50 |
| words for 8 tiles | 6 \| 31 | 6 \| 62 | 12 \| 31 |
<!-- end of flow -->

No. The links along the rows spread the words over the tiles and are full with 1,024 bits; they are also the ones that cost height when they run in channels. The links along the columns have
reserve in this picture, but every port puts its whole rate into the first one: 200 GB/s, and 1,024 bits carry 128.

## Where these numbers stop being valid

- **Step model** (`model/step`): it counts rates, not single words. Waiting that comes from short bursts is in it only as a fixed latency. The share of HBM's time that attention gets while the ring
  fills was measured with 192 GB/s of ring writes (`model/step/hbm_share.json`).
- **Network** (`studies/soc_noc/noc.py`): one plane, half a die, no vector tiles, no results on their way back, ports filled evenly. A plane of 4,096 bits is the one of 2,048 bits with a clock
  twice as fast.
- **Attention tile**: the first row of the sweep has no limit for its result ports. The row with eight ports has the rate that was measured in RTL.
- **Single model files**: how a layer is cut is chosen with a simple estimate, so a wider bus can come out slower for one file. Differences below 3 % for a single file say nothing.
- **Replay**: the bytes of a record are spread evenly over its time. So means over less than a millisecond say nothing.
- **Lines of the network** (`plane_lines`, `second_line`): flows are spread evenly over ports and tiles. A step table that puts two busy tiles into one row fills a line faster.
- **Wires and areas** (`studies/soc_arch/wires.py`, `geo5.py`): formulas, calibrated on two routers and on RAM densities, with the places of the drawn floor plan. No layout with these widths exists.
  The first synthesis of a router with its links gives 0.115 mm² for each plane and node instead of 0.177, so the areas of the planes are up to a third too high.
- **Ring link, near link, network, bridge** have no measured rate of their own yet, unless the table above has one.

## How to repeat

```
python model/bus_widths.py            # everything except the cycle model of the network, a few minutes
python model/bus_widths.py --mesh     # with it
python model/bus_widths.py --check    # reads the widths from the RTL and the plan again, repeats the table and four rows of the sweep, under a minute
```

`--check` fails if a width in the RTL or in `docs/design/soc.md` no longer agrees with the table, if the step model gives other numbers, or if this page shows others than
`results/bus_widths.json`.
