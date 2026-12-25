> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Which models this chip runs, and how far it bends (study, 2026-12-25)

S = the scratch folder of the study (this file is in `$S/brief`), W = `$S/work_soc_models`. (M) measured or read in our RTL, (P) published, link in section 11 or under `[source]` of a model file, (C) calculated by scripts in `$W`, (A) assumed, (mem) from memory.
**Use** = share of the 12.288 TB/s of flash that a decode step really reads. **T** = time in which the experts of one layer pass at full rate. **Gap** = time before the experts of a layer can start.
**Planned** = the planned package, with every missing function present at its best possible cost. **P** = the proposal of section 6 with its real limits. 128 requests, or as many as HBM holds. Decoding only.

## 1. Answer
- No, the chip is not tied to one model where it matters most. Flash, FP4 tiles and the sum of the results fit all 34 models with experts that we could describe, once counters and two function tables are wider and a token may take two rows (C).
- Yes, everything around that stream is made for M4. The other 33 models lack 5 to 12 functions each, median 7 (C from RTL, `fit.json`). None lacks FP4 multipliers.
- Attention decides, not the experts. 15 models choose old tokens with an index: mean use at 114K tokens 0.83 planned, 0.84 on P. 19 models without an index: 0.33 and 0.41 (C, `tools/groups.py`).
- New models move towards this chip. Mean use on P by release date: 2025 0.38 (7 models), first half of 2026 0.61 (6), third quarter 0.62 (11), fourth quarter 0.73 (10) (C).
- 90 % use needs a gap up to 0.59 T, up to 0.18 bytes of HBM per expert byte (0.25 if the ring goes first), up to 35 tokens per expert and at least 0.2 GB per layer; together the limits are tighter (C, section 4). On P 7 of 34 models reach it at 114K tokens.
- P costs 21 mm2 per die = 2.5 %, of these M4 needs 4.5 itself (C from M and A). At 114K tokens it gives 7.8 % more tokens/s in sum than the planned chip with ideal extras, only because its ring goes first. With that rule the ideal chip would be 8.6 % ahead: the price of the real limits of P (C).
  Two models clearly lose, for lack of vector lanes and token rows: GLM-5.3-Flash 0.54 instead of 0.83, V4-Flash 0.63 instead of 0.78; dots3-note and Kimi-K3 lose 0.01 (C).
- The two cheapest gains are control, no area: the ring gets the first right to HBM (without it -15 %), and the firmware chooses the number of drafted tokens per model (+7 %) (C, 114K).
- One TOML file per model feeds performance model, RTL benches and firmware tables. `python try_model.py file.toml` tells in seconds what a new architecture would do on the chip.

## 2. Primitives: circuit today, what is missing, rates
Limits (M, RTL of 2026-12-25). Amounts (C, `primitives.json`): least..most of 35 models (M4 in brackets), first per token and layer, then per microsecond and die at 114K tokens with the most requests up to 128 that keep use at 0.9. MAC = one product and sum.

