# From a GLM-5.3-Flash checkpoint to a disk image in our flash format

State of 2 January 2027. The tools are written and tested on made-up checkpoints. **Nobody here has seen a real file of the model:** huggingface.co is not
reachable from the session that wrote them. Step 1 below finds out, in seconds, whether the names and shapes are as expected.

Needed: Python 3.11 or newer, numpy, this repository. A C compiler makes it three to seven times faster; without one the same work is done in numpy.
No torch, no safetensors package.

| File | What it does |
|---|---|
| `glm_names.py` | lists what it recognises in a checkpoint; an unknown name, shape or parameter is an error |
| `mkimage.py` | `scan` finds the power of two for the scales, `make` writes the image, its journal and its manifest |
| `ckimage.py` | checks an image: checksums, our read path, every weight against the checkpoint |
| `scale_error.py` | what the global scale of the published 4-bit build costs, on made-up weights |
| `test_image.py`, `test_rtl.py` | the tests: against the models of the repository, and against its circuits (`tb_image.sv`, needs Verilator) |
| `st_read.py`, `fp4.py`, `pages.py`, `fast.c`, `repo.py`, `testdata.py` | reader and writer of safetensors, number formats, page layout and cells, fast loops, loader of the repository's models, made-up checkpoints |

## Steps

Choose the build first (see "Open decisions"). `CK` is the folder of the checkpoint, `glm.img` a **file**; the tool refuses to write to a device.

**1. List.** Needs only `config.json` and `model.safetensors.index.json`, a few megabytes. Send the text back, also if it says NOT UNDERSTOOD.

    python3 glm_names.py CK

With the .safetensors files in place the same command also checks every shape and number type, those of the vision part included. What it accepts, `mkimage.py`
accepts, and the other way round; files that are not here yet are checked when they come. It does not notice a missing tensor of the vision part.

Unknown names stop everything. One family is to be expected: sglang skips names with `hc_head` when it loads the model, so the real files may have them. If such a
name has nothing to do with the routed experts, accept it by hand with a pattern for the whole name; it then counts as "not in the image" and `--rest` copies it.
The same pattern has to be given to all three tools. It also lets a wrong shape or number type pass, but never for the matrices of a routed expert:

    python3 glm_names.py CK --accept '.*hc_head.*'
    python3 mkimage.py make CK glm.img --rest rest --accept '.*hc_head.*'

**2. One layer.** Only the files that hold layer 3 are needed; the index says which. `scan` proposes the two numbers for `--k`: the largest that cut nothing.

    python3 mkimage.py scan CK --layers 3
    python3 mkimage.py make CK layer3.img --layers 3
    python3 ckimage.py layer3.img --source CK

**3. Everything.** With the whole checkpoint on the disk:

    python3 mkimage.py make CK glm.img --rest rest
    python3 ckimage.py glm.img --source CK --threads 4

The run can be stopped at any time (tried with Ctrl-C and with kill, not with a loss of power); the same command goes on from there. `--rest` copies all tensors that are not routed experts, unchanged.
Each copy has the name of its source file, so `--rest` must be another folder than CK: the tool refuses CK itself, also through links, and never writes over a file
that is no copy of its own. Two runs on one image at the same time are refused.
Exit code: 0 complete, 3 not complete, 1 refused, or a file that should be deleted failed the last look.

**With little room on the disk,** file by file: get one file, run the same `make` command, and so on. The tool needs `--k`, as it cannot see the files still to
come: take it from `scan` on the files you have, one smaller to be safe. A scale that would be cut stops the run; the image then has to be begun again.
`--delete-done` **deletes** a source file once all its experts were read back from the image and compared, and its other tensors were copied and read back. Right
before it deletes a file it reads the experts of this file in the image, the copy and the source again and compares their SHA-256 with the journal; a file that fails stays, with the
reason, and the exit code is 1. That is one more reading of everything. If the files in CK are links (the cache of the Hugging Face tools is said to work so; not
checked), to delete them would free no room, and the tool refuses; load the model into a plain folder. Without `--delete-done` the tool only names the files that are
no longer needed, as the journal has it; run `ckimage.py --source` before you delete by hand.

    python3 mkimage.py make CK glm.img --k 12,12 --rest rest --delete-done

**4. On the board.** `ckimage.py glm.img --quick` compares checksums and needs no checkpoint. Errors on purpose for the decoder:
`--flip WINDOW:PAGE:WORD:N` puts N wrong cells into one 64-byte word; 1 to 6 get corrected, 7 and more are reported as lost. The manifest lists them.
**One lost word costs its page.** `hbf_rd_core` answered all 64 words of a page with one lost word with status 6 (`ST_RETRY`, read again) and delivered none of its
data (measured by the second engineer, with the image in `nand_full.sv`). `ckimage.py` therefore gives the number of lost words and of lost pages.

