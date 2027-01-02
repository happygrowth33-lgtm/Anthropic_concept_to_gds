# What is right: the expert block of one GLM-5.3-Flash layer

State of 2 January 2027. **Nothing here has seen a real weight or a real recording.** The original model, its checkpoint files and torch are not
reachable from the machine on which this was written. What was run: the tests, and a measurement with made-up weights at the true sizes.

| File | What it does |
|---|---|
| [glm_moe_ref.py](glm_moe_ref.py) | Part A: the block as the original defines it, float64. Part B: the routed experts as our circuits compute them, bit for bit. Reader for checkpoint files. Comparison |
| [record_layer.py](record_layer.py) | For the owner's machine: runs the original up to one layer and stores what its expert block gets and gives. Not run so far |
| [measure.py](measure.py), [measure.json](measure.json) | What each difference between B and A costs, with made-up weights |
| [measure_exp_o.py](measure_exp_o.py) | What a fixed binary point costs when the sums are small, and how a single misread expert shows |
| [synthetic.py](synthetic.py) | The made-up weights and inputs, writers of the two published formats |
| [test_ref.py](test_ref.py) | `python3 test_ref.py`: all tests, about a minute, exit code 1 when one fails |

Needs Python 3.11, numpy and a checkout of this repository (B calls `tools/soc/soc_ref.py`, which loads `tb/m4.py`, `tb/vec/ref.py`, `tb/engine/ref_engine.py`).
The checkout must hold `studies/` beside `tools/`, `tb/` and `rtl/`; without it `soc_ref.py` stops with FileNotFoundError.

## 1. What the original does

Source: transformers v5.27.1 on GitHub, `src/transformers/models/glm5_next/modeling_glm5_next.py` (sha256 `802ec4f1...`) and
`configuration_glm5_next.py` (`29d68198...`). The numbers are lines of the modeling file, with `c` of the configuration. The configuration's defaults are
used; the released `config.json` could not be read. Lines 66-335 are the same text on transformers' main branch, one line lower.

One layer, one token, second half of the layer. `S` are the four residual streams, 4 x 4,096.

| Step | Calculation | Line |
|---|---|---|
| 1 mixing weights | v = F . rmsnorm(all 16,384 numbers of S), without gain, eps 1e-5; F is 24 x 16,384. v splits into pre (4), post (4), comb (4 x 4) | 298-308 |
| 2 | pre = sigmoid(v s0 + b) + 1e-6; post = 2 sigmoid(v s1 + b); comb = softmax over its last axis (v s2 + b) + 1e-6 | 311-313 |
| 3 Sinkhorn | comb / (column sums + 1e-6), then 19 times rows, then columns | 317-320 |
| 4 collapse | c = sum over the 4 streams of pre_i S_i | 323 |
| 5 norm | **x = gain * c / sqrt(mean(c^2) + 1e-5)**. x is the input of the block, for router, routed and shared experts alike | 1353, 76-81 |
| 6 router | logit = W_r x (288 x 4,096, in FP32); score = sigmoid(logit) | 166-167 |
| 7 choice | the 8 largest of score + bias. The step with groups of experts (169-182) changes nothing with n_group = 1 (c113). The order of the 8 is not defined (`sorted=False`) | 168-183 |
| 8 weights | w = score / (sum of the 8 scores + 1e-20), **without the bias, then times 2.5** (c107) | 184-188 |
| 9 routed expert | g = G x, u = U x (each 2,048 x 4,096, no bias); **g = min(g, 10), u = clamp(u, -10, 10)**; a = SiLU(g) * u; y_e = D a (4,096 x 2,048) | 135-137, 143-148 |
| 10 sum | r = sum over the 8 of w_e y_e | 138-139 |
| 11 shared expert | h = the same form as 9 with its own matrices, width 2,048 x 1 | 99-105, 202-204 |
| 12 output | **y = r + h**: 2.5 acts on r only | 212 |
| 13 expand | S' = post_i y + sum_k comb_ki S_k (transposed comb) | 1355-1357 |

