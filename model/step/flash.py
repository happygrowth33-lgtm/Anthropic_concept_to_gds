"""What the flash has to do besides reading experts: write blocks again before too many reads disturb them, and take in new keys and values.

A page that is being programmed keeps its plane busy for 75 us, an erase for 3 ms, and a stream that goes over all planes stands still behind one busy
plane (docs/design/hbf_die_errata.md, T3). So these writes need a plan:
  pause    they go where the flash has nothing to read: before the first layer of a step, and in every other layer once the ring is full. Where a little time
           is missing for one more round of programs the stream waits for it; what is left then stops the stream before the first layer. Erases, 3 ms on up to
           16 planes, belong before the first layer too; one that is longer than that pause is not counted (0.3 % at most with DeepSeek-V4.1-Flash)
  spread   every layer leaves a group of planes out; there blocks are written again while the other planes read
Without a plan they come at any moment, unplanned() below.
"""
import math

YEAR = 365.25 * 86400e6                                                 # us


def duties(p, read, new=0.0):
    """Pages to program and blocks to erase in a channel per step. read: pages it reads, new: pages of keys and values that it takes in."""
    return read * p.block / p.reads + new, read / p.reads + new / p.block


def busy(p, pages, blocks):
    """us of a plane that these writes take, all of a channel's together."""
    return pages * p.program + blocks * p.erase


def held(p, pages, blocks):
    """us that the stream of a channel stands still for them: some pages and some erases at a time, on different planes."""
    return max(pages * p.program / min(p.units, p.planes), blocks * p.erase / min(p.erases, p.planes), busy(p, pages, blocks) / p.planes)


def life(p, us):
    """Years until the blocks with experts have had all their writes, if they are written again in the same place; every page is read once per step."""
    return p.cycles * p.reads / p.block * us / YEAR


def lasting(p, years):
    """TB/s of a stack that can be read all the time if the flash is to last for `years` and the writes take turns through all of it."""
    return p.cycles * p.reads / p.block * p.flash_gb / p.flash / (years * YEAR) * 1e3


def unplanned(us, load, channels=1):
    """Step time if the writes start at any moment: the stream moves only while none is under way. load: us of writes per channel and step.
    One channel by itself, or all channels of a layer that wait for each other: us = T exp(-load channels / T)."""
    if load <= 0:
        return us
    low, high = us, us + load * channels + 1e3
    while high * math.exp(-load * channels / high) < us:
        high *= 2
    for _ in range(100):
        mid = (low + high) / 2
        low, high = (mid, high) if mid * math.exp(-load * channels / mid) < us else (low, mid)
    return high
