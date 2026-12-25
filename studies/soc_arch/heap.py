"""List unit: two scores per cycle are compared with the smallest entry of the list; what is larger goes into the heap (one entry per 2 cycles, FIFO of 16 in front). Scores in random order (assumed) and in rising order (worst case)."""
import heapq, random
def run(n, k, order, seed=1, fifo=16):
    rnd = random.Random(seed); s = [rnd.random() for _ in range(n)]
    if order == "rising": s.sort()
    h, q, t, i, busy = [], [], 0, 0, 0
    while i < n or q or busy:
        if busy: busy -= 1
        elif q:
            x = q.pop(0)
            if len(h) < k: heapq.heappush(h, x)
            elif x > h[0]: heapq.heapreplace(h, x)
            busy = 1
        for _ in range(2):
            if i < n and len(q) < fifo:
                if len(h) < k or s[i] > h[0]: q.append(s[i])
                i += 1
        t += 1
    return t
for name, n, k in (("V4.1-Flash 114K, one key per 4 tokens, 512 kept", 28600, 513), ("V3.2 114K, a key per token, 2,048 kept", 114400, 2049), ("M4 294K, units of 16 tokens, 128 kept", 18400, 129), ("V4.1-Flash 8K", 2000, 513)):
    a = run(n, k, "random")
    print(f"{name}: {a} cycles for {n} scores, {a / (n / 2):.2f} of two per cycle; one key per 2 cycles for all would be {2 * n / (n / 2):.0f}; rising scores {run(n, k, 'rising') / (n / 2):.2f}")