| Primitive | Circuit today and its limits | Missing | Per token and layer | Per us and die |
|---|---|---|---|---|
| Matrix products, fixed weights | FP8 tile: 128 rows x 64 products, E4M3, inputs in steps of 64 up to 8,192, longer ones chained | BF16 | 26.9M..856M (438M) MAC | 687K..124M (118M); the tiles give 625M |
| Shared expert, dense network | same, beside the stream | - | 4.92M..168M (110M) MAC | 163K..29.6M (27.9M) |
| Softmax attention | FP8 tile: one vector of 256 numbers per token, value = its last 192, blocks of 16 tokens, 2,048 tokens per job, whole 4 KiB | keys of 64 to 1,088 numbers, values of 64 to 1,024, 1 to 16 pairs per token, single tokens, two sources in one softmax, sink, bias | 25.2M..15.9G (117M) MAC | 3.17M..321M (31.6M) |
| Exponentials of the softmax | 32 per ns and tile = 2.88M | - | 39.3K..14.6M (262K) | 6.2K..841K (70.5K) |
| Index scan, 4-bit keys (5 models) | FP4 rows + `block_topk`: 16 heads x 128, maximum over blocks of 16 tokens, best 128 of 65,536 | 4 to 64 heads, 256 numbers, weighted sum, best 2,048, units of 1 to 128 tokens | 58.6M..234M (58.6M) MAC | 15.8M..90M (15.8M) |
| Index scan, 8-bit keys (10 models) | none | same, on FP8 tiles or as 4-bit keys | 14.6M..937M (0) MAC | 1.85M..161M (0) |
| Linear attention, a state per request (8 models) | none | update and read a matrix per head | 2.1M..8.39M (0) MAC | 165K..2.69M (0) |
| Routed experts | FP4 tile: E2M1 x E2M1, scale per 16 or 32, 32 tokens. Engine: 1,024 tokens, 8 choices, 512 experts, 128 per stack, 8,192 inputs | 8-bit activations (28 models ship so), 22 choices, 896 experts, 8-bit experts in some layers | 47.2M..537M (440M) MAC | 1.31M..160M (112M) |
| Function between gate and down | `swiglu_q4`: SiLU, 512K numbers | clamps, factor in the sigmoid, soft limits, squared ReLU, no gate | 6.14K..113K (20.5K) | 106..16.3K (5.19K) |
| Norm of each expert's result (Ergo, Muse-Spark) | none | one more factor per result, before the weighted sum | 32.8K..65.5K (0) | 2.24K..4.55K (0) |
| Expert inputs and results | chain of 64 FP4 numbers per cycle and stack; results BF16, sums FP32 | 8 bits need twice the bytes | 10.2K..164K (57.3K) | 360..52K (14.5K) |
| Router | `router_top4`: sigmoid + bias, normalised, exactly 4 choices | 1 to 32 choices, softmax, square root of softplus, scale | 128..896 (384) scores | 1.7..258 (97.2) |
| Norm | `norm_rope_q8`: RMSNorm, rotates 64 numbers, FP8, 8 per ns and block | - | 5.76K..50K (47.4K) | 153..23.2K (12.7K) |
| Rotation | same | all numbers of query and key | 1.66K..9.22K (8.26K) | 33.3..3.43K (2.22K) |
| Rounding to FP8 | same | other formats | 8.13K..185K (43.8K) | 131..46.8K (11.8K) |
| Residual mixing (14 models) | none | hyper-connections, residuals over blocks | 32.8K..344K (0) | 2.31K..230K (0) |
| Output gates; activations, convolutions | none | all | 3.07K..24.6K (0); 1.68K..52.1K (5.12K) | 198..5.26K (0); 14.8..28.7K (1.38K) |
| LM head; sampling | FP8 tile; none | BF16 head; largest logits | 402M..2.15G (1.43G) MAC; 121K..262K (200K) logits | 54.3K..12M (5.67M); 13.2..2.93K (791) |
| Draft by a small model (22 models) | FP8 tile | recurrent head | 913M..83.7G (2.77G) MAC per token | 1.07M..41.4M (11M) |
| Draft by one more layer with experts (13) | streams that layer again for every drafted token | - | 104M..4.22G (0) MAC per token | 180K..12.6M (0) |
| Table lookups (Engram, 2 models) | none | page reads by a controller | 16..48 (0) rows per token | 0.2..0.7 (0); V4.1: 0.05 % of the flash rate |
| Looped layers (GLM-5.4, Inkling-2-Mini) | none needed | two layer records point to the same pages, each with its own attention program | - | no new primitive |

Missing by number of models (of 34): other key and value sizes 33, other pieces than blocks of 16 32, other number of choices 29, 8-bit activations 28, other router score 25, several pairs of key and value 19, other index 14, other expert function 13,
residual schemes 11, output gates 10, HBM pieces below 4 KiB 9, linear attention 8, more than 8 choices 7, sink or bias 4, no gate 2, norm per expert 2, two expert formats in one model 2, tables 2, more than 512 experts 2, choices without weights 1 (C, `fit.py`).

## 3. The models
All (C); shapes (P) with their gaps named in the files. Parameter totals agree with the published ones within 3 % for 33 of 34; Mistral is 5 % above its rounded "1T"; M4's total is not published. Column 4: T in us. Column 5: use planned at 114K, then the most requests with 0.9.
Columns 6 to 8: P at three context lengths: requests, use, first limit, most requests with 0.9. Last column: accepted tokens per second and user, and in all, P at 114K. `FP8->FP4/32`: released in FP8, run as a 4-bit build. Llama-3.3-70B (dense) runs too: 11 requests, 1,636 tokens/s, but its flash stands still.

