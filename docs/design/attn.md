> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Block `attn`: the FP8 matrix and attention tile of the NPU (folder rtl/attn, tb/attn)

MiniMax M4 needs, per token and layer, 554M MAC of FP8 work outside its routed experts plus 110M for the shared expert:
projections (W_Q 7,168 x 32,768, shared W_KV 7,168 x 256, W_O 24,576 x 7,168, index projections), and sparse attention over 2,048
selected tokens (128 blocks of 16) with 128 query heads that share ONE key/value vector of 256 FP8 numbers per token
(sections 2.1, 3.1, 3.3.1 and 2.4.2 of `$S/research/m4_main/2612.11484.txt`, lines 286-462, 653-690, 736-905, 1292-1350: read them).
4 KiB of cache = one block of 16 tokens x 256 bytes E4M3; the key is the stored vector (rotary part already rotated), the value is its last 192
numbers. This block does not exist yet. Build it as a tile of rows that a stream of operands runs through, as `rtl/mac_tile_fp4.sv` does for experts:

- **Row** = 64 FP8 x FP8 multipliers. **Tile** = ROWS rows (128 in the product: one query token with its 128 heads, or 128 tokens of a projection).
  A 64-byte beat per cycle enters row 0 and moves one row per cycle.
- **MATMUL mode**: the beats are weights, output after output, n_in/64 beats each (n_in multiple of 64, up to 7,168 in one go; longer inputs in slices);
  the row holds the activations of one token (E4M3). y = exact sum of products, no rounding inside. An optional partial sum can be added so that slices or tiles chain.
- **ATTEND mode**: the row holds one query head vector (256 bytes). For every selected block the stream carries the 16 tokens twice:
  key pass 16 x 4 beats (dot products), value pass 16 x 3 beats (probability times value vector, 192 accumulators per row). 112 cycles per block and
  4 KiB, all 64 multipliers busy in every cycle: key passes and value passes of successive blocks are interleaved (K0 K1 V0 K2 V1 ...) so that the
  latency of the exponential costs nothing.

## Arithmetic, fixed so that everything is bit-exact
E4M3 (OCP FP8): value x 2^9 = sig << ex, sig = {e!=0, m}, ex = max(e-1, 0); 0x7F/0xFF (NaN) never appear, assert it. A product is an integer in units
of 2^-18, at most 36 bits.
1. Score N_t = sum of the 256 products q*k_t, exact.
2. s_t = (N_t * c) >>> k, two's complement floor, in units of 2^-12, saturated to 22 bits; c (16 bit) and k are configuration and stand for
   log2(e)/sqrt(256) times the scales.
3. Tokens beyond the query's own position are masked: a length 0..16 per block and query token; masked tokens have P = 0 and do not count in the maximum.
4. Reference m (integer) = largest floor(s_t / 2^12) seen so far, updated after the key pass of a block and before its value pass; D = increase of m.
   This is the online softmax of section 3.3.1; with an integer reference in the base-2 domain the rescaling of the running sums is a plain shift.
5. P_t = 2^(s_t/2^12 - m) * 2^7 rounded to the nearest E4M3 value (ties cannot matter except for F = 0; subnormals included; below half of the smallest: 0).
   With a 3-bit mantissa this is a comparison of the 12-bit fraction with eight constants ceil(2^12 * log2(1+(2i+1)/16)), no table and no multiplier; work out the
   subnormal cases in the same way.
6. For the first token of a value pass: acc[d] = floor(acc[d] / 2^D) + P_t*v_t[d]; for the others acc[d] += P_t*v_t[d]. Likewise the denominator
   den = floor(den / 2^D) + sum of P_t.
7. After the last block o[d] = acc[d] / den for the 192 values of each head, as BF16. Use a reciprocal with enough bits and state the largest error in units of the last place, measured
   and proved. The divider unit is shared by the rows of the tile; the rate is low (128 x 192 values in 14,336 cycles).
Neighbouring rows deliver their scores one cycle after another, so units 2 and 5 can be shared by four rows.

## Modules (suggestion)
`fp8_row` (hardened, no RAM inside; its operand RAM of 128 x 512 bits is outside, double-buffered so that the next operands load while the current ones run),
`attn_exp` (steps 2, 3, 5), `attn_norm` (step 7), `attn_seq` (beat sequencing for both modes, block list with per-query mask, KV buffer of a few blocks fed by an HBM
read port of 256-byte words with tags as in `docs/design/hbm.md` port K), `attn_tile` (top).

## Proof
- Python reference with exact integers and Fractions, plus a comparison with float64 softmax attention: report the error of the whole FP8 scheme against
  exact arithmetic (relative error of o, for realistic score distributions and for hard ones: one dominant token, flat distribution, slowly rising maximum).
- Matmul: random sizes, all E4M3 codes in every position, largest and smallest magnitudes, chained slices; attention: masks, 1..128 blocks, m rising in every block, long runs at
  full rate: utilisation of the multipliers measured in the real case ROWS = 128 (or 32 if 128 does not build in reasonable time), 128 blocks: aim above 98 %.
- Back-pressure and late KV data.
- `results/attn_performance.json`: cycles per token-layer for attention and for each projection of M4, multipliers busy, HBM bytes. From these (calculated) the number of tiles needed to
  process N = 128 requests x 8 tokens per layer within 20 %, 30 %, 100 % of 1.94 ms (one layer of experts from four HBF stacks).
- Synthesis of `fp8_row`, `attn_exp`, `attn_norm`, `attn_seq`: area, period; area of a tile of 128 rows and FLOPS per mm2, also against `pe_row_fp4` (4,138 um2 for 128 FP4 MACs in the same kit).
  If time remains, place and route `fp8_row` (`flow/run_orfs.sh ... 60 finish`, CPUS=1, then `flow/signoff.sh`).
