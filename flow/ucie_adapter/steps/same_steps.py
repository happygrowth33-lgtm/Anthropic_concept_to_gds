

@test
async def same_steps(link):
    """the cycles of every bring-up, to compare RTL and netlist"""
    def times(tag):
        print("STEPS", tag, int(link.dut.cycle.value) - times.t0, link.get("state", 4), link.get("cause", 3), int(link.dut.num_mode.value), flush=True)
    async def one(tag, wait=6000, **cfg):
        await link.reset(**cfg)
        times.t0 = int(link.dut.cycle.value)
        await link.until(lambda: link.get("state", 4) == [ACTIVE, ACTIVE] or LINKERROR in link.get("state", 4), wait, step=1)
        times(tag)
    write_plan(0, {})
    write_plan(1, {})
    for s in range(2):
        write_sb_plan(s, {})
    for start, skew, sb_lat, slow in itertools.product((3, 1, 2, 0), (0, 7), (1, 100), (0, 60)):
        await one(f"start {start} skew {skew} sb_lat {sb_lat} slow {slow}", start=start, cfg_skew=skew, cfg_sb_lat=sb_lat, cfg_slow=slow)
    for sides, n in itertools.product((1, 2, 3), (1, 2)):
        for s in range(2):
            write_sb_plan(s, {OWN: (n if sides >> s & 1 else 0, GONE)})
        await one(f"vendor message of {sides} lost {n} times", plan_on=1, wait=12000)
        await one(f"vendor message of {sides} lost {n} times, again", plan_on=1, wait=12000)
    for side in range(2):
        write_sb_plan(side, {CAP: (1, PAIR + 64 + 5)})
        write_sb_plan(1 - side, {})
        await one(f"garbled capabilities of {side}", plan_on=1, wait=12000)
    for s in range(2):
        write_sb_plan(s, {})
