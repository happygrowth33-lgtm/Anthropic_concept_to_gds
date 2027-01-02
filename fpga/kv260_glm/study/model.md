> Study document of 2 January 2027, written by one engineer of the cloud session and kept as written.
> Later findings overturned parts of it: see [PLAN.md](../PLAN.md), section 5. `S` and `<work>` stand for work folders of that session; those files are not in the repository.

# GLM-5.3-Flash: what one token needs and what we can compute today

State: 2 January 2027. Repository = <work>/push_new (main), branch = origin/work/cpu-mesh-dma (9416324, "Work in progress, not tested").
Marks: [code] read in a file, [run] command run here, [calc] my calculation, [web] web source, [inference] not tested.
Own files: <work>/dbg/fpga/model/ (count.py, glm_expert.py, downloaded sources).

## 0. Answer

- No whole layer of GLM-5.3-Flash, and so no whole token, can run in today's circuits. 34 of 45 layers use linear attention (KDA), for which we have no circuit, no step-table record and no exact reference. The 11 full layers need 512-number keys and values; our attention tile does 256/192.
- What fits is the routed-expert part (FP4), 97 % of the weights. Its arithmetic exists, apart from the clamp at +-10 and the factor 2.5. It fits the real expert shape only with 8 or more flash channels, unless a parameter is changed.
- One token of one request reads 4.5-4.8 GB of chosen experts plus 8.3-9.1 GB that are the same every token: 13-14 GB. Our engine as it is reads ALL 288 experts per layer: 162-171 GB per token.
- Smallest honest test: one real expert layer, inputs recorded from the original model, chosen 8 experts read from storage, result compared with the original (section 6).

## 1. Layers and operations

Source: transformers v5.27.1, `models/glm5_next` (modeling, modular, configuration) [web: raw.githubusercontent.com/huggingface/transformers], and studies/soc_arch/models/glm-5.3-flash.toml expanded with modelfile.py [run]. Shapes agree. Matrices are inputs -> outputs.

45 layers: 0-2 linear + dense FFN; 31 linear + experts; 11 full attention + experts (index 3, 7, ... 43). Width 4,096.

| Part | Where | Operations for one token |
|---|---|---|
| Hyper connection | 2 per layer (before/after attention and FFN) | 4 streams of 4,096. RMS norm over 16,384 without gain; 16,384->24; + base[24], scale[3]; 4 sigmoids (collapse), 4 x 2*sigmoid (post), 4x4 softmax, then Sinkhorn: 1 column + 19 x (row + column) normalisations. New streams = post*y + comb^T*streams |
| Norm | before each sublayer | RMS norm with gain, eps 1e-5 |
| Linear attention (KDA) | 34 layers, 64 heads x 128 | q, k, v 4,096->8,192 each; causal conv of 4 over 24,576 channels, SiLU; forget gate 4,096->128->8,192, decay = exp(-5*sigmoid(..)); beta 4,096->64, sigmoid; L2 norm of q and k; state S (64 x 128 x 128): S*=decay, d = beta*(v - S^T k), S += k d^T, out = S^T q; gate 4,096->128->8,192, sigmoid; norm per head; o 8,192->4,096 |
| Full attention (MLA, no RoPE) | 11 layers, 64 heads | q_a 4,096->1,536, norm, q_b 1,536->16,384; kv_a 4,096->512, norm = stored entry; kv_b 512->32,768 (k 256 + v 256 per head), or equally 64 x (256->512), attention over shared 512-number entries, 64 x (512->256); softmax; o 16,384->4,096 |
| Index | the 11 full layers | q 1,536->4,096 (32 x 128), head weights 4,096->32, k 4,096->128 + LayerNorm, gate 4,096->128, one softmax-pooled key per 16 tokens; best 128 groups of 16. The unfinished tail (up to 15 tokens) always comes in too. With at most 128 complete groups (below 2,064 tokens) everything is chosen: **the index may be left out for short texts** |
| Router | 42 layers | 4,096->288, sigmoid, + bias for the choice only, top 8, gates / their sum, x 2.5 |
| Expert | 8 of 288, 42 layers | gate, up 4,096->2,048 each, down 2,048->4,096; down(SiLU(min(g,10)) * clamp(u,+-10)) |
| Shared expert | 42 layers | same shape and clamps, always, added with weight 1 (not 2.5) |
| Dense FFN | 3 layers | 4,096->2 x 12,288, 12,288->4,096, same clamps |
| Ends | once | embedding 154,880 x 4,096 copied to 4 streams; mean of the 4 streams, norm, head 4,096->154,880 |
| Draft head (MTP) | optional | 8,192->4,096, one full-attention layer with index and 288 experts, plain residual, head. Not needed for plain decoding. From llama.cpp source; transformers does not build it |

