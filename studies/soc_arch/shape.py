"""How the tiles are shared among the tokens: fixed clusters of 22 tiles for 128 tokens, or an array of 8 x 6 per half cut to fit; one or two copies of the fixed weights."""
from final import *
def fixed(tok, groups=8):                                               # every group of tiles has its own 128 rows of tokens
    per = tok / groups
    return per / (128 * math.ceil(per / 128))
def cut(tok, tiles=48):                                                 # a half cuts its tiles into as many equal sets as there are blocks of 128 tokens
    g = math.ceil(tok / 128)
    if g > tiles: return tok / (128 * g)
    return tok / (128 * g) * (tiles // g) * g / tiles
A = {**G, "f8": 2.5 * 96 / 90}
if __name__ == "__main__":
    print({t: (round(fixed(t), 2), round(cut(t, 44), 2), round(cut(t), 2)) for t in (1024, 768, 640, 512, 384, 288, 256, 200, 128, 100)})
    table({
        "G, 88 tiles, 8 fixed clusters": ({**G, "fill": fixed},),
        "88 tiles, 44 per half cut to fit": ({**G, "fill": lambda t: cut(t, 44)},),
        "96 tiles, 48 per half cut to fit": ({**A, "fill": cut},),
        "the same, two copies of the fixed weights": ({**A, "fill": cut, "copies": 2},),
        "the same, four copies": ({**A, "fill": cut, "copies": 4},),
        "the same, HBM 4 KiB only": ({**A, "fill": cut, "grain": "block"},),
    }, (G,), show=6)