## Sizes and times

| What | Value | From |
|---|---|---|
| one expert | 3,456 pages, 14.16 MB of data, 15.93 MB with check bits, no filling | `pages.py` Layout; `test_image.py real_shape` |
| image, 42 layers of 288 experts | 192,633,348,096 bytes | printed by `mkimage.py` on a checkpoint of true size with empty files |
| published 4-bit build with 16-bit rest | about 189 GB without the experts of the draft layer; 14.5 GB more, about 204 GB, if it holds them in 16 bits | sum of the expected shapes, not of the real files; 288 x 3 x 4,096 x 2,048 x 2 bytes = 14,495,514,624 |
| `mkimage.py` from the 4-bit build | 186 MB of image per second of processor time; 58 to 60 MB/s as measured with 14 other jobs on the 4 processors | one thread, Xeon 2.1 GHz, 5 experts of true shape |
| `mkimage.py` from FP8 or BF16 | 38 and 39 MB per second of processor time | 2 experts of true shape |
| `ckimage.py --source` | about 70 MB per second of processor time | the same |
| whole image, here | calculated: 17 minutes of processor time from the 4-bit build, 85 from FP8 or BF16, plus the disk; checking 46 | image size divided by the rates above |
| whole image, Cortex-A53 of the board | **rough guess:** ten times slower for one core, so 3 hours from the 4-bit build and 14 from the others; could be half or double. Not measured: no ARM compiler or board here. Better done on a PC | |
| most memory | 125 MB for 5 experts, 284 MB with the names of all 146,398 tensors; checking 183 MB | `VmHWM` of the process |

## The image

A page is 4,096 bytes of data, 64 words of 64 bytes. Each word is first mixed with a pattern of {page of the block, plane, word}, then gets 60 check bits, a parity
bit and three zeros: 72 bytes, bit i of the word in bit i mod 8 of byte i div 8. A page in the image is 4,608 bytes. Nothing else is between the pages.

- An expert lies on one stack, in equal parts on all its channels. Group g of channel c holds outputs 32 (g channels + c) .. + 31. Gate and up come first, their
  rows interleaved, then down. Lane p = 0 .. 3 has outputs 8 p .. 8 p + 7 of each group and every fourth page: page = 4 x page of the lane + lane.
- In a lane, for each group and each 128 inputs: one word of 64 scales (input block j, output o: byte 8 j + o), then 8 words of codes (output o: bytes 8 o .. 8 o + 7,
  first input in the low half of a byte). Each of the two parts is filled with zeros to a whole page of all lanes.
- Order of the experts: layer, then expert. This is what `put_flash` in `tools/soc/soc_ref.py` does, and `test_image.py bench` compares with it.
- **Window:** one layer (`--layers-per-window`) of one channel of one stack. Its pages are numbered from 0, because pattern and plane depend on the number that the
  base die sees. Byte of page n of window w: 4,608 (w stride + n). `--stride packed` puts windows 995,336 pages apart (a multiple of 8, so a window begins at a 4 KiB
  sector), `--stride full` all pages a channel can address, 1,048,576 with 16 planes.
- Behind the last expert of a window stands a **label page** with image number, window and layers, so that a reader can see that it has the right window.
- The pattern depends on the number of planes, and the order of the rows on the number of channels: another choice of `--plane-bits`, `--page-bits` or `--channels`
  needs a new image. The manifest holds all of them.

`glm.img.json` has: image number, all parameters, totals, for every window its offset and layers, for every expert window, first page, number of pages, offset, SHA-256
of its data and of its cells, its factors, and how many scales were cut (`over`), became 0 (`lost`) or were
rounded below 2^-6 (`small`), with the sums in `totals`; the planted errors; the source files with size and SHA-256; what is not in the
image, by kind.

## Numbers

Our format is `fp4_16` (`rtl/pe_row_fp4.sv`, `tb/m4.py`): a code of 4 bits per weight and one scale of 8 bits per 16 weights that follow each other along the input.

| Code | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Value | 0 | 0.5 | 1 | 1.5 | 2 | 3 | 4 | 6 | -0 | -0.5 | -1 | -1.5 | -2 | -3 | -4 | -6 |

The scale is E4M3 {sign, e, m}: (8 + m) 2^(e - 10) for e > 0, m 2^-9 for e = 0; the sign is ignored, 448 is the largest, 0x7F does not occur.
Weight = code x scale x 2^-k, with one k for all gates and ups and one for all downs of the image (the exponents of `eng_const`).