Differences between our toml and the real code: index compress gate (4,096->128) and its norm missing; always-chosen tail missing; lower bound -5 of the forget gate not stated; state counted with 2 bytes (original code keeps FP32); MTP has no hyper connection; vision part (not needed for text) missing.

## 2. Weights, traffic, state (count.py) [run, calc]

Parameters in billions: experts 304.41, shared experts 1.06, routers 0.05, linear attention 4.68, full attention 1.29, index 0.08, dense FFN 0.45, hyper 0.035, embedding 0.63, head 0.63 = **313.3 text; + MTP 7.43 = 320.8** (published 320/321 [web]). Products per token: 16.74 billion.

| | published FP8 (E4M3) | published NVFP4 (scale per 16) | our fp4_32 (scale per 32) |
|---|---|---|---|
| One expert | 25.17 MB | 14.16 MB | 13.37 MB |
| **Chosen experts, one token (42 x 8)** | 8.46 GB | 4.76 GB | 4.49 GB |
| Everything else, one token | 9.10 GB (8.29 GB if head, router etc. are FP8 too) | same | same |
| **Read for one token of one request** | **17.6 GB** | **13.9 GB** | **13.6 GB** |
| All routed experts (text) | 304.5 GB | 171.2 GB | 161.7 GB |
| Whole checkpoint, published | ~329 GB [web] | 198 GB [web] | not published |

The split "what is BF16, what is FP8" inside the 9.10 GB is my assumption (head, router, hyper, index, conv unquantised). The 9.1 GB are fixed per token. If the board has 4 GB memory (general knowledge, see hardware.md), they do not fit and must also come from storage every token.

State between tokens of one request:

| Text length | KDA state, 34 layers | conv | entries of full layers | index | total |
|---|---|---|---|---|---|
| 256 | 142.6 MB FP32 (71.3 MB BF16) | 5.0 MB | 1.4 MB FP8 | 0.1 MB | 151 MB (78) |
| 4,096 | same | same | 23.1 MB FP8 | 0.45 MB | 195 MB (100) |

The KDA state is read and written completely for every token: 285 MB of traffic in FP32.

## 3. Strict table: who can compute it today

"Yes" means the calculation exists, not that its time can be estimated.

| Operation | RTL today | mktable.py | soc_ref.py | Verdict |
|---|---|---|---|---|
| Embedding | vector tile rtl/soc/vec_*; program only on the branch | yes | yes | single stream only |
| Hyper connection, Sinkhorn | no program | no (mkchip.py plans its order only, l. 293-307) | no | **missing** |
| RMS norm with gain | norm_rope_q8 (eps, gain; buffer 1,024 beats of 8) | yes | yes | yes, output E4M3/FP4. Norm over 16,384 numbers is too long for one pass [calc] |
| q, k, v, o, low-rank matrices | attn_tile matrix mode: E4M3 x E4M3, up to 128 x 64 = 8,192 inputs, 8-128 rows | only the forms q/qa/qb, kv, o/oa/ob | tile_mat | arithmetic yes, after re-quantisation (our tile has one exponent per matrix; published FP8 has a scale per 128x128 block). 16,384 and 12,288 inputs need slices. Names and shapes of KDA are unknown to mktable |
| Conv + SiLU, L2 norm, KDA gates, exp | no | no | no | **missing** |
| KDA state | no (soc.md step 19, not built, number format not chosen) | no | no | **missing, 34 of 45 layers** |
| MLA attention 512/512 | attn_tile attention mode is fixed: key 256, value 192, units of 16 | fails: KeyError 'stored' | asserts the 256/192 form | **missing** (soc.md step 14). Detour: matrix mode for products, softmax on a CPU [inference] |
| Index scan | attn_tile/block_topk exist for M4's form (16 heads x 4 pooled keys); not GLM's weighted sum of ReLU over 32 heads | given lists only | given lists | **missing** (step 15); not needed below 2,064 tokens |
| Router matrix 4,096->288 | matrix mode | yes | yes | yes, E4M3 instead of the original FP32 |
| Top 8, gates | router_top4/vec_chooser: 384 experts, 4 choices per pass. 8 = two passes by sw/vec/choose.c, branch only, untested | yes | route() gives 8 | reference yes; RTL only with the untested program |
| Factor 2.5 | no | no | no | missing; can be folded into gates or exponent [inference] |
| **Routed expert, 4,096 x 2,048** | **rtl/engine + FP4 tiles: weights and activations FP4 (E2M1), weight scale per 16 or 32; at most 512 experts (128 per stack), 8 choices, inputs <= 8,192** | yes on "chip"; "demo" refuses | yes | **yes, without the clamp**, and only with >= 8 channels |
| Clamp at +-10 | no; eng_adapter_rec.sv:169 raises an error when a limit is set | writes 0 | no | **missing** (step 13). Wrong results where abs(sum) > 10 |
| Sum with gates | eng_reduce, exact FP32 | yes | yes | yes |
| Shared expert, dense FFN | matrices in matrix mode; SwiGLU on their results has no program | no | no | matrices yes, rest **missing** |
| Head 4,096->154,880 | matrix mode in slices | yes | yes | yes, E4M3 instead of BF16 |
| Sample | program, branch only | yes | yes | yes |
| MTP | - | no | no | missing, not needed |

