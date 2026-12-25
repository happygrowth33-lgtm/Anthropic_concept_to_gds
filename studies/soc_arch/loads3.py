"""As loads2.py, with the line of the mesh that feeds a set of tiles as a further limit: products with groups send other numbers to every tile."""
from loads import *
def cyc(m, o, k, port, line, halves=4):
    ideal = real = 0.0
    for i, per, outs, g in products(m, o):
        comp = per / 64 * outs / k
        if g == 1:
            load = 128 * i / min(port, line)                            # one copy for all tiles of the set
        else:
            load = max(128 * per * max(1, g / k) / port, 128 * i / halves / line)
        ideal, real = ideal + comp, real + max(load, comp)
    return ideal, real
def factor(port, line):
    memo = {}
    def f(m, o, tok):
        g = math.ceil(tok / 128)
        k = max(1, 192 // g)
        key = (m["file"], repr(o), k)
        if key not in memo:
            i, r = cyc(m, o, k, port, line * max(1, 8 // max(1, g)) if False else line)
            memo[key] = r / i if i else 1.0
        return memo[key]
    return f
if __name__ == "__main__":
    table({
        "port 64, line 64 bytes per cycle (second plane)": ({**C, "mat": factor(64, 64)},),
        "port 64, line 256 (memory plane)": ({**C, "mat": factor(64, 256)},),
        "port 128, line 128": ({**C, "mat": factor(128, 128)},),
        "port 128, line 256": ({**C, "mat": factor(128, 256)},),
        "port 256, line 256": ({**C, "mat": factor(256, 256)},),
    }, (C,), show=8)
