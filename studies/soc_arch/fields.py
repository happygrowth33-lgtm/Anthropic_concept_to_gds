"""How many fields a request packet carries when a chain asks for chosen pieces in groups of eight: ports at random (16 of a half, two rows of eight columns), one field per column in a packet."""
import random
from collections import Counter
rnd = random.Random(3); N = 20000; pk = 0
for _ in range(N):
    c = Counter(rnd.randrange(16) for _ in range(8))
    pk += sum(max((c[r * 8 + x] for x in range(8)), default=0) for r in (0, 1))
f = 8 * N / pk
print(f"groups of 8: {f:.2f} fields per packet; busiest line of a row at 16 pieces per 9 ns: {16 / 9 / f / 2 * .5 * (1 - .5 ** f):.2f} of a line (one field per packet: {16 / 9 / 2 * .5 * .5:.2f})")
