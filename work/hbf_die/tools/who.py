import random, hashlib, sys
def seed_of(full, base): return base + int(hashlib.sha1(full.encode()).hexdigest(), 16)
def stack(n, base):
    rng = random.Random(seed_of("test_die_stack.test_stack", base))
    rng.choice([2500, 3123, 5000]); half = [rng.randint(490, 510) for _ in range(n)]
    mark = [rng.getrandbits(32) for _ in range(n)]
    who = dict(zip(rng.sample(list(range(n)), min(3, n - 1)), rng.sample(range(3), 3)))
    return half, who
if __name__ == "__main__":
    n, a, b = map(int, sys.argv[1:4])
    for s in range(a, b + 1): print(s, *stack(n, s))