| Model | Experts/choices, in x width, format | Attention, number of layers | T | 114K plan | 8K P | 114K P | 294K P | tokens/s |
|---|---|---|---|---|---|---|---|---|
| DeepSeek-V4-Pro | 384/6, 7168x3072, FP4/32 | 32 shared 128h 512/512 last 128+1 of 128 pooled; 29 shared 128h 512/512 last 128+1024 chosen; index 64x128 FP4/32 | 1106 | 0.98, 205 | 128: 0.98 FP8, 158 | 128: 0.97 FP8, 148 | 128: 0.89 FP8, 125 | 52, 6,676 |
| MiniMax M4 | 384/4, 7168x5120, FP4/16 | 68 shared 128h 256/192 2048 chosen; index 16x128 FP4/16 | 1942 | 0.96, 274 | 128: 0.96 FP8, 274 | 128: 0.96 FP8, 274 | 128: 0.96 FP8, 228 | 32, 4,115 |
| Kimi-K3.1-Pro | 896/16, 3584x3072, FP4/32 | 69 linear (KDA); 24 MLA 96h 576/512 2048 chosen; index 32x128 FP8 | 1300 | 0.94, 100 | 128: 0.90 rows, 128 | 100: 0.97 FP8, 100 | 42: 0.99 FP8, 42 | 30, 2,965 |
| DeepSeek-V4.1-Flash | 384/6, 5120x2304, FP4/32 | 38 shared 64h 512/512 last 128+512 chosen; 2 shared 64h 512/512 last 128; index 32x128 FP4/32 | 590 | 0.93, 188 | 128: 0.95 FP8, 142 | 128: 0.94 FP8, 140 | 128: 0.90 FP8, 126 | 140, 17,855 |
| Mistral-Large-4 | 128/4, 6144x6144, FP4/32 | 72 MLA 64h 576/512 2048 chosen; index 32x128 FP8 | 628 | 0.91, 44 | 128: 0.92 rows, 148 | 44: 0.97 FP8, 44 | 17: 0.99 HBM, 17 | 61, 2,682 |
| GLM-5.4 | 256/8, 6144x2048, MXFP8->FP4/32 | 78 MLA 64h 576/512 2048 chosen; index 32x128 FP8 | 420 | 0.90, 45 | 128: 0.77 rows, 74 | 48: 0.95 HBM, 48 | 18: 0.97 HBM, 18 | 75, 3,619 |
| GLM-5.3 | 256/8, 6144x2048, FP8->FP4/32 | 78 MLA 64h 576/512 2048 chosen; index 32x128 FP8 | 420 | 0.87, 31 | 128: 0.76 rows, 72 | 48: 0.93 HBM, 48 | 18: 0.95 HBM, 18 | 96, 4,616 |
| DeepSeek-V3.2 | 256/8, 7168x2048, FP8->FP4/32 | 61 MLA 128h 576/512 2048 chosen; index 64x128 FP8 | 492 | 0.86, 26 | 128: 0.81 HBM, 107 | 53: 0.88 HBM, 47 | - | 73, 3,879 |
| GLM-5.3-Flash | 288/8, 4096x2048, FP8->FP4/32 | 34 linear (KDA); 11 MLA 64h 512/512 2048 chosen; index 32x128 FP8 | 313 | 0.83, 56 | 128: 0.54 vector, 54 | 128: 0.54 vector, 54 | 128: 0.53 vector, 53 | 131, 16,749 |
| DeepSeek-V4-Flash | 256/6, 4096x2048, FP4/32 | 23 shared 64h 512/512 last 128+1 of 128 pooled; 20 shared 64h 512/512 last 128+512 chosen; index 64x128 FP4/32 | 278 | 0.78, 85 | 128: 0.69 vector, 90 | 128: 0.63 rows, 79 | 128: 0.50 FP8, 47 | 189, 24,177 |
| Qwen3.8-2.4T-A95B | 512/10, 8192x2048, FP4/32 | 69 linear (GDN); 23 64h/4kv 256/256 all | 1114 | 0.78, 20 | 128: 0.97 HBM, 193 | 40: 0.86 HBM, 27 | - | 24, 965 |
| MiniMax-M3.1-Flash | 128/4, 6144x3072, FP4/16 | 60 64h/4kv 128/128 2176 chosen; index 4x128 FP4/16 | 333 | 0.77, 18 | 128: 0.67 HBM, 49 | 60: 0.79 HBM, 33 | 23: 0.89 HBM, 21 | 168, 10,100 |
| MiniMax-M3 | 128/4, 6144x3072, MXFP8->FP4/32 | 57 64h/4kv 128/128 2176 chosen; 3 64h/4kv 128/128 all; index 4x128 FP8 | 317 | 0.76, 8 | 128: 0.63 HBM, 42 | 34: 0.85 HBM, 25 | 13: 0.92 HBM, 13 | 151, 5,139 |
| Step-5-Preview | 352/8, 4096x1536, FP8->FP4/32 | 70 64h/4kv 192/192 last 512; 22 64h/4kv 192/192 4096 chosen; index 4x256 FP8 | 293 | 0.74, 25 | 128: 0.81 HBM, 68 | 59: 0.87 HBM, 46 | 23: 0.92 HBM, 23 | 97, 5,702 |
| Qwen3.8-Flash-Next | 512/10, 2560x640, FP8->FP4/32 | 36 linear (GDN); 12 24h/2kv 256/256 2048 chosen; index 4x128 FP8 | 131 | 0.62, 7 | 128: 0.72 HBM, 56 | 128: 0.70 HBM, 47 | - | 244, 31,236 |
| dots3-note | 256/8, 5120x1536, FP8->FP4/32 | 33 MLA 64h 1088/1024 last 512; 13 MLA 128h 576/512 2048 chosen; index 64x128 FP8 | 262 | 0.62, 21 | 128: 0.82 FP8, 101 | 128: 0.61 FP8, 39 | 102: 0.50 FP8, 18 | 144, 18,380 |
| Ergo | 256/8, 8192x4096, FP4/32 | 48 64h/8kv 128/128 last 512; 16 64h/8kv 128/128 all | 743 | 0.55, 14 | 128: 0.87 FP8, 109 | 67: 0.67 HBM, 18 | 26: 0.69 HBM, 7 | 53, 3,580 |
| MiMo-V2.6-Pro | 384/8, 6144x2048, FP4/32 | 60 128h/8kv 192/128 last 128; 10 128h/8kv 192/128 all | 631 | 0.51, 13 | 128: 0.79 FP8, 89 | 88: 0.57 FP8, 18 | 34: 0.61 FP8, 7 | 52, 4,539 |
| Muse-Spark-Open | 256/8, 4096x4096, FP4/32 | 46 128h/16kv 64/64 last 2048; 16 128h/16kv 64/64 all | 557 | 0.47, 11 | 128: 0.81 FP8, 78 | 67: 0.60 HBM, 13 | 26: 0.61 HBM, 5 | 66, 4,438 |
| Inkling-2-Small | 384/8, 4608x2304, FP4/16 | 40 48h/8kv 128/128 last 1024; 8 48h/8kv 128/128 all | 650 | 0.45, 18 | 128: 0.91 FP8, 137 | 128: 0.56 HBM, 21 | 56: 0.54 HBM, 9 | 80, 10,295 |
| Kimi-K3 | 896/16, 3584x3072, FP4/32 | 69 linear (KDA); 24 MLA 96h 576/512 all | 1300 | 0.42, 17 | 128: 0.86 rows, 123 | 120: 0.41 FP8, 19 | 50: 0.41 FP8, 7 | 12, 1,500 |
| Kimi-K2.7 | 384/8, 7168x2048, INT4/32->FP4/32 | 61 MLA 64h 576/512 all | 737 | 0.34, 16 | 128: 0.97 FP8, 153 | 66: 0.34 FP8, 16 | - | 23, 1,531 |
| Beam-1.0 | 256/8, 5120x2560, FP4/16 | 43 48h/8kv 128/128 last 512; 9 48h/8kv 128/128 all | 470 | 0.33, 12 | 128: 0.84 FP8, 89 | 128: 0.45 HBM, 14 | 50: 0.47 HBM, 5 | 76, 9,755 |
| Nemotron-3-Ultra | 512/22, 2048x5120, FP4/16 | 48 linear (Mamba-2); 12 64h/2kv 128/128 all | 502 | 0.32, 9 | 128: 0.59 FP8, 62 | 128: 0.43 FP8, 23 | 121: 0.31 FP8, 10 | 77, 9,800 |
| Llama-4-Maverick | 128/1, 5120x8192, BF16->FP4/32 | 36 40h/8kv 128/128 last 4096; 12 40h/8kv 128/128 all | 696 | 0.30, 6 | 128: 0.73 HBM, 54 | 85: 0.41 HBM, 9 | 35: 0.42 HBM, 3 | 88, 7,512 |
| GLM-4.7 | 160/8, 5120x1536, FP8->FP4/32 | 92 96h/8kv 128/128 all | 164 | 0.28, 0 | 128: 0.46 HBM, 14 | 12: 0.42 HBM, 1 | - | 83, 998 |
| Qwen3.5-397B-A17B | 512/10, 4096x1024, BF16->FP4/32 | 45 linear (GDN); 15 32h/2kv 256/256 all | 284 | 0.28, 3 | 128: 0.79 HBM, 91 | 128: 0.41 HBM, 8 | - | 98, 12,505 |
| Ling-3.0-flash | 512/8, 2560x768, FP4/32 | 35 linear (KDA); 7 MLA 32h 576/512 all | 131 | 0.26, 4 | 128: 0.74 vector, 78 | 128: 0.28 FP8, 7 | - | 148, 18,997 |
| Hy3 | 192/8, 4096x1536, FP8->FP4/32 | 80 64h/8kv 128/128 all | 160 | 0.25, 0 | 128: 0.48 HBM, 20 | 14: 0.39 HBM, 1 | - | 75, 1,053 |
| MiniMax-M2 | 256/8, 3072x1536, FP8->FP4/32 | 62 48h/8kv 128/128 all | 164 | 0.20, 1 | 128: 0.45 HBM, 22 | 19: 0.30 HBM, 1 | - | 107, 2,032 |
| Qwen3-235B-A22B | 128/8, 4096x1536, BF16->FP4/32 | 94 64h/4kv 128/128 all | 106 | 0.19, 1 | 128: 0.32 rows, 23 | 25: 0.30 HBM, 1 | - | 109, 2,728 |
| LongCat-Flash | 512/12, 6144x2048, FP8->FP4/32 | 28 MLA 64h 576/512 all | 841 | 0.12, 5 | 128: 0.48 FP8, 50 | 70: 0.12 FP8, 5 | - | 19, 1,315 |
| gpt-oss-120b | 128/4, 2880x2880, FP4/32 | 18 64h/8kv 64/64 last 128; 18 64h/8kv 64/64 all | 161 | 0.12, 4 | 128: 0.60 rows, 46 | 128: 0.19 HBM, 5 | - | 128, 16,359 |
| Inkling-2-Mini | 128/8, 2304x1152, FP4/16 | 20 24h/8kv 128/128 last 1024; 4 24h/8kv 128/128 all | 58 | 0.06, 0 | 128: 0.21 vector, 12 | 128: 0.09 HBM, 1 | 58: 0.09 HBM, 0 | 119, 15,258 |
| Future A | 2048/32, 3072x2048, FP4/32 | 96 MLA 64h 576/512 2048 chosen; index 32x128 FP4/32 | 1704 | 0.97, 35 | 128: 0.98 FP8, 224 | 35: 1.00 -, 35 | 13: 1.00 -, 13 | 24, 854 |
| Future C | 768/12, 6144x2048, FP4/32 | 60 linear (KDA) | 1262 | 0.97, 228 | 128: 0.98 FP8, 190 | 128: 0.98 FP8, 190 | 128: 0.98 FP8, 190 | 24, 3,022 |
| Future B | 512/8, 8192x5120, 2 bit | 80 MLA 128h 576/512 2048 chosen; index 32x128 FP4/32 | 1475 | 0.73, 0 | 128: 0.75 tile B, 0 | 81: 0.74 tile B, 0 | 31: 0.73 tile B, 0 | 25, 2,040 |