Runs behind the table [run, in my copy]:
- `mktable.make("glm-5.3-flash", "demo" and "chip")`: KeyError 'stored' (l. 455). `soc_ref.random_data`: KeyError 'moe'. `mkchip.py glm-5.3-flash`: StopIteration (l. 101). **None of the three tools can process GLM.**
- mktable with the model demo_b changed to GLM's expert shape (4,096/2,048, 288 experts, 8 choices): "chip" OK, 73 entries; "demo" refuses: "the activations do not fit beside the tiles: 2 x 64 + 4 x 32 lines, there are 128".
- glm_expert.py, arithmetic functions of our exact reference at GLM's shape (288 experts, 8 chosen, FP4 activations, sum with gates), random weights, scale per 16 and per 32: runs, all 4,096 results finite, about 10 s per layer and token here. This is the software reference, not RTL.

Limits of the expert engine at this shape:
- **Channels:** eng_pkg.sv l. 20, GD_W = 4, allows 16 groups of a down matrix per channel. GLM needs 4,096/(32 x channels): 16 channels 8, 8 channels 16, 4 channels 32, 2 channels 64. So 8 or more channels unchanged; 4 need a larger GD_W; 2 also exceed the 6-bit field cfg_grps. Assertion in expert_engine.sv:188. [calc, not simulated]
- **It reads every expert.** The engine announces the pages of all experts of a layer and selects the work, not the reading. For one request a loader must put only the chosen 8 in front of it (renumbered 0-7), or selective reading must be built [inference]. 16 tokens with different choices would save little.
- One set of binary points per configuration for all experts.
- Evidence at the same shape: DeepSeek-V4-Flash has the same 4,096 x 2,048 (tb/m4.py:93). One channel, 2 rows, 32 experts, random weights passed (results/m4_ROWS2_HA_W17_MEM_LG21_open_v4flash.json, 131,072 results). That is the channel slice, not the whole engine, and **no test in our repository has used real weights of any model**.
- Tile control (tile_ctl, tile_att, tile_out), vector programs and the engine adapter's newest state stand only on the branch.

## 4. Step model on the planned package

`python model/whole_step.py glm-5.3-flash ctx=...` [run], 4 flash stacks + 8 HBM4, 128 requests, draft head with 3.6 tokens accepted per step:

| Case | tok/s package | tok/s per user | step ms | flash use | limit |
|---|---|---|---|---|---|
| 8,000 tokens | 13,401 | 104.7 | 34.39 | 0.428 | vector tiles |
| **32,000 (base)** | **13,391** | **104.6** | 34.41 | 0.428 | vector tiles |
| 114,400 | 13,349 | 104.3 | 34.52 | 0.427 | vector tiles |
| 294,000 | 13,200 | 103.1 | 34.91 | 0.422 | vector tiles |
| 32,000, two-port memory case (least=75.5) | 11,849 | 92.6 | 38.89 | 0.379 | attention tiles |
| 32,000, 60 % cooling (cool=0.60) | 6,003 | 46.9 | 76.76 | 0.192 | heat of the flash |
| 32,000, tr=3 planes=114 | 13,329 | 104.1 | 34.57 | 0.525 | vector tiles |
| 8,000, 1 request | 219 | 219 | 16.41 | 0.897 | flash |