- The gate is limited **only from above**. "A limit at +-10" in other texts of this repository is right for `up` alone. The lower side makes no visible difference: SiLU(-10) = -0.00045.
- The weights of router, bias and the small numbers of the hyper connection stay in FP32 (1383-1393), the rest runs in the type of the checkpoint. In BF16 the
  result therefore depends on rounding, and on which of three ways of running the experts transformers picks (108; `integrations/moe.py`: the loop adds in
  BF16, the two others in FP32). So "bit for bit like the original" is not defined; part A is the exact calculation.
- In the checkpoint every expert has its own `gate_proj`, `up_proj`, `down_proj`; transformers joins them, gate first (`conversion_mapping.py` 864-876).

**Published number formats** (source: github.com/vllm-project/compressed-tensors, commit c5128863; not seen in the real files)
- FP8: E4M3 code x one FP32 scale per 128 x 128 block. The scale is called `weight_scale_inv` and is not inverted (`fp8.py`, `fp8block_dequantizer.py`).
- NVFP4: E2M1 codes, low half of a byte first, **the same code table as ours**; one E4M3 scale per 16 along the inputs; weight = code x scale / `weight_global_scale`.
  The global scale is 448 x 6 / largest weight, so it is **no power of two**. llm-compressor gives gate and up of an expert the same one (`fused_mappings.py`).

### Differences from the first study (model.md)

Shapes, order of the steps, 2.5 on the routed part only, 1 + 19 normalisations: confirmed. Different or missing there:

1. The 1e-6 in pre, comb and every Sinkhorn division, and the 1e-20 in the router, are not mentioned.
2. "Fold the per-tensor scale into exponents and gates" works for the down matrix only. The global scale of gate and up stands in front of SiLU and the limit
   and is no power of two; it must go into the scales per 16 and costs rounding (table in section 3), or our own 4-bit codes are made from the FP8 build.
3. The factor 2.5 is not missing for a test in which software writes the choices: an engine gate is any BF16 number (`eng_reduce.sv`; `tb/engine/test_out.py` line 66 tries
   all exponents). It is missing only when our own router circuit makes the gates.
4. `mktable.make("glm-5.3-flash", ..)` stops earlier than said: KeyError 'requests', `mktable.py` line 132. With a [run] section added it stops at line 455 as said.

## 2. What our circuits do with each step

| Step | Today's circuits | In part B |
|---|---|---|
| 1-4 mixing, Sinkhorn, collapse | **not done** | software part: `hyper()` of A |
| 5 norm | done differently: BF16 in, 1/sqrt from a table, FP16 gain; E4M3 and 4-bit numbers out. Our number stands for sqrt(4096) x gain / sqrt(sum) | `our_norm()`. For the first test x is recorded and software makes the 4-bit numbers, `to_fp4()` |
| x for the experts | 4 bits: E2M1 with an E4M3 scale per 16; the original multiplies BF16 | `to_fp4()`, rule of `fp4_quant.sv` |
| 6 router matrix | done differently: E4M3 x E4M3 in an attention tile, logits in BF16 | `our_router()` |
| 7 choice | done; 4 per pass, so 8 need two passes of `router_top4` by a program that exists on a branch only and is untested. Of equal ones the lower number | `our_router()`; first test: recorded choice |
| 8 weights | sum to 1, BF16. **The factor 2.5 is missing** | `gate_words()`: software writes w x 2.5 in BF16 |
| 9 matrices | G x, U x, D a done with 4-bit weights, **sums exact** (58 bits, `pe_row_fp4.sv`) | `M4.matmul64` |
| 9 rounding of g, u | to BF16, nearest, ties to even (`vec_fix2f`, in `swiglu_lane.sv`) | `VEC.swiglu` |
| 9 limit | **not done** | `ours(limit=None)` is today; `ours(limit=10.0)` is what a repaired circuit must deliver. 10 is a BF16 number and rounding is monotone, so before or after the rounding gives the same bits |
| 9 SiLU | table, BF16 (`vec_silu.sv`) | `VEC.swiglu` |
| 9 product a | exact product, then **4 bits** with a scale per 16 (`fp4_quant.sv`). Too large numbers stop at 448 x 6 | `VEC.swiglu` |
| 9 y_e | rounded to BF16 (`eng_out.sv`) | `VEC.from_fixed` |
| 10 sum | products exact, every sum rounded to FP32, in the order of the slots (`eng_reduce.sv`). Over several stacks the partial sums are added later by others: then the bits differ | `ENG.reduce` |
| 11, 12 shared expert | **not done** by the engine | software part: recorded h is added |
| 13 expand | **not done** | software part: `expand()` of A |

