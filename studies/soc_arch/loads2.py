"""What the load of the operands costs in tokens per second: matrix products one after the other over all tiles of a set, load hidden behind the product before (two banks)."""
from loads import *
from functools import lru_cache
def factor(W, best=False):
    memo = {}
    def f(m, o, tok):
        g = math.ceil(tok / 128)
        k = max(1, 192 // g)
        key = (m["file"], repr(o), k)
        if key not in memo:
            i, r = cycles(m, o, k, W, best)
            memo[key] = r / i if i else 1.0
        return memo[key]
    return f
if __name__ == "__main__":
    table({
        "operands 64 bytes per cycle": ({**C, "mat": factor(64)},),
        "128 bytes": ({**C, "mat": factor(128)},),
        "256 bytes": ({**C, "mat": factor(256)},),
    }, (C,), show=8)