## 4. The region with 90 % of the flash bandwidth (`robust.py`, map of 1,344 points in `robust.json`)
Each limit alone, the others at zero, planned package (C):

| Limit | 90 % up to | Set by |
|---|---|---|
| gap before a layer | 0.594 T | ring of half a layer; tile B catches up at 256 GB/s per channel |
| HBM bytes of attention per expert byte | 0.183; 0.246 if the ring goes first | HBM 12.8 TB/s read (M with the controller RTL) |
| tokens per expert (requests x tokens per step x choices / experts) | 34.7; 31.3 with a gap of 0.25 T; two rows per token 18.2 and 15.7; both tiles joined 63.8 and 55.8 | 32 token rows; more tokens need the weights a second time |
| experts of a layer | at least 0.20 GB | fixed 10 us per layer (A) |

Law: gap / T = 0.00983 x tokens per expert x r / b. r = blocking products (attention, index and fixed weights on FP8 tiles) per routed product, b = bytes per weight. So r x tokens per expert may be 32 with FP4 per 32, 34 with FP4 per 16, 60 with 8-bit weights, 11 with 2 bits (C).
Largest r with 90 %, layer of 7 GB, no HBM traffic of attention (C). Up to an HBM ratio of 0.15 only the column of 32 tokens empties, the rest stays. At 0.20 nothing is left with the planned rule; if the ring goes first, FP4 and 8 bits keep their values up to 24 tokens per expert, 2 bits none. At 0.30 nothing is left. A layer of 1.5 GB allows 11 % less (2 bits 17 %).