Three binary points (`cfg_exp_i/o/d`, 6 bits) hold for a whole layer. Weights are stored times 2^k (one k for gate and up, one for down), so exp_i = -k_gu and exp_d = -k_d - exp_o.
SiLU and the limit need true sizes: a wrong exp_i is a wrong result, not a lost digit.
`exp_o` moves SiLU(g) u into the range of the scales. `exp_o_for()` takes it from the recording: the largest one with which the largest product, without the limit, keeps a factor of 4 below
448 x 6. A fixed 2 cost accuracy when the sums are small (2,048 x 1,024, 6 tokens, error of r with exp_o = 2 and with the chosen one; `python3 measure_exp_o.py`, which also gives the numbers of the conditions b2 and b4 in section 4):

| size of the gate and up sums | 3 | 1 | 0.3 | 0.1 | 0.05 | 0.03 | 0.005 |
|---|---|---|---|---|---|---|---|
| exp_o = 2 | 22.4 % | 22.3 % | 22.4 % | 22.9 % | 24.7 % | 25.9 % | 100 % |
| chosen (2, 5, 9, 12, 14, 16, 20) | 22.4 % | 22.3 % | 22.4 % | 22.7 % | 22.7 % | 22.2 % | 22.5 % |

Numbers that are too large for the 4-bit form stop at 448 x 6 in the circuit without a word. `to_fp4()`, `refit()` and `compare()` refuse them (`TooLarge`), with the border of the image tool: a scale above 464.

## 3. What each difference costs: a measurement with made-up weights

**Synthetic.** These numbers say what the formats and circuits do to numbers of this kind, not what GLM-5.3-Flash will show.
`measure.py`, 8 tokens, 8 experts of 3 x 4,096 x 2,048, weights first brought into FP8 with blocks of 128 x 128; the original in float64 is the truth. Each line changes one
thing. Error = size of the difference / size of the right numbers.

- Weights: Student's t with 8 degrees of freedom, rows of different size. Trained weights look normal but have heavier tails (arXiv 2509.23202v1, its text on
  Llama-3.1-8B-Instruct). Inputs: normal numbers times a gain per channel, unit rms, as a norm with learned gain delivers them; the last column has 4 channels 30 times larger.
- `rms` is the size of the gate and up sums. It decides how often the limit acts, and **nobody here knows it for the real model**. Hence the sweep.
- exp_o is chosen from the first of the 8 experts: 15, 6, 3, 2, 1, 2 from left to right. The line "the original itself, computed in BF16" rounds every intermediate result, the weighted products and the running sum, as the loop of the source does (138-139).

Error of the routed part r:

