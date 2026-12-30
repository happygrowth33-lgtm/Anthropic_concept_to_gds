"""Cocotb mailbox for the package's clocked arithmetic slices."""
from collections import Counter
import struct

from cocotb.task import resume
from cocotb.triggers import Timer, ValueChange, with_timeout
import numpy as np

from kernels import Kernels


def padded(raw):
    return raw + bytes(-len(raw) % 256)


class Clocked(Kernels):
    """Reuse the operand codecs. No separate Verilator processes run in this mode."""

    def __init__(self, hub):
        self.hub = hub
        self.totals = Counter()
        self.die = 0
        self.counts = [0, 0]
        self.memory = [0, 0]
        self.wide_out = self.wide_in = 0
        self.calls = [Counter(), Counter()]

    def bind(self, play):
        self.play = play

    def close(self):
        pass

    async def exchange(self, die, op, args, data, nbytes):
        """One ordered request. Each input array starts at a 256-byte word."""
        hub = self.hub
        assert die in (0, 1) and len(args) <= 6
        raw = b"".join(padded(a) for a in data)
        ni, no = 1 + len(raw)//256, (nbytes+255)//256
        assert 2 <= ni <= 2048 and 1 <= no <= 512
        request = [op, ni, no, *args]
        header = struct.pack(f"<{len(request)}I", *request)
        job = sum(self.counts)+1
        assert int(hub.complete.value) == int(hub.post.value) == job-1
        hub.inbuf[0].value = int.from_bytes(header, "little")
        for i in range(ni-1):
            hub.inbuf[i+1].value = int.from_bytes(raw[256*i:256*(i+1)], "little")
        hub.remote.value = die
        hub.post.value = job
        try:
            await with_timeout(ValueChange(hub.complete), 100_000, "ns")
        except TimeoutError as e:
            raise AssertionError(f"clocked job {job} stalled, die={die} op={op} args={args}") from e
        # Allow nonblocking writes into the response array to settle.
        await Timer(1, "ps")
        assert int(hub.complete.value) == job
        self.counts[die] += 1
        if die:
            self.wide_out += ni
            self.wide_in += no
        return b"".join(int(hub.outbuf[i].value).to_bytes(256, "little") for i in range(no))[:nbytes]

    @resume
    async def submit(self, module, args, data, size):
        self.die = int(self.play.t.entries[self.play.no]["layer"] == 1)
        op = {"attn_tile": 1, "norm_rope_unit": 2, "router_top4": 3, "route6": 4}[module]
        raw = [a.tobytes() for a in data]
        n = size
        if op == 1:
            att, rows, beats, outputs, c, k = args
            assert rows <= 8 and 0 < beats <= 128 and rows*beats <= 256
            assert not att or (len(raw[1]) == outputs and 0 < outputs <= 256)
            assert len(raw[-1]) % 4096 == 0
            self.memory[self.die] += len(raw[-1])//256
        elif op == 2:
            rows, length = args[:2]
            assert length % 16 == 0 and length*rows <= 4096
            # One 128-bit slot for each 72-bit FP4 result.
            codes = rows*length
            offset = (codes+255)//256*256
            n = offset + codes
        else:
            assert 1 <= args[0] <= 4
        out = await self.exchange(self.die, op, args, raw, n)
        if op == 2:
            fp4 = np.frombuffer(out, np.uint8, offset=offset).reshape(-1, 16)[:, :9]
            out = out[:codes] + fp4.tobytes()
        assert len(out) == size
        self.totals[module] += 1
        self.calls[self.die][module] += 1
        return out

    async def forward(self, packet):
        """Deliver a 634-bit control record to the remote service endpoint."""
        word = packet.to_bytes(80, "little")
        received = await self.exchange(1, 0, [], [word], 80)
        assert received == word
        self.calls[1]["record"] += 1
        return int.from_bytes(received, "little")

    def check(self, logger, model):
        hub = self.hub
        for die in range(2):
            assert self.counts[die] == sum(self.calls[die].values()) == int(getattr(hub, f"jobs{die}").value)
            assert self.memory[die] == int(getattr(hub, f"hreads{die}").value) > 0
            for key in ("attn_tile", "norm_rope_unit", "router_top4" if model=="demo_a" else "route6"):
                assert self.calls[die][key] > 0, (die, key, self.calls)
            logger.info(f"CLOCKED die={die} jobs={self.counts[die]} hbm_words={self.memory[die]} calls={dict(self.calls[die])} PASS")
        assert int(hub.wide_out.value) == self.wide_out > 0
        assert int(hub.wide_in.value) == self.wide_in > 0
        logger.info(f"WIDE request_words={self.wide_out} reply_words={self.wide_in} PASS")