| Expert weights | 4 tokens per expert | 8 | 12 | 16 | 24 | 32 | 48 |
|---|---|---|---|---|---|---|---|
| FP4, scale per 32 | 8.0 | 4.0 | 2.7 | 2.0 | 1.3 | 0.35 | none |
| FP4, scale per 16 | 8.5 | 4.2 | 2.8 | 2.1 | 1.3 | 0.37 | none |
| 8 bits | 15.1 | 7.5 | 5.0 | 3.8 | 2.4 | 0.66 | none |
| 2 bits, both tiles on the stream | 2.8 | 1.4 | 0.9 | 0.7 | 0.4 | none | none |

What breaks first just outside (672 points per rule): FP8 rate 284, tile B 59, HBM 21, token rows 3; 305 points have no room at all. Ring first: 349, 40, 27, 5; 251 (C).
The real models sit elsewhere: at 114K HBM is the first limit for 26 of 34 (planned), for 20 on P; FP8 for 5 and 12 (C). Reason: without an index a step reads all keys and values. 20 of 34 cannot even keep 128 requests of 114K tokens in 288 GB (C).

## 5. What each element is worth
Speed of P if one thing changes, geometric mean over the models that reach the context length (34, 34, 34, 22) (C, `tools/value.py`, `depth.py`, `loading.py`, `mix_bf16.py`):

