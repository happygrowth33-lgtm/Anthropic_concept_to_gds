"""The chosen configuration G against the alternatives, and what the engine must hold and carry for every model."""
from decide import *
G = {**F, "scans": "fp8", "keyrows": True, "m4_index": False, "exp_pipes": 1.0, "grain": "pair", "feed": 11.2}     # what the brief builds: 88 tiles, 24 clusters, scans on the FP8 tiles, one score per cycle and 4 rows, HBM pieces of 512 bytes, one mesh plane of 2,048 bits
if __name__ == "__main__":
    print("G against changes of G")
    table({
        "study's proposal with 33 index units (ideal net)": (STUDY,),
        "G, single bursts of every pseudo-channel": ({**G, "grain": "pc"},),
        "G, HBM in 4 KiB blocks only (port of today)": ({**G, "grain": "block"},),
        "G, mesh of 1,024 bits (5.5 TB/s into the tiles)": ({**G, "feed": 5.5},),
        "G, ideal net": ({**G, "feed": None},),
        "G, exponential unit without limit": ({**G, "exp_pipes": 8.0},),
        "G, one list per tile": ({**G, "streams": 1},),
        "G, two lists per tile": ({**G, "streams": 2},),
        "G, 32 vector clusters": ({**G, "lanes": 512},),
        "G, 16 vector clusters": ({**G, "lanes": 256},),
        "G, not joined": ({**G, "joined": False},),
        "G, ring not first": ({**G, "rule": "half"},),
        "G, 20 us fixed per layer instead of 10": ({**G, "fixed_us": 20.0},),
        "G, 5 us": ({**G, "fixed_us": 5.0},),
        "G, softmax and states on the vector unit, no general mode": ({**G, "soft": 8, "state_vec": True},),
        "G, FP8 tiles x 2": ({**G, "f8": 2 * G["f8"]},),
        "G, keys and values in 4 bits": ({**G, "kv4": True},),
    }, (G,), show=5)
