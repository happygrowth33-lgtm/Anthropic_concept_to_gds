"""Sums of the experts on their way to memory: both engine adapters of a die at once, words of 256 bytes in the order token, group, channel, at most `win` words open per adapter and port.
Own model in steps of one cycle of the chain: an adapter sends 32 bytes per cycle, stops at the first word whose port has no free place; the place comes back a round trip after the last quarter left. Addresses by the rule of section 6.1."""
import random, sys
sys.dont_write_bytecode = True
def port(b):                                                            # GF(16), x^4 = x + 1, as in addr.py
    p = 0
    for i in range(6, -1, -1): p = (p << 1 & 14) ^ (3 if p & 8 else 0) ^ (b >> 4 * i & 15)
    return p
def trip(half_e, far, half, p):                                         # cycles: 6 per hop, 7 for a gray link, 15 for the UCIe adapters, near link 30 registers each way (wires.py) and 4 beats
    ey, (tx, ty) = (4, 8)[half_e], ((p & 7) + 1, (5, 7, 0, 12)[(p >> 3) * 2 + half])
    way = 7 + 6 * (tx + abs(ey - ty)) if not far else 7 + 6 * (abs(ey - 6) + 8) + 7 + 15 + 7 + 6 * (9 - tx + abs(6 - ty))
    return 2 * way + (4 + 7 + 30 + 2 + 7 + 30 if p < 8 else 12)
def rate(tokens, dim, k, win, stacks=4, seed=1):
    rnd = random.Random(seed); line = -(-2 * dim // 256) * 4            # units of 64 bytes, whole words
    out = []
    for half_e in (0, 1):
        t, sent, open_ = 0.0, 0, {}
        for T in range(tokens):
            if rnd.random() < .75 ** k: continue                        # no expert of this stack chosen
            die, half, v = T >> 6 & 1, T >> 2 & 1, (T >> 3) << 2 | T & 3
            for w in range(line // 4):
                a = (1 << 24) + v * line * stacks + half_e * line + 4 * w
                key = die, half, port(a >> 6)
                q = open_.setdefault(key, [])
                if len(q) >= win: t = max(t, q.pop(0))
                t += 8; sent += 256; q.append(t + trip(half_e, die, half, key[2]))
        out.append(sent / t)
    return min(out)
if __name__ == "__main__":
    own = [trip(e, 0, h, p) for e in (0, 1) for h in (0, 1) for p in range(16)]; far = [trip(e, 1, h, p) for e in (0, 1) for h in (0, 1) for p in range(16)]
    print(f"round trip of a word: own die {sum(own) / len(own):.0f} cycles on average, {max(own)} at most; other die {sum(far) / len(far):.0f}, {max(far)}")
    for name, tok, dim, k in (("MiniMax M4", 1024, 7168, 4), ("DeepSeek-V4.1-Flash", 768, 5120, 6), ("GLM-5.4", 768, 6144, 8), ("short sums, 2,560 numbers", 1024, 2560, 8)):
        print(f"{name:26s}", ", ".join(f"{w} words {rate(tok, dim, k, w):.1f}" for w in (2, 4, 8, 12, 16)), "GB/s per stack")
    print("RAM of 70 words at 32 ports:", 32 * 70 * 2048 / 1e6, "Mbit =", round(32 * 70 * 2048 * .043 / 1e6, 2), "mm2; before 14 words:", round(32 * 14 * 2048 * .043 / 1e6, 2))