| Change | 8K | 32K | 114K | 294K |
|---|---|---|---|---|
| ring without the first right to HBM | -7.4 % | -12.0 | -15.1 | -11.5 |
| one list of keys per attention tile, as today (eight lists) | -4.0 (+0.4) | -6.6 (+0.7) | -9.0 (+1.0) | -8.2 (+1.2) |
| expert tiles never joined | -16.1 | -12.8 | -3.7 | -3.0 |
| rows with real 8-bit operands instead of two rows per token (about +8.5 mm2 per die, A) | +6.1 | +4.9 | +1.5 | +1.4 |
| published 4-bit build wherever there is one (20 of the 28 with 8-bit activations) | +2.5 | +1.8 | -1.0 | -0.9 |
| attention reads whole 4 KiB from HBM, as today (512 bytes) | -2.6 (-2.0) | -4.5 (-1.6) | -3.3 (-1.2) | -1.7 (-0.3) |
| index units only for M4 (100 units instead of 33) | -0.3 (0) | -0.3 (+1.0) | -0.4 (+0.3) | -0.5 (+0.3) |
| 256 vector lanes per die instead of 512 (1,024) | -8.8 (+3.5) | -7.9 (+2.8) | -6.1 (+1.8) | -4.3 (+1.5) |
| residual mixing in BF16, 512 lanes (384; 256) | +2.5 (+0.5; -3.4) | +2.0 (+0.4; -2.9) | +1.2 (+0.2; -1.9) | +0.8 (+0.1; -1.2) |
| BF16 numbers kept exact | -13.8 | -16.1 | -16.2 | -11.9 |
| best number of drafted tokens, 1 to 8 | +5.3 | | +6.9 | |
| activations of a layer loaded after its last token over 36 bytes per cycle as today (64) | -9.9 (-5.2) | | -3.8 (-2.1) | |
| mesh of the network study, 64 bytes per tile and cycle | -0.2 | | -0.7 | |
| FP8 rate x 2, +115 mm2 per die | +6.0 | +9.2 | +10.0 | +9.0 |
| HBM4E: rate x 1.5, 384 GB | +6.2 | +9.9 | +21.8 | +24.9 |
| keys and values in 4 bits | +3.1 | +7.9 | +24.4 | +32.5 |
| HBM4E and FP8 rate x 2 (models with 0.9: 20, 9, 11 and 10; P: 8, 3, 7 and 7) | +15.4 | +23.4 | +38.6 | +38.9 |

Softmax and linear-attention states on the vector unit instead of the tiles: a third of the speed is left (sum over all models -67 %, 8 steps per score A). Ring of a whole layer: -0.2 %. Second tile on the stream: 0 for today's models.

## 6. The split
**Fixed**: flash read core, error correction, ring, FP4 rows (E2M1), FP8 multipliers (E4M3), adders, sums of the experts, HBM controller. Rates here are 1e8 products per us and die; no processor comes near.
**Configurable** (constants and tables out of the model file):
1. *Expert engine*. Tokens 1,024 -> 2,048 (`TOK_W` 11), choices 8 -> 32 (`K_W` 5), experts 512 -> 2,048 (`G_W` 11), per stack 128 -> 512 (`E_W` 9), inputs 8,192 -> 16,384 (`LN_W` 8). Lists 491 Kbit = 0.02 mm2 per stack (C). M4 itself needs more than 1,024 as soon as more than 128 requests run.
   Function = F(gate) x G(up), two tables of 98 pieces, error below -43 dB for all functions seen (C). Gate can be off. Choices without weights. A factor 1/rms per result for Ergo and Muse-Spark. Two sets of constants: Inkling-2 mixes 4-bit and 8-bit layers.
2. *Joined tiles*. Both tiles of a channel take the same weights and act as 64 rows at 256 GB/s. One multiplexer per channel, chosen per layer. The ring must stop at a quarter of a layer then: with half a layer use falls from 0.91 to 0.65 at a gap of 0.35 T (C, own time steps).
3. *FP8 tile, general attention mode*. An entry has 1 to 17 beats of 64 key numbers and 64 to 1,024 value numbers, shared or apart. Buffer places turn with the token number. Two base addresses: window and chosen tokens in one softmax (V4, V4.1, GLM-5.4). Four chains of 32 rows, each with its own buffer and list:
   grouped heads fill 0.19 to 0.75 of the rows with one list, 0.56 to 1.0 with four. Score 45 -> 47 bits, sums 47 -> 56, denominator 29 -> 38 for 1M tokens. Eight dividers instead of four. Start value of the sum (sink), a bias per score, a mask bit per token. States of linear attention as matrix products. +50,879 um2 = 4.0 % of a tile, 4.6 mm2 per die (C: buffers, sequencers, dividers; the wider counters are not in it).