| | rms 0.05 | rms 1 | rms 2 | rms 3 | rms 5 | rms 3, 4 large channels |
|---|---|---|---|---|---|---|
| weights in 4 bits, a scale per 16 | 16.1 % | 16.1 % | 16.2 % | 16.2 % | 16.5 % | 16.3 % |
| input x in 4 bits, a scale per 16 | 13 % | 13.3 % | 13.2 % | 13.2 % | 13.6 % | 11.9 % |
| gate and up rounded to BF16, SiLU from our table | 0.286 % | 0.31 % | 0.293 % | 0.281 % | 0.242 % | 0.282 % |
| SiLU(gate) x up in 4 bits | 9.03 % | 8.89 % | 8.65 % | 8.38 % | 8.18 % | 8.3 % |
| down results, gate words and the sum in BF16/FP32 | 0.303 % | 0.303 % | 0.301 % | 0.3 % | 0.302 % | 0.302 % |
| the three 4-bit steps together, rest exact | 22.4 % | 22.6 % | 22.5 % | 22.4 % | 22.8 % | 21.6 % |
| no limit at +-10 | 0 % | 0 % | 1.32 % | 6.29 % | 26.7 % | 8.37 % |
| gates without the factor 2.5 | 60 % | 60 % | 60 % | 60 % | 60 % | 60 % |
| OURS with a limit, 2.5 in the gate words | 22.4 % | 22.6 % | 22.5 % | 22.4 % | 22.8 % | 21.6 % |
| OURS today (no limit), 2.5 in the gate words | 22.4 % | 22.6 % | 22.5 % | 23.3 % | 35.9 % | 23.4 % |
| published NVFP4 weights (exact values) | 16.1 % | 16.3 % | 16.3 % | 16.2 % | 16.5 % | 16.3 % |
| the same, global scale moved into our scales | 16.4 % | 16.8 % | 16.8 % | 16.8 % | 17 % | 16.7 % |
| the original itself, computed in BF16 (sum too) | 0.617 % | 0.629 % | 0.626 % | 0.614 % | 0.6 % | 0.61 % |
| *gate sums above 10 / up sums beyond +-10* | 0 % / 0 % | 0 % / 0 % | 0.0084 % / 0.011 % | 0.19 % / 0.33 % | 2.5 % / 5 % | 0.22 % / 0.45 % |

Error of the whole block y = r + h (h exact, of the same statistics as an expert):

| | rms 0.05 | rms 1 | rms 2 | rms 3 | rms 5 | rms 3, 4 large channels |
|---|---|---|---|---|---|---|
| weights in 4 bits, a scale per 16 | 10.5 % | 10.6 % | 10.6 % | 10.7 % | 10.9 % | 11 % |
| input x in 4 bits, a scale per 16 | 8.48 % | 8.74 % | 8.73 % | 8.72 % | 9 % | 8 % |
| gate and up rounded to BF16, SiLU from our table | 0.186 % | 0.204 % | 0.193 % | 0.185 % | 0.16 % | 0.19 % |
| SiLU(gate) x up in 4 bits | 5.87 % | 5.86 % | 5.7 % | 5.52 % | 5.43 % | 5.6 % |
| down results, gate words and the sum in BF16/FP32 | 0.197 % | 0.2 % | 0.199 % | 0.198 % | 0.2 % | 0.203 % |
| the three 4-bit steps together, rest exact | 14.5 % | 14.9 % | 14.8 % | 14.8 % | 15.1 % | 14.6 % |
| no limit at +-10 | 0 % | 0 % | 0.873 % | 4.15 % | 17.7 % | 5.64 % |
| gates without the factor 2.5 | 39 % | 39.5 % | 39.6 % | 39.5 % | 39.8 % | 40.5 % |
| no shared expert | 76.4 % | 75.5 % | 75.4 % | 75.4 % | 75.1 % | 73.9 % |
| OURS with a limit, 2.5 in the gate words | 14.5 % | 14.9 % | 14.8 % | 14.7 % | 15.1 % | 14.6 % |
| OURS today (no limit), 2.5 in the gate words | 14.5 % | 14.9 % | 14.8 % | 15.4 % | 23.8 % | 15.8 % |
| published NVFP4 weights (exact values) | 10.5 % | 10.7 % | 10.7 % | 10.7 % | 10.9 % | 11 % |
| the same, global scale moved into our scales | 10.7 % | 11.1 % | 11.1 % | 11.1 % | 11.3 % | 11.3 % |
| the original itself, computed in BF16 (sum too) | 0.401 % | 0.415 % | 0.413 % | 0.405 % | 0.398 % | 0.412 % |

What it says:
- **The 4-bit formats cost about 22 % of the routed part; our arithmetic around them adds almost nothing** (`ours` with a limit equals the line "the three 4-bit steps" to three digits).
  Number by number the two differ by 2.5 to 2.9 %, because a sum rounded to BF16 sometimes falls on the other side of a border between two 4-bit codes.
