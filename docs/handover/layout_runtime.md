# Runtime estimates for the 23 open layouts

Snapshot on 27 December 2026 at 05:42 UTC, with [30 of 53 accepted](https://github.com/happygrowth33-lgtm/Anthropic_concept_to_gds/blob/452b27f/docs/layout_state.md). The [sign-off record](../../flow/plan/judged.md) gives the latest decisions.

**Allow roughly two to five days to attempt the batch** on four shared cores with 16 GiB of memory. Jobs overlap. The last assemblies depend on their children passing. Repair work, reruns and waiting for changes to the RTL can extend that time.

The hours below are estimates for one attempt through the checks. For the first four blocks and the attention group, they start at the snapshot. For the other blocks, they start when the block can run. They exclude time waiting in the queue and further attempts. Each estimate assumes the current RTL and hard macros.

| Layout | Hours left in one attempt | Earlier CPU estimate, min | Main work |
|---|---:|---:|---|
| `router_unit` | 1–2.5 | 54 | Check the hold repair and repeat the proofs. |
| `ucie_adapter_wrap` | 1.5–4 | 68 | Finish detailed routing over the retry memory and check the layout. |
| `hbf_die_band1` | 3–8 | 67 | Finish detailed routing and check the long supply grid. |
| `npu_rd_lane` | 3–6 | 57 | Check the revised clock tree before routing. |
| `npu_link_host` | 3–6 | 80 | Check for opens, slow transitions and equivalence after routing. |
| `hbm_ctrl_ram` | 5–10 | 144 | Build from synthesis with 96 memories. |
| `hbf_die_band0` | 4–8 | 66 | Rebuild with stronger pin drivers. |
| `mac_tile_fp4_core` | 3–6 | 62 | Place the four v2 groups, then route. The reading test passed. |
| `npu_act_seg` | 3–7 | 81 | Route between 32 memory macros. |
| `hbf_dat` | 5–10 | 111 | Check the new memory spacing and routing. |
| `weight_stage_ctl` | 3–6 | 91 | Check the pin timing required by the middle core. |
| `hbf_rd_core_c3` | 7–14 | 187 | Route and verify about 158,000 cells with the accepted child macros. |
| `npu_hbm_end` | 2–5 | 31 | Check the routing space around the memory macros. |
| `npu_edge_a` | 3–7 | 52 | Route the wide buses between the memory macros. |
| `npu_edge_b` | 3–7 | 61 | Check routing space and hold timing. |
| `npu_mid_core` | 4–8 | 85 | Use the finished weight controller and check its handshakes. |
| `npu_spine` | 2–5 | 54 | Balance the clock using measured child delays. |
| `npu_flash_end` | 3–7 | 46 | Integrate the adapter, link host and read lanes. |
| `hbf_base_die_ch` | 5–12 | — | Integrate the base-die cores and check the ready paths. |
| `npu_strip` | 3–8 | — | Join the NPU blocks and check pin alignment and supplies. |
| `npu_channel` | 5–14 | — | Integrate the strip and its two ends. |
| `attn_group` | 4–9 | 84 | Route the eight rows with the accepted FP8 row core. |
| `attn_tile` | 3–8 | — | Join the groups to the two-port head and check the forwarded clocks, reset and supplies. |

## How to interpret the estimates

The [older model](waiting.md#2-what-the-rest-costs) estimates CPU minutes for routing through physical checks on the original host. Its 19 estimates sum to 1,481 CPU minutes. The four assemblies with a dash have no such baseline. Their ranges are planning allowances with higher uncertainty.

The hour ranges are engineering estimates based on the progress of the current runs, shared CPU time, likely congestion and the need to rebuild some blocks from synthesis. They include a reading test where needed. For example, the first router layout ran from 03:03 to 04:41 UTC before its independent checks. The first proof against RTL then took about 49 minutes including fault injections. The [adapter comparison](../../results/layout_runs/ucie_adapter_wrap_asap7_950_CNT_W32_cg_hard.read/read.json) took about 63 minutes while routing ran concurrently.

The HBF bands use the names `hbf_die_band1` for odd and `hbf_die_band0` for even. The attention tile keeps 128 rows and two result ports. No estimate counts as a pass.