4. *HBM port of attention*. Every pseudo-channel alone, bursts of 32 bytes. A chosen token has 288 bytes (V4.1) or 576 (V3.2, V4, GLM-5, Mistral, K3.1, dots3-note); today's port reads 4,096 for it, lockstep of eight channels costs the time of 1,800 (C). Set the existing `k_share` to 0: the ring goes first.
5. *Index units*. The 33 units that M4 needs (17 per die, 0.27 mm2 each, C) with 4 to 64 heads, maximum or weighted sum, best 2,048, units of 1 to 128 tokens. Not more units: 100 bring 0.3 %. Whether 8-bit keys may become 4-bit keys is a question of quality, not answered here; the way over the FP8 tiles stays.
6. *Norm, rotation, rounding*: 18 `norm_rope_q8` per die, one per five attention tiles, 0.3 mm2 (C). They save 153 lanes for M4 and 175 for GLM-5.3-Flash.
7. *Activation port*: fill the store while later tokens are still in attention, start an expert when its own tokens are there. Then 64 bytes per cycle are enough: no model needs that port for more than 44 % of a layer (C). Today V4.1 waits 16 % of a layer (8-bit activations) and falls from 0.94 to 0.86, M4 only 4 % (C).
**Programmable**: vector unit of 32 clusters per die = 512 FP32 lanes, 11.8 mm2 (C from the processor study, which proposes 16). Let it mix residual streams in BF16, two numbers per lane: then 24 clusters are as fast as P and 16 lose 1 to 3 %; 32 leave room for what nobody has thought of yet. Lanes needed in the gap with FP32, without item 6: M4 36, V4-Pro 368, K3.1 387, V4-Flash 395, V4.1 535, GLM-5.3-Flash 694 (C, steps per number A).
It does router scores, gates, residual mixing, convolutions, activations of dense layers, sampling, recurrent draft heads and messages between loop passes. Controllers do the order of layers, loops, draft length and requests.

## 7. Number formats
| Numbers | How | Result |
|---|---|---|
| experts FP4, scale per 16 or 32 | both today | keep; 30 of 34 models are released or built so (P). For K2.7, dots3-note, Maverick and LongCat such a build is assumed (A) |
| experts INT4 (K2.7) | 5 and 7 do not exist in E2M1 | run the FP4 build |
| experts in 8 bits | two 4-bit digits that meet the same activation, each with its scale: no new circuit, half the speed | only for single layers (last 8 of Inkling-2-Small) |
| experts in 2 or 3 bits | small decode table to E2M1 at the tile input; tile B must sit on the live stream too | tile A alone 0.71, both 0.98 (C). Later |
| activations of experts | FP4 today; 8 bits as two 4-bit digits in two rows and one adder on the way out: 41 dB, FP8 itself 31.5, INT8 44 to 47, one FP4 20.5 (C, `tools/digits.py`) | six models train or ship with FP4 activations (P); the other 28 need the two rows or one of the 4-bit builds that exist for 20 of them (P); such a build costs quality (not checked) |
| keys and values | FP8; 4 bits with a scale per 16 | V4.1 and M3.1-Flash keep them so (P); others: quality open |
| BF16 (router, LM head, attention of common engines) | round to FP8; exact way: two 4-bit halves of the significand, 2 or 4 passes, error of a product of 4,096 numbers 1.0e-4 to 8.2e-4, BF16 itself 1.4e-4 to 5.9e-4, FP8 1.8e-3 to 1.2e-2 (C) | exact mode for checks, -16 % if always used |

## 8. The description file
`$W/format.toml` explains every field; 35 files in `$W/models/`, 3 invented ones in `$W/models/future/`. Parts: `model` (sizes, layer order as text like `dense*3 (own reuse*3)*18`, `loop`), `formats`, `moe`, `residual`, one table per layer type (`attention`, `index`, `ffn`, `moe` if the layer differs),
`kv`, `table`, `draft` with accepted tokens per draft length, `firmware` (epsilon, rotation base, tensor names), `published`, `source` with what is assumed. A layer that no short name describes lists its primitives: `matrix`, `attend`, `scan`, `state`, `vec`. So a new idea needs a new file, no new code.
From it follow the 64-byte layer records, operator lists and the 332 bits of engine constants of the processor study. Not in the file: binary points of every matrix, they come from the weight converter.