- Of the three steps, the weights cost most, then x, then SiLU(gate) x up. The published NVFP4 build has the same three steps, so most of this is the price of that format, not of our circuit.
  Random weights and inputs are the hard case: errors do not cancel over structure that a real model has.
- **The missing limit costs nothing as long as sums stay below 10, and 6 % (rms 3) to 27 % (rms 5) when 0.2 to 5 % of them do not.** The first recording decides whether it must be built.
- The factor 2.5 must not be forgotten (60 %), and it costs nothing when software puts it into the gate words.
- Moving the global scale of NVFP4 into our scales raises the weight error from 16.3 to 16.8 %.

Our own router circuit, 512 made-up tokens, 288 experts, logits of size 1.5 (`routing()` in `measure.py`):

| | |
|---|---|
| error: x of our norm unit, E4M3 | 2.65 % |
| error: x of our norm unit, FP4 | 9.19 % |
| tokens with the same 8 experts | 67.4 % |
| choices that differ | 4.2 % |
| error: weights, tokens with the same choice | 0.29 % |
| error: weights, all tokens | 28.4 % |

So in a third of the tokens at least one of the 8 experts is another one, because x and the router matrix are E4M3 numbers there. With experts of equal size that is an error of about
28 % in the routed part, as much as all 4-bit steps. **The first test should therefore take the recorded choice.** How close the 8th and 9th expert are in the real model is not known.

## 4. The first board test

1. On a machine with the original: `python3 record_layer.py --model .. --layer 3 --prompt ".." --out rec.npz`. Layer 3 is the first with full attention; layers 3 to 44 have experts.
   Of the decoder only the layers up to this one are built; the embedding, the vision part and the output head are loaded as well.
2. Where the checkpoint files of that layer are: `python3 glm_moe_ref.py rec.npz --weights DIR --expect expect.npz [--shifts GU,D]`. Exit code 3 is right here: no board yet.
   DIR may hold the FP8, the BF16 or the NVFP4 build. `--shifts` are the two powers of two of the flash image; **they must be those of the image**, otherwise the codes and scales differ.
   `expect.npz` has everything for a bench or the board: `x_code`, `x_scale`, `pick`, `gate` (BF16 words, 2.5 inside), `points` (exp_i, exp_o, exp_d: **the engine must be set to these**), `sum_today`, `sum_limit` (FP32 codes) and `experts`,
   a checksum of the codes and scales of every expert.
3. The board reads the 8 experts from flash and delivers the sums of the engine (`o_data`, before they become BF16) as `hw.npz`: `sum` [tokens, 4,096], `which` = `today` or `limit` (left out: `today`),
   and `points`, the binary points the engine was set to. They are compared with ours, so that a wrong setting is named instead of showing up as wrong bits.
4. `python3 glm_moe_ref.py rec.npz --weights DIR --shifts .. --hw hw.npz`, with the same tokens as in step 2. `exp_o` comes from the recording; a board that must use another one: `--exp-o` in both steps.

| Exit code | Last line | Meaning |
|---|---|---|
| 0 | PASSED | every condition below holds, the board's sums among them |
| 1 | FAILED, or an error message | a condition does not hold, numbers are cut off, or a file does not fit |
| 3 | INCOMPLETE | the other conditions hold, but no sums of a board were given: nothing is said about the board |

| Condition | Why | Bound |
|---|---|---|
| a. every FP32 sum of the board has the bits of `ours()` | the circuit, the flash path and the image are right. **By itself this says nothing about misread weights**, because `ours()` reads the same files | 0 wrong |
| b1. part A with the FP8 or BF16 weights gives the recorded r | names, formats, order and recording are understood | 1 %; the original's own BF16 rounding gives 0.6 % with made-up weights |
| b2. `ours()` with the limit against "nothing but the 4-bit formats" | our arithmetic is no worse than the format | 4 %; measured 1.6 to 3.1 % in eleven cases with the chosen exp_o. 3.8 % was seen with exp_o = 2 and sums of size 0.05; the chosen exp_o gives 3.05 % there |
| b3. "nothing but the 4-bit formats" against the recorded r, for every build | the 4-bit weights are read right | 40 %; right weights 18 to 26 %, wrong ones 81 % and more (both codes of a byte exchanged, gate and up exchanged, cut-off weights) |
| b4. every single expert has its share of the recorded r | one misread expert among eight moves the total only to 28 to 68 %, so b3 may miss it | see below |

