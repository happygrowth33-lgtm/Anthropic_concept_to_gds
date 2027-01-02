#!/usr/bin/env python3
"""Runs the original GLM-5.3-Flash on a prompt and stores what the expert block of one layer gets and gives.

  python3 record_layer.py --model DIR_OR_NAME --layer 3 --prompt "..." --out rec.npz

For the owner's machine (torch, transformers 5.27 or newer). NOT RUN SO FAR: here is neither torch nor the model; test_ref.py runs collect() and save() on
a stand-in with the same module names. Of the decoder only layers 0 .. LAYER are built, so layer 3, the first one with full attention, needs four of them in memory. The embedding, the vision part and
the output head are built and loaded too, though the run does not use the last two (modeling_glm5_next.py v5.27.1, lines 1892 and 2152).
An "fp8" checkpoint may need a GPU in transformers; the BF16 build (RedHatAI/GLM-5.3-Flash-BF16) does not.

The file holds plain arrays, one row per token (float32 holds BF16 numbers exactly):
  x [T, 4096]        input of the block = output of post_attention_layernorm     logits [T, 288]   of the router
  pick, weight [T, 8]  chosen experts and their weights, normalised and times 2.5, in the order of the original (not sorted)
  routed, shared, y [T, 4096]   sum of the routed experts, shared expert, output of the block
  streams [T, 4, 4096], post [T, 4], comb [T, 4, 4], collapsed [T, 4096]   the hyper connection around the block
  meta               JSON: model, layer, tokens, dtype, versions"""
import argparse
import json

import numpy as np


class Done(Exception):
    """the block has finished; the rest of the model is not needed"""


def plain(t):
    """tensor [1, T, ...] or [T, ...] -> numpy"""
    if hasattr(t, "detach"):
        t = t.detach().cpu()
        t = (t.float() if t.is_floating_point() else t).numpy()
    return np.asarray(t)


def collect(layer, run):
    """hooks on the parts of one decoder layer; run() starts the model. Returns the arrays"""
    got = {}

    def keep(module, *names):
        """names of the outputs (None: not wanted); a first name that starts with '<' is the input"""
        def hook(_, args, out):
            out = out if isinstance(out, tuple) else (out,)
            for name, v in zip([n for n in names if not (n or "").startswith("<")], out):
                if name: got[name] = plain(v)
            for name in names:
                if name and name.startswith("<"): got[name[1:]] = plain(args[0])
        return module.register_forward_hook(hook)

    def stop(*_): raise Done
    hooks = [keep(layer.ffn_hc, "<streams", "post", "comb", "collapsed"), keep(layer.mlp.gate, "logits", "weight", "pick"), keep(layer.mlp.experts, "routed"),
             keep(layer.mlp.shared_experts, "shared"), keep(layer.mlp, "<x", "y"), layer.mlp.register_forward_hook(stop)]
    try: run()
    except Done: pass
    finally:
        for h in hooks: h.remove()
    missing = {"streams", "post", "comb", "collapsed", "logits", "weight", "pick", "routed", "shared", "x", "y"} - set(got)
    assert not missing, f"not seen: {sorted(missing)}"
    n = len(got["pick"])
    for k, rest in (("streams", 2), ("comb", 2), *((k, 1) for k in ("post", "collapsed", "logits", "weight", "pick", "routed", "shared", "x", "y"))):
        got[k] = got[k].reshape(n, *got[k].shape[got[k].ndim - rest:])
    return got


def save(path, got, **meta):
    np.savez(path, meta=json.dumps(meta), **{k: v.astype(np.int64 if k == "pick" else np.float32) for k, v in got.items()})


def main():
    import torch
    import transformers
    a = argparse.ArgumentParser()
    a.add_argument("--model", default="zai-org/GLM-5.3-Flash"); a.add_argument("--layer", type=int, default=3); a.add_argument("--out", default="rec.npz")
    a.add_argument("--prompt", default="The flash memory was invented by Fujio Masuoka in 1984. It keeps its data without power, and")
    a = a.parse_args()
    config = transformers.AutoConfig.from_pretrained(a.model)
    text = config.text_config
    assert text.mlp_layer_types[a.layer] == "sparse", "this layer has no experts"
    for k in ("layer_types", "mlp_layer_types", "indexer_types"): setattr(text, k, list(getattr(text, k))[:a.layer + 1])
    text.num_hidden_layers = a.layer + 1
    model = transformers.Glm5NextForConditionalGeneration.from_pretrained(a.model, config=config, dtype="auto", device_map="auto").eval()
    ids = transformers.AutoTokenizer.from_pretrained(a.model)(a.prompt, return_tensors="pt").input_ids
    with torch.no_grad():
        got = collect(model.model.language_model.layers[a.layer], lambda: model(input_ids=ids.to(model.device), use_cache=False))
    save(a.out, got, model=a.model, layer=a.layer, tokens=ids[0].tolist(), dtype=str(model.dtype), torch=torch.__version__, transformers=transformers.__version__)
    print(f"{a.out}: {len(got['x'])} tokens, experts of token 0: {got['pick'][0].tolist()}")


if __name__ == "__main__":
    main()
