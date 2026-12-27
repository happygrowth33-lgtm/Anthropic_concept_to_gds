"""Stripe verified DMA images over one complete HBF stack and collect the RTL responses."""

import hashlib
import json
from pathlib import Path

NCH, PAGE, BEAT = 16, 4096, 64
PARAMS = ["NCH=16", "PL_LG=4", "BLK_LG=4", "LB_W=2", "SPARES=2", "AREA_LG=9", "BOOT_LIMIT=200000", "STAGES=4"]


def sources(images, models, seed):
    paths = [Path(m) / str(seed) / f"ch{ch}.bin" for m in models for ch in range(2)]
    return {path: (images / path).read_bytes() for path in paths}


def invalidate(folder, inputs):
    (folder / "summary.json").unlink(missing_ok=True)
    for path in inputs:
        (folder / "readback" / path).unlink(missing_ok=True)


def prepare(folder, inputs):
    """Write 512-bit little-endian payloads in increasing local address order."""
    folder.mkdir(parents=True, exist_ok=True)
    invalidate(folder, inputs)
    if not inputs or any(not data or len(data) % (NCH * PAGE) for data in inputs.values()):
        raise ValueError("each image must contain a nonzero whole number of 16-page stripes")
    pages = sum(map(len, inputs.values())) // (NCH * PAGE)
    if pages > 512:
        raise ValueError("package bench supports at most 512 pages per channel")
    for c in range(NCH):
        (folder / f"rx_{c}.hex").unlink(missing_ok=True)
        with (folder / f"tx_{c}.hex").open("w") as tx:
            for data in inputs.values():
                for start in range(c * PAGE, len(data), NCH * PAGE):
                    for off in range(start, start + PAGE, BEAT):
                        tx.write(data[off:off + BEAT][::-1].hex() + "\n")
    return pages


def collect(folder, inputs):
    """Accept arbitrary response order. Rebuild each image from the received data only."""
    sizes = {path: len(data) for path, data in inputs.items()}
    out = bytearray(sum(sizes.values()))
    beats = len(out) // (NCH * BEAT)
    for c in range(NCH):
        seen = bytearray(beats)
        with (folder / f"rx_{c}.hex").open() as rx:
            for line in rx:
                address, payload = line.split()
                index = int(address)
                if not 0 <= index < beats or seen[index]:
                    raise ValueError(f"channel {c}, bad or duplicate beat {index}")
                data = bytes.fromhex(payload)
                if len(data) != BEAT:
                    raise ValueError(f"channel {c}, short or long beat {index}")
                seen[index] = 1
                page, offset = divmod(index * BEAT, PAGE)
                start = (page * NCH + c) * PAGE + offset
                out[start:start + BEAT] = data[::-1]
        if not all(seen):
            raise ValueError(f"channel {c}, missing beat {seen.index(0)}")

    offset = 0
    images = {}
    for path, size in sizes.items():
        image = out[offset:offset + size]
        if image != inputs[path]:
            bad = next(i for i, (a, b) in enumerate(zip(image, inputs[path])) if a != b)
            raise ValueError(f"{path}, package mismatch at byte {bad}, channel {(offset + bad) // PAGE % NCH}")
        images[path] = image
        offset += size
    return images


def describe(inputs):
    return {str(path): {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()} for path, data in inputs.items()}


def matches(folder, inputs):
    saved = folder / "summary.json"
    return saved.is_file() and json.loads(saved.read_text()).get("images") == describe(inputs)


def publish(folder, inputs, log):
    invalidate(folder, inputs)
    size = sum(map(len, inputs.values()))
    n = size // PAGE
    marker = f"PACKAGE {NCH} channels, {n} writes, {n} reads, {size // BEAT} beats PASS"
    report = log.read_text()
    if marker not in report or "test_package.test_package passed" not in report or "failed: none" not in report:
        raise RuntimeError(f"incomplete package simulation in {log}")
    images = collect(folder, inputs)
    summary = {"channels": NCH, "page_bytes": PAGE, "beat_bytes": BEAT, "images": describe(images)}
    for path, data in images.items():
        target = folder / "readback" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    summary.update(bytes=size, pages=size // PAGE, beats=size // BEAT)
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"PACKAGE checked {size} bytes across {NCH} channels, {size // PAGE} pages PASS", flush=True)
    return folder / "readback"


def frames(words):
    """Bench framing for the 2,000 useful bits of format 6, three 634-bit packets per flit."""
    for offset in range(0, len(words), 3):
        group = words[offset:offset + 3]
        if any(not 0 <= w < 1 << 634 for w in group):
            raise ValueError("malformed second-plane packet")
        # A count and sequence tag in unused space detect a bad final slot or a swapped flit.
        payload = ((offset // 3 << 2) | len(group)) << (3 * 634)
        payload |= sum(w << (i * 634) for i, w in enumerate(group))
        yield ((payload >> 992) << 1024) | ((payload & ((1 << 992) - 1)) << 16)


def packet_files(folder, traces):
    folder.mkdir(parents=True, exist_ok=True)
    streams = [[], []]
    for path in traces:
        seen = set()
        for line in path.read_text().splitlines():
            step, layer, side, word = line.split()
            seen.add((int(step), int(layer), int(side)))
            streams[int(side)].append(int(word, 16))
        if seen != {(s, layer, side) for s in range(2) for layer in range(3) for side in range(2)}:
            raise ValueError(f"{path} needs both streams for all six expert layers")
    for side, words in enumerate(streams):
        remote = (folder / f"remote_{side}.hex").read_text().splitlines()
        if not remote:
            raise ValueError(f"no remote writes from die {side}")
        words.extend(int(line, 16) for line in remote)
        (folder / f"words_{side}.hex").write_text("".join(f"{w:0159x}\n" for w in words))
        (folder / f"tx_{side}.hex").write_text("".join(f"{f:0512x}\n" for f in frames(words)))
    return [len(stream) for stream in streams]
