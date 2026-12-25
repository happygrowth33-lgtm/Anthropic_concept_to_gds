from cover import *
for name, a in (("M3, a chosen list for every token and key/value head", (64, 4, 4, 32, 2, 2, 1, 1, 4, 0, 256, True)), ("V4.1-Flash, chosen entries, one key/value head, 6 tokens", (64, 1, 6, 16, 2, 4, 1, 1, 16, 0, 1024, True))):
    n, u = attention(*a); print(f"{name}: {n} records, {100 * u:.0f} % of the rows in use")