## 9. Where models go
Published trends: hybrid attention in 17 of 27 models of 2026 (arXiv 2609.39661); of our 34, 15 have an index, 8 linear layers, 14 windows, 6 only full attention (C). Full attention gives way: Kimi-K3 (July) read all tokens in 24 layers, K3.1-Pro (November) chooses 2,048: use on P 0.41 -> 0.97. MiniMax-M3 (June) -> M3.1-Flash (October):
index in every layer, 4-bit activations in training. Loops: GLM-5.4 runs 28 of 78 layers twice, Inkling-2-Mini 12 of 24 three times. Tables in memory: V4.1, Qwen3.8-Flash-Next, Hy4.1.

| Invented model | Why plausible (P) | Shape (A) | Use on P, 8K / 114K / 294K | Finding |
|---|---|---|---|---|
| A, many small experts | Kimi-K3: 896 experts, 16 choices, inputs of 3,584; Nemotron 3 Ultra: 22 choices, 2,048 | 2,048 experts, 32 choices, 3,072 x 2,048, 96 layers, index | 0.98 / 1.00 / 1.00 | fills 2,010 of 2,199 GB of flash |
| B, 2-bit experts | 2612.29160 runs V4.1-Flash and GLM-5.3-Flash at 2 bits, 2610.36564 mixes 2, 3 and 4 bits | 512 experts, 8 choices, 8,192 x 5,120, 80 layers, index | 0.75 / 0.74 / 0.73 | needs tile B on the stream: 0.98 |
| C, linear and looped | 17 of 27 models mix linear and full; two loop | 60 layers, 36 of them three times, 768 experts, 12 choices | 0.98 / 0.98 / 0.98 | needs the states on the FP8 tiles |

Bad for the chip: full attention over long contexts (LongCat 0.12, gpt-oss 0.19), models that fit into HBM (Inkling-2-Mini 0.09), dense models.

## 10. Fit with the two other studies
- Processors: same plan of one table for three users. New wishes: a second set of engine constants, two layer records on one page range, draft length in the step record, 24 to 32 clusters instead of 16.
- Network: four key lists can ask for 256 bytes per cycle, the mesh brings 64. It costs 0.7 % (C), because these models wait for HBM anyway: 180 tiles x 64 GB/s = 11.5 TB/s against 12.8.

## 11. Simplifications, open points, sources
- Against `package_model.py`: closed formulas instead of time steps (90 points, largest difference 0.019, mean 0.0025); M4 step 129.4 against 129.0 ms, V4.1 25.3 against 25.5 (C). Added: Poisson spread of tokens over experts, dense and linear layers, MTP drafts, HBM piece size, memory limit. The rule "ring first" and joined tiles were compared with own time steps only (0.001 and 0).
- No RTL exists for any change here. In RTL (M): one channel, nine shapes, 192 GB/s with tokens 23.5 % late. Not in RTL: token rows, ring first in the system, small HBM reads, joined tiles, early start of experts.
- Not known: quality with 4-bit activations, 4-bit keys and values, FP8 instead of BF16 attention for models not trained so; real clustering of chosen tokens and of experts; HBM timing (from simulators, not data sheets); accepted tokens where nothing is published (median of 15 curves: 3.0 at 3 drafted, 3.6 at 5).
- Assumed: 2.5 PFLOPS of FP8 reached, 10 us per layer, steps per number in the vector unit, RAM 0.043 um2 per bit, sizes of MiMo-V2.6-Pro (fit to both published totals). Not in the numbers of P: loading of the activations and the mesh (own rows in section 5). Prompt processing is not modelled.
- Without a file: A.X-K1, MiMo-V2-Flash, Solar-Open, K-EXAONE (same parts, smaller); Hy4, Ling-3.1-flash, ERNIE-5.5-Flash, Mistral 5 Flash, K2-Horizon, Trinity-Large, Laguna-M.1 (sizes not complete on disk).
- Run, in `$W`: `nice -n 10 ../eda/bin/python robust.py` (45 s of processor time; `--check`), `primitives.py`, `fit.py`, `check_models.py`, `try_model.py FILE`, `tools/*.py`.
- Links: vLLM recipes github.com/vllm-project/vllm; accepted tokens github.com/SemiAnalysisAI/InferenceX; M4 arXiv 2612.11484; V4 2606.19348; V4.1 2609.19969; K3 2607.24653; Nemotron 3 2606.15007; shared index 2608.07009. HBM4E 14 to 16 Gb/s, 48 GB: wccftech.com/sk-hynix-samples-hbm4e-memory-48-gb-capacity-16-gbps-speeds
  (search result; the maker's page news.samsung.com is outside the allowed network of this session).