b4: the recorded r is written as a sum of the experts' parts, each times a free factor (least squares over all tokens). An expert that was read right has a factor of 0.94 to 1.14 in eleven made-up
cases; with gate and up exchanged it was 0.30 to 0.59, with another expert's down matrix -0.02 to 0.03. The condition: after taking off four standard errors the factor is within 0.25 of 1.

**What b3 and b4 cannot see:** when the sums are small (size 0.3 and less) SiLU(g) u is nearly g u / 2, and exchanging gate and up changes the result by only a few per cent. With an FP8 or BF16
build b1 still finds it down to sums of size about 0.05 (an estimate, not run); with the NVFP4 build alone nothing here does.

Not conditions, but the results that the owner wants to see: the error of `ours()` today and with the limit against the recorded r and y, and how many sums lie beyond 10.
With the made-up weights these are about 22 % and 15 %. b1 is left out when DIR holds the NVFP4 build, because the recording comes from other weights then; b3 and b4 stay.
The engine reads only 4-bit weights, so an FP8 build is converted here (`to_fp4`) exactly as the circuit `fp4_quant` would do it.

The sums are added in the order of the slots. Whoever sends the choices to the engine must keep the order of `pick`, on one stack.

Two tokens that share 8 experts of the true size took 163 seconds and 1.1 GB of memory on a busy machine.

## 5. Tests

| Test | What must be right | Checked against |
|---|---|---|
| original | router, limit, 2.5, shared expert | the formulas written out number by number |
| streams | norm, hyper connection, expansion | one token by hand; the mixture is doubly stochastic |
| formats | FP8, NVFP4, our 4-bit rule, moved scales | every code by hand; search over all scales and codes |
| engine | `ours()` bit for bit; count of sums beyond 10 | `Play.eng_layer` of `tools/soc/soc_ref.py`, small and at 4,096 x 2,048; a count from decoded numbers, token by token |
| limit | with and without, before and after rounding | a second way in float64 |
| unit | norm unit and router stay close to the original, also for a small stream | bounds |
| binary_points | shifts from all matrices, as large as fits; what is cut off is refused; exp_o follows the size of the sums | search over all shifts; largest product token by token |
| conditions | every bound of the verdict by itself, exit codes 0, 1, 3; one wrong expert among eight | numbers just inside and just outside |
| bf16_sum | rounding of products and running sum in the line "the original in BF16" | by hand |
| nvfp4_gates | global scales of the down matrices reach the gate words | float64 |
| board_test | recording, checkpoint files, command, exit codes, one wrong bit, count beyond 10, `which` and `points` of the board file; a perfect board with misread NVFP4 weights must fail | a stand-in of the model with the same module names |

25 mistakes planted one at a time for the first version and 32 more for the repaired parts: each found by the tests.

## 6. Not checked

- No bench in this folder runs RTL. In an independent check the engine RTL gave the bits of `ours()` for 36,864 sums with GLM-like numbers at 1,024 x 512 (gates up to 9.4, exp_o = 2).
  The same bench with sums of size 0.05 and the chosen exp_o = 15 gave the right bits for another 36,864 sums. Not run: the true size 4,096 x 2,048, and the limit (no circuit here has it).
- `record_layer.py` with torch; whether transformers accepts a shortened `num_hidden_layers` for this model; whether its FP8 loader runs without a GPU.
- Names and types of the tensors in the released files. They come from transformers, compressed-tensors and llm-compressor.
- The distribution of real gate sums, real weights and real router logits.