**The published 4-bit build (NVFP4)** has the same codes, the same order of halves and the same kind of scale, but weight = code x scale / G with an FP32
number G per matrix (compressed-tensors, `_dequantize`). **So codes go over unchanged. Scales are exact, all of them, if G is a
power of two and the results stay at or above 2^-6;** below that E4M3 has fewer bits, and one k serves the whole image, so an expert with a large G can lose bits even if
G is a power of two (G = 2^13 with k = 11 changes 16 of the 126 scales, 2 of them become 0). With any other G only those scales are exact that happen to fit (G = 1.5 x
2^13 and scales with mantissa 12/8). The manifest counts what fell below 2^-6. Our circuits have no place for G.
Two ways (`--scale`):

- `round` puts 2^k / G into each scale and rounds it to E4M3. Nothing else has to change. A single scale is off by up to 1/17 = 5.9 %,
  below 2^-6 by more.
- `factor` does this for gate only. Up and down keep their scales, moved by whole powers of two, and the manifest gives a factor for each. Since the output of an
  expert is down (silu(gate x) (up x)), the two factors can be multiplied into the weight that the router gives this expert, together with the model's 2.5. Gate has to
  be rounded, because silu is not linear. Somebody has to do this multiplication: no program does yet. **The model limits up to
  +-10 before the product** (transformers, modeling_glm5_next.py). A circuit for that limit would see up without its factor, so its limit must be 10 / factor, different for
  each expert. With `round` the limit is simply 10. Today's circuits have no such limit, and the errors below are measured without it.

**From FP8 or BF16** our own quantiser (the rule of `fp4_block` in `tb/vec/ref.py`: largest weight / 6, nearest E4M3, then nearest code) uses powers of two from the
start, so nothing is rounded twice. FP8 weights times their FP32 scale are exact in between.

Errors in per cent, root mean square, mean of four made-up distributions (`python3 scale_error.py`, 12 experts of 1,024 x 512 each; about 2 minutes of processor time):

| Way | weights, from the published build | weights, from the original | output of an expert, from the published build | output, from the original |
|---|---|---|---|---|
| published build, as the vendor calculates it | 0 | 9.32 | 0 | 16.36 |
| `round` | 2.66 | 9.69 | 4.95 | 17.12 |
| `factor` | 1.50 | 9.44 | 2.76 | 16.61 |
| own quantiser from 16 bits | 8.41 | 9.34 | 14.76 | 16.40 |

`round` adds 0.4 points to an error of 9.3. What that means for the answers of the model these numbers cannot say; the real weights are needed for it, and the
real G decide how far each matrix is off.

## Open decisions

1. **Which build?** The 4-bit build is the smallest download and goes over with unchanged codes. From FP8 (328 GB) or BF16 (643 GB; sizes from search results) our own
   quantiser gives about the error of the published build without the global scale, but there is no second implementation with the same weights to compare answers with.
   Proposal: the 4-bit build in the format of compressed-tensors (RedHatAI, from search results; the page was not opened). Builds of other makers may have other
   names; step 1 tells.
2. **What happens to the global scale?** Proposal: `round` for the first runs, as it needs no change anywhere. The reference must then take the weights of the image, not
   those of the checkpoint. `factor` halves the additional error and costs one multiplication per chosen expert in the controller.
3. **How many channels?** The image depends on it. The engine as built needs at least 8 channels for this model and holds at most 128 experts per stack, so one flash channel
   with one stack needs a changed engine. The default of this tool is 1 channel, 1 stack, 16 planes.

## Confirmed and not confirmed

Confirmed by tests: pages equal bit for bit what `soc_ref.put_flash` plus scrambler and code of the repository give, and the cells of `tb/hbf_boot/nand_full.sv`; the
decoder circuit `bch_dec` and `hbf_scr` give the weights back; `soc_ref.expert_weights` finds the checkpoint's weights in the image.

From sources read on the web, not from real files: all tensor names (transformers, sglang and llama.cpp; the draft layer only from the last two), the parameters
of the 4-bit and FP8 builds (compressed-tensors). Not confirmed: whether a published build fuses the experts or quantises more than them, whether it contains the draft layer,
and every size of a download. The draft layer (layer 45) is left out unless `--layers` names it.

The read path `hbf_rd_core` with its decoders read 417 pages of an image from `nand_full.sv` and delivered the weights (second engineer; his bench is not in this folder).

Not tried: the whole image in one run, or a whole layer written to a disk (no room here; the second engineer ran two layers of true size without the write: 135 MB of
memory), a real checkpoint, the board, a loss of power.

## Tests

    python3 test_image.py          # about a minute of processor time; python3 test_image.py NAME runs one
    python3 test_rtl.py            # needs Verilator 5; most of it is the build