- The base row equals results/whole_step.json (104.6).
- These times assume general attention, index scan and KDA state units that do not exist. They say nothing about a KV260.
- The one-request row moves 2.757 TB/s x 4 x 16.41 ms = 181 GB per step: it reads all experts, which confirms section 3.
- Older numbers of 16,2xx-16,473 tok/s in studies/soc_arch/table.txt come from an older model.
- results/open_models has no GLM row.

## 5. Assumptions of the model file

| Assumption | Web check |
|---|---|
| All shapes, layer pattern, 4 streams, Sinkhorn 20, 288/8, factor 2.5 | confirmed by transformers v5.27.1 defaults. The released config.json itself was not reachable |
| 2,048 tokens = 128 groups of 16 | confirmed (index_topk 2,048, kpool 16), but the tail of up to 15 tokens comes on top |
| 320 B total, 18 B active | confirmed: zai-org/GLM-5 README on GitHub; vLLM recipe (321B/18B). My count: 320.8 B / 17.4 B |
| FP8 release ~329 GB | supported: KTransformers tutorial "306 GiB" = 328.6 GB. Scales per 128x128 block: sglang source |
| **fp4_32 (scale per 32) for the experts** | **not found.** The published 4-bit build, RedHatAI/GLM-5.3-Flash-NVFP4, has a scale per 16 (compressed-tensors quant_scheme.py: group_size 16, E4M3 scale) plus one scale per tensor. Only routed experts are 4-bit (llm-compressor docs), 198 GB (vLLM PR). Our engine takes this form (cfg_s32 = 0) |
| 4-bit activations | real: same scheme, group 16, dynamic "local"; the per-tensor activation scale comes from calibration. They belong to the NVFP4 build, not the original model |
| 3.6 accepted tokens per step | **not confirmed.** Search extracts only: an LMSYS post reports ~7.37 on H200 for MTP (longer drafts); others are for the larger GLM-5.3 (2.8-5.5). Depends on draft length and task |
| MIT licence | third-party pages only |

Web pages marked as search extracts were not opened; huggingface.co is not reachable.

## 6. Smallest honest test on real weights

**One real expert layer (for example layer 3, the first with experts), 8 chosen experts, a few tokens.**

1. Get the input outside our circuits. The real input of layer 3's experts needs layers 0-2 completely plus attention and the routing of layer 3: about 1.0 B parameters, 1 GB in FP8 [calc]. This can be calculated by a small streaming program on a PC, or on the ARM cores (slow), without loading the other 99 %. Record: normalised input x, router result, chosen experts, gates, every expert's output, shared expert, sum. Later layers need a run of the full model.
2. From the NVFP4 files take only the needed tensors: 8 x 14.16 MB = 113 MB per token and layer. Put them into our page layout, fold the per-tensor scale and 2.5 into exponents and gates.
3. In the circuits: FP4 experts, SwiGLU, sum with gates, weights coming from the SSD.
4. Two comparisons: (a) bit for bit with our numpy reference fed with the same real weights, which proves the circuit; (b) error against the original model's output, which shows whether the number formats are good enough. Count abs(gate), abs(up) > 10; any hit explains a difference, because the clamp is missing.
5. Extensions in order: clamp; layer 3 with router and shared expert; all 42 expert layers with everything else on the CPU, which gives **real generated text**.

For a whole token the CPU would have to do: embedding, hyper connections, all norms, KDA (34 layers), full attention (11), router choice, shared expert and dense FFN (or their matrices in our FP8 tile after re-quantisation), head, sampling. The experts are 42 x 8 x 25.17 M = 8.46 B of 16.74 B products per token, so **about half of the arithmetic stays outside the expert engine**, although the experts hold 97 % of the weights [calc].

What such a test may claim: "our expert circuit calculates a real layer of GLM-5.3-Flash correctly with weights from a real SSD." Not: "GLM-5.3-Flash runs on our chip", nor any speed of the package.

## 7. Not checked

- No RTL simulation at 288 experts x 4,096 x 2,048 with the whole engine. The 8-channel limit is a calculation.
- No real weights were loaded; not known how often the clamp acts.
- config.json, tensor names/types and per-tensor scales in the released files; the model card; official licence.
- Board memory, fit, X31 speed: see the other reports in <work>/dbg/fpga/.
- soc.md, ref.md, round2.md, check_table.py, rules.py, table_time.py only in parts. Branch programs were read, not run.
- 5 GB (FP8) and 8 GB (NVFP4) between my estimate and the published file sizes are unexplained.
