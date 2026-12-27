"""Send the miniature expert streams through a pair of RTL UCIe adapters with forced retries."""

import os
from pathlib import Path

import adapter_ref as ref
from adapter_lib import FLIP, PARAMS, SLOTS, WORK, test, write_plan


def received(side):
    data, cancelled, _ = ref.load(f"{WORK}/out{side}.bin")
    result = []
    for row in data[cancelled == 0]:
        # Strip format 6 header and the two CRC fields. The test bridge puts
        # a two-bit count and a sequence number above the three packet slots.
        payload = int.from_bytes(row[2:126].tobytes() + row[128:254].tobytes(), "little")
        count = payload >> (3 * 634) & 3
        assert 1 <= count <= 3 and payload >> (3 * 634 + 2) == len(result) // 3
        result.extend((payload >> (k * 634)) & ((1 << 634) - 1) for k in range(count))
    return result


@test
async def package_streams(link):
    folder = Path(os.environ["PACKAGE_TRAFFIC"])
    streams = [[int(line, 16) for line in (folder / f"words_{s}.hex").read_text().splitlines()] for s in range(2)]
    counts = [(len(words) + 2) // 3 for words in streams]
    assert min(counts) > 32 and max(counts) <= 1 << PARAMS["TX_LG"]
    for side in range(2):
        write_plan(side, {12: (FLIP, 75 + side), counts[side] // 2: (FLIP, 1537 + side)})
    await link.reset(cfg_lat=8, plan_on=1, cfg_trdy_pm=100)
    link.set(log=1)
    await link.up()
    link.push(counts)
    await link.drain()
    counters = await link.quiet()
    await link.stop_log()
    ref.check_run(WORK, SLOTS, trdy=False)
    for side, words in enumerate(streams):
        assert received(1 - side) == words, f"package stream {side} changed"
        c = counters[side]
        assert c["crc"] >= 2 and c["replays"] >= 1, c
        link.dut._log.info("PACKAGE side %d sent %d packets in %d flits, CRC errors %d, replays %d PASS",
                           side, len(words), counts[side], c["crc"], c["replays"])
