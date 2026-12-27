"""Run the two-channel expert engine and adapter at a record boundary in the small-die test."""

import os
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eng"))
import ref_adapter as A


def lines(f, base, data):
    f.write(f"@{base:x}\n")
    f.writelines(row[::-1].tobytes().hex() + "\n" for row in data)


def write_resident(folder, t, mem):
    z = t.die
    for ch in range(2):
        with (folder / f"hbm{ch}.hex").open("w") as f:
            lines(f, 0, np.zeros((1, 256), np.uint8))
            n = len(t.kinds) * t.consts["nr"] * sum(t.shape_e["beats"])
            if n:
                at = z.ring_words + np.arange(n)
                loc = z.block(z.ports - 1 - ch, at // 16) * 16 + at % 16
                lines(f, z.ring_words, mem.half[0, 0].reshape(-1, 256)[loc])


class Engine:
    def __init__(self, exe, folder, t, mem, seed):
        self.exe = Path(exe).resolve(strict=True)
        self.seed, self.site, self.t = seed, A.Site(), t
        self.folder = Path(folder).resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "runs.log").write_text("")
        self.layers = self.quarters = 0
        self.const = None
        self.stream = {}
        # tb_eng uses the same addressing as the DMA and one file for both channels.
        with (self.folder / "flash.hex").open("w") as f:
            for ch in range(2):
                data = mem.flash[0, ch].transpose(1, 0, 2).reshape(-1, 64)
                assert len(data) <= 1 << 19
                lines(f, ch << 19, data)
        write_resident(self.folder, t, mem)

    def collect(self, tr):
        if not (tr.act or tr.cho):
            return
        key = tr.step, self.t.entries[tr.no]["layer"]
        acts, choices = self.stream.setdefault(key, ([], []))
        x = tr.node[1]
        for a in tr.act:
            assert a.codes.shape == (128,) and a.scales.shape == (8,)
            data = 0
            for i in range(8):
                group = sum(int(c) << (4 * j) for j, c in enumerate(a.codes[16 * i : 16 * i + 16]))
                data |= (group | int(a.scales[i]) << 64) << (72 * i)
            acts.append((x, 0, A.word("ACT", 1, 2, extra=data >> 512, data=data & ((1 << 512) - 1), word=a.word)))
        for batch in tr.cho:
            choices.append((x, 1, A.word("CHO", 1, 2, data=sum(v << (64 * i) for i, v in enumerate(batch)))))

    def run(self, tr, fields, writes):
        key = tr.step, self.t.entries[tr.no]["layer"]
        acts, choices = self.stream.pop(key)
        assert acts and choices and self.const is not None and not fields["wait_val"]
        words = [(0, 4, self.const), (0, 2, A.word("REC", 1, 2, queue=0, data=int.from_bytes(tr.rec, "little")))]
        with (self.folder / "send.txt").open("w") as f:
            for src, place, word in [*words, *acts, *choices]:
                f.write(f"{src} {place} 0 0 0 {word:0159x}\n")
        cmd = [
            str(self.exe),
            f"+work={self.folder}",
            f"+seed={self.seed}",
            f"+verilator+seed+{self.seed}",
            "+verilator+rand+reset+2",
            "+tr=100",
            "+adds=1",
            "+max=400000",
        ]
        result = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
        with (self.folder / "runs.log").open("a") as log:
            log.write(f"step={tr.step} layer={key[1]}\n" + result.stdout)
        if result.returncode or "END cycles" not in result.stdout or "%Error" in result.stdout:
            raise RuntimeError(f"engine failed at step,layer={key}\n{result.stdout[-1300:]}")
        return self.consume(tr, fields, writes, key, acts, choices)

    def consume(self, tr, fields, writes, key, acts, choices, history=None):
        # Verify adapter addresses, data, credits, ACKs and ADD after the final write.
        want = {(d, h, a + i // 64): b[i : i + 64].tobytes() for d, h, a, b in writes for i in range(0, len(b), 64)}
        # A continuously running engine retains its collector cursors. Check
        # the complete log in that case, using only new packets for this layer.
        layers, offset = ([], 0) if history is None else (history, self.consumed)
        layers.append(dict(f=fields, want=want))
        judge = A.Judge(self.site, layers)
        packets = []
        for line in (self.folder / "log.txt").read_text().splitlines():
            when, way, word = line.split(maxsplit=2)
            assert way in ("O", "I"), line
            packets.append((int(when), way, int(word, 16)))
        judge.run(packets)
        assert not judge.wrong, judge.wrong[:3]
        assert judge.quarters == sum(len(layer["want"]) for layer in layers)
        self.consumed = len(packets)
        packets = packets[offset:]
        results = []
        got = {}
        for _, way, word in packets:
            if way != "O":
                continue
            kind, h, addr, extra, data = A.split(word)
            if kind == "HWQ":
                results.append(word)
                port = h["xm"].bit_length() - 2
                quarter = A.fields(A.R.EXTRA["HWQ"], extra)["quarter"]
                block = int(self.t.die.block(port, addr["word"] >> 4))
                unit = (block << 6) + ((addr["word"] & 15) << 2) + quarter
                assert unit not in got
                got[unit] = data.to_bytes(64, "little")
        if trace := os.environ.get("DIE_PACKETS"):
            with Path(trace).open("a" if self.layers else "w") as stream:
                for _, _, word in [*acts, *choices]:
                    stream.write(f"{tr.step} {key[1]} 0 {word:0159x}\n")
                for word in results:
                    stream.write(f"{tr.step} {key[1]} 1 {word:0159x}\n")
        self.layers += 1
        self.quarters += len(got)
        # Subsequent vector operations consume bytes from the RTL packets.
        return [
            (d, h, a, np.frombuffer(b"".join(got[a + i // 64] for i in range(0, len(b), 64)), np.uint8)) for d, h, a, b in writes
        ]
