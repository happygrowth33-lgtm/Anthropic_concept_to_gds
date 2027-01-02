#!/usr/bin/env python3
"""Checks an image of mkimage.py.

  ckimage.py IMAGE --quick                checksums of all cells against the manifest; no checkpoint needed
  ckimage.py IMAGE                        the same, and every page through the model of our read path: unscrambled, decoded, corrected, lost words counted
  ckimage.py IMAGE --source CHECKPOINT    the same, and every weight compared with the checkpoint
Exit code 0 only if everything agrees: a lost word, a corrected word that nobody planted, a missing expert or window give 1.
A lost word costs its whole page: our base die delivers none of the 64 words of a page with a lost one, so lost pages are counted as well."""
import argparse
import json
import os
import sys
import time
from collections import Counter

import numpy as np

import fp4
import glm_names
import mkimage
import pages
import st_read


class Check:
    def __init__(self, lay, src, eng, fd, by_hand=False):
        self.lay, self.src, self.eng, self.fd, self.by_hand = lay, src, eng, fd, by_hand
        self.count, self.lost = Counter(), set()                 # lost: (window, page) with at least one lost word
        self.err = [0.0, 0.0, 0.0]                              # sums of error^2 and weight^2 (weights as in the checkpoint), largest error of a scale

    def pages(self, window, first, n, raw_sha, planted, quick=False):
        """Pages of a window through the read path -> (data, [what is wrong])"""
        lay = self.lay
        raw, bad = mkimage.read_at(self.fd, lay.offset(window, first), n), []
        self.count["pages"] += n
        at = f"window {window} pages {first}..{first + n - 1}"
        if mkimage.sha(raw) != raw_sha:
            bad.append(f"{at}: the cells are not those that were written")
        if quick:
            return None, bad
        data, no = self.eng.split(raw, first, lay.pl_lg, lay.blk_lg)
        want = {(p["page"], p["word"]): len(p["cells"]) for p in planted if p["window"] == window and first <= p["page"] < first + n}
        for p, b, ncorr, how in pages.read_page_words(raw, data, no, first, lay.pl_lg, lay.blk_lg):
            self.count[how if how != "ok" else "corrected"] += 1
            self.count["cells corrected"] += ncorr
            n_want = want.pop((p, b), 0)
            if how == "lost":
                self.lost.add((window, p))
            if how != "ok":
                bad.append(f"window {window} page {p} word {b}: {how}{f', {n_want} wrong cells were planted' if n_want else ''}")
            elif n_want != ncorr:
                bad.append(f"window {window} page {p} word {b}: {ncorr} cells corrected, {n_want} planted")
        bad += [f"window {window} page {p} word {b}: {n_want} wrong cells were planted, none was seen" for (p, b), n_want in want.items()]
        return data, bad

    def expert(self, rec, planted, quick=False):
        """rec: entry of the manifest (data_sha256, raw_sha256) or of the journal (data, raw)"""
        lay, l, e = self.lay, rec["layer"], rec["expert"]
        sums, raws = rec.get("data_sha256", rec.get("data")), rec.get("raw_sha256", rec.get("raw"))
        data, bad = [], []
        if len(sums) != lay.nch or len(raws) != lay.nch:
            return [f"layer {l} expert {e}: checksums for {len(sums)} channels"]
        for c in range(lay.nch):
            w, p = lay.window(l, e, c)
            d, b = self.pages(w, p, lay.pages, raws[c], planted, quick)
            bad += b
            if not quick:
                data.append(d)
                if mkimage.sha(d) != sums[c]:
                    bad.append(f"layer {l} expert {e} channel {c}: data differ from the checksum")
        if self.src and not quick:
            bad += self.compare(l, e, data, rec)
        self.count["experts"] += 1
        return [f"layer {l} expert {e}: {x}" if not x.startswith("layer") else x for x in bad]

    def compare(self, l, e, data, rec):
        """Every weight of the expert with the checkpoint. Codes and scales are worked out again with the numpy functions of fp4.py (by_hand: with those of
        the engine); independently of them, the values are compared with those of the checkpoint."""
        lay, src, bad = self.lay, self.src, []
        parts, clean = lay.unlay(data)
        if not clean:
            bad.append("the filling behind a part is not zero")
        build, W, counted = src.build(l, e), lay.width, Counter({x: 0 for x in mkimage.COUNTERS})
        for n, (matrix, part, first, rows) in enumerate((("gate", 0, 0, W), ("up", 0, W, W), ("down", 1, 0, lay.hidden))):
            codes, scales = (x[first:first + rows] for x in parts[part])
            k, f = src.k[part], rec["factor"][n]
            if build == "nvfp4":
                c, s, g = src.raw(l, e, matrix)
                ws, wf, no = fp4.convert(s, g, k, src.mode == "factor" and matrix != "gate")
                counted.update(no)
                wrong = int((fp4.unpack(c) != fp4.unpack(codes)).sum()), int((ws != scales).sum())
                if wf != f:
                    bad.append(f"{matrix}: factor {f}, {wf} expected")
                # values: weight and ours have the same code, so their quotient is that of the scales
                pairs = np.unique(s.astype(np.int64) << 8 | scales)
                a, b = fp4.E4M3_INT[pairs >> 8] / 512.0 / g, fp4.E4M3_INT[np.minimum(pairs & 255, fp4.TOP)] / 512.0 * 2.0**-k * f
                rel = np.abs(b - a) / np.maximum(a, 1e-300)
                fine = a * 2.0**k / f >= 2.0**-6                # above the numbers with fewer than four bits
                if (rel[fine] > 1 / 17 + 1e-9).any() and not rec["over"]:
                    bad.append(f"{matrix}: a scale is off by {rel[fine].max():.3f} of itself")
                if src.mode == "factor" and matrix != "gate" and (rel[a > 0] > 1e-12).any():
                    bad.append(f"{matrix}: this matrix should be exact with its factor")
                self.err[2] = max(self.err[2], float(rel[fine & (a > 0)].max(initial=0)))
                q = (fp4.VALUE**2)[fp4.unpack(codes)].reshape(rows, -1, 16).sum(-1)
                sa, sb = fp4.E4M3_INT[s] / 512.0 / g, fp4.E4M3_INT[np.minimum(scales, fp4.TOP)] / 512.0 * 2.0**-k * f
                self.err[0] += float((q * (sa - sb)**2).sum())
                self.err[1] += float((q * sa**2).sum())
            else:
                wrong = [0, 0]
                for a in range(0, rows, 128):
                    b = min(rows, a + 128)
                    x = src.floats(l, e, matrix, a, b)
                    wc, ws, no = (self.eng if self.by_hand else fp4).quantise(x, k)
                    counted.update(no)
                    wrong[0] += int((fp4.unpack(wc) != fp4.unpack(codes[a:b])).sum())
                    wrong[1] += int((ws != scales[a:b]).sum())
                    y = fp4.values(codes[a:b], np.minimum(scales[a:b], fp4.TOP), k)
                    d = np.abs(y - x)
                    step = np.repeat(fp4.E4M3_INT[np.minimum(scales[a:b], fp4.TOP)] / 512.0 * 2.0**-k, 16, -1)
                    if (d > step * 1.01).any() and not rec["over"]:     # half the widest gap between two codes (4 and 6) is one scale
                        bad.append(f"{matrix} rows {a}..{b - 1}: a weight is off by more than one scale")
                    self.err[0] += float((d**2).sum())
                    self.err[1] += float((np.asarray(x, np.float64)**2).sum())
                if f != 1:
                    bad.append(f"{matrix}: factor {f}, 1 expected")
            self.count["weights"] += 2 * codes.size
            if any(wrong):
                bad.append(f"{matrix}: {wrong[0]} codes and {wrong[1]} scales differ from the checkpoint")
        bad += [f"{x}: {rec[x]} in the manifest, {n} counted" for x, n in counted.items() if rec[x] != n]
        return bad


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("image")
    p.add_argument("--manifest", help="default: IMAGE.json")
    p.add_argument("--source", help="the checkpoint")
    p.add_argument("--quick", action="store_true")
    p.add_argument("--layers")
    p.add_argument("--experts", help="only these numbers, for a sample")
    p.add_argument("--partial", action="store_true", help="an image that is not complete is fine, its experts are checked")
    p.add_argument("--accept", help="as for mkimage.py")
    p.add_argument("--engine", choices=("auto", "c", "numpy"), default="auto", help="numpy: nothing of fast.c takes part")
    p.add_argument("--threads", type=int, default=1)
    a = p.parse_args(argv)
    t, bad = time.time(), []
    try:
        if a.quick and a.source:
            raise mkimage.Stop("--quick compares checksums and never looks at the checkpoint")
        man = json.loads(open(a.manifest or f"{a.image}.json").read())
        if man.get("format") != mkimage.VERSION:
            raise mkimage.Stop(f"manifest format {man.get('format')}, this tool knows {mkimage.VERSION}")
        lay, src = mkimage.layout_of(man), None
        if a.source:
            m = glm_names.Map(st_read.Checkpoint(a.source), a.accept)
            m.check()
            n = man["numbers"]
            src = mkimage.Source(m, (n["k"]["gate_up"], n["k"]["down"]), "factor" if n["global_scale"] == "factor" else "round", pages.engine(a.engine, a.threads))
        fd = os.open(a.image, os.O_RDONLY)
        if os.fstat(fd).st_size != man["totals"]["file_bytes"] or lay.size != man["totals"]["file_bytes"]:
            bad.append(f"{os.fstat(fd).st_size} bytes, the manifest says {man['totals']['file_bytes']}, the layout gives {lay.size}")
        ck = Check(lay, src, pages.engine(a.engine, a.threads), fd, by_hand=a.engine != "numpy")
        layers = set(mkimage.numbers(a.layers)) if a.layers else set(lay.layers)
        some = set(mkimage.numbers(a.experts)) if a.experts else set(range(lay.experts))
        todo = {(l, e) for l in layers for e in some}
        if not todo <= {(l, e) for l in lay.layers for e in range(lay.experts)}:
            raise mkimage.Stop("these layers or experts are not in the layout of the image")
        twice = [k for k, n in Counter((r["layer"], r["expert"]) for r in man["experts"]).items() if n > 1]
        if twice:
            bad.append(f"{len(twice)} experts stand in the manifest more than once, the first is layer {twice[0][0]} expert {twice[0][1]}")
        for r in man["experts"]:
            if (r["layer"], r["expert"]) in todo:
                todo.remove((r["layer"], r["expert"]))
                w, pg = lay.window(r["layer"], r["expert"])
                if (r["window"], r["page"], r["pages"], r["offset"]) != (w, pg, lay.pages, [lay.offset(w + c, pg) for c in range(lay.nch)]):
                    bad.append(f"layer {r['layer']} expert {r['expert']}: its place in the manifest is not that of the layout")
                bad += ck.expert(r, man["planted"], a.quick)
        if todo and not a.partial:
            bad.append(f"{len(todo)} experts are not in the image, the first is layer {min(todo)[0]} expert {min(todo)[1]}")
        if [w["window"] for w in man["windows"]] != list(range(lay.windows)):
            bad.append(f"the manifest lists {len(man['windows'])} windows, not 0 to {lay.windows - 1} each once")
        for w in man["windows"]:
            i = lay.window_info(w["window"]) if w["window"] in range(lay.windows) else None
            if not i or {**i, "offset": lay.offset(w["window"]), "label_page": i["pages"]} != {x: y for x, y in w.items() if x not in ("complete", "label_raw_sha256")}:
                bad.append(f"window {w['window']}: its description in the manifest is not that of the layout")
                continue
            if not layers & set(w["layers"]):
                continue
            if not w["complete"]:
                if not a.partial:
                    bad.append(f"window {w['window']} is not complete")
                continue
            d, b = ck.pages(w["window"], w["label_page"], 1, w["label_raw_sha256"], [], a.quick)
            bad += b
            if d is not None and (d != lay.label(w["window"], man["image"])).any():
                bad.append(f"window {w['window']}: wrong label")
            ck.count["labels"] += 1
        os.close(fd)
    except (mkimage.Stop, ValueError, KeyError, OSError, RuntimeError, st_read.FormatError, glm_names.UnknownTensor, fp4.Range) as e:
        print(f"ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    t = time.time() - t
    c = ck.count
    if not c["experts"]:
        bad.append("nothing was checked")
    print(f"{c['experts']} experts, {c['labels']} labels, {c['pages']} pages, {c['weights']} weights compared; {c['corrected']} words corrected ({c['cells corrected']} cells), "
          f"{c['lost']} lost on {len(ck.lost)} pages, {c['erased']} erased; {c['pages'] * pages.RAW / 1e6 / t:.0f} MB/s, peak memory {mkimage.peak()} MB")
    if ck.err[1]:
        print(f"difference from the checkpoint: {100 * (ck.err[0] / ck.err[1]) ** 0.5:.3f} % of the weights (root of mean squares)"
              + (f"; largest error of a scale {100 * ck.err[2]:.2f} %" if ck.err[2] else ""))
    if ck.lost:
        print(f"the base die delivers nothing of a page with a lost word: {64 * len(ck.lost)} words of {len(ck.lost)} pages are missing for the engine")
    for x in bad[:50]:
        print(f"WRONG: {x}")
    if len(bad) > 50:
        print(f".. and {len(bad) - 50} more")
    print("RESULT: wrong" if bad else "RESULT: checksums agree" if a.quick else "RESULT: every weight agrees" if a.source else "RESULT: data agree with the manifest")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
