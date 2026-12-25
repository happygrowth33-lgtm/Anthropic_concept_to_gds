"""Long links: how many beats or words must be allowed under way so that credits do not slow the link down, and what a link of 7/8 needs for bursts. 1 GHz; a crossing with Gray pointers costs 7 cycles (as in sums.py); registers every 0.8 mm (wires.py)."""
RING, NEAR, GRAY, RAM = 21, 30, 7, .043
t = 2 * (RING + GRAY)
print(f"ring link: a credit comes back after {t} cycles; 193 GB/s = {193.3 / 224:.2f} beats of 224 bytes per cycle, so {193.3 / 224 * t:.0f} beats; 16 places give {16 / t * 224:.0f} GB/s, 64 the full rate")
for wires, beats in ((264, 9), (520, 4)):
    s = beats + GRAY + NEAR + 2 + GRAY + NEAR
    print(f"near link, writes over {wires} wires: 'stored' comes back after {s} cycles, a word takes {beats}:", ", ".join(f"{n} words under way {min(256 / beats, n * 256 / s):.1f} GB/s" for n in (4, 8, 16, 32)))
print(f"near link, blocks: 32 blocks of the read buffer cover {32 * 4096 / 200:.0f} cycles at 200 GB/s; the way takes {2 * (NEAR + GRAY)} of them")
print(f"bursts: 512 open words that come one per cycle leave over a link of 7 words in 8 beats: {512 // 8} words wait at most; the HBM gives at most 200 GB/s for longer (measured, setting slow), less than 224")
print(f"tile_out, own die: 32 ports with one place each, 164 cycles for a place: a word every {164 / 32:.1f} cycles; a job makes one every `beats` cycles")
print(f"RAM per die: ring ends 64 beats + 64 words {32 * 64 * (1852 + 2048) * RAM / 1e6:.2f} mm2; near ends 32 words + 64 words {16 * (32 * 2080 + 64 * 2054) * RAM / 1e6:.2f} mm2")
hw = lambda near: 16 * 2 * 1852 + 8 * near
for n, near in (("near link up 264, down 2,048", 291 + 2062), ("up 520, down 2,048", 555 + 2062), ("up 520, down 1,792", 555 + 1808)):
    print(f"{n}: {near} wires; below the FP4 block {hw(near)} wires = {100 * hw(near) / 5.094 / 25815:.1f} % of the tracks; channel of the near ports of 1.5 mm {100 * (8 * near + 2 * 634) / 24576 / 1.5:.0f} %; if the array takes 1.02 mm more: {100 * hw(near) / 4.078 / 25815:.0f} %")
