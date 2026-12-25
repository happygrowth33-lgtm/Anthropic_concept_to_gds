"""Reads what the die needs from the LEF of a macro: size, signal pins (one rectangle each) and power pins."""
import re
from types import SimpleNamespace


def pins(path):
    r = SimpleNamespace(name=None, width=0.0, height=0.0, pins={}, dirs={}, power={"VDD": [], "VSS": []})
    pin = layer = None; use = ""; rects = []; obs = False
    for l in open(path):
        w = l.split()
        if not w: continue
        if w[0] == "MACRO": r.name = w[1]
        elif w[0] == "SIZE" and pin is None: r.width, r.height = float(w[1]), float(w[3])
        elif w[0] == "OBS": obs = True
        elif obs: obs = not (w[0] == "END" and len(w) == 1)
        elif w[0] == "PIN": pin, rects, use = w[1], [], ""
        elif pin and w[0] == "DIRECTION": r.dirs[pin] = w[1]
        elif pin and w[0] == "USE": use = w[1]
        elif pin and w[0] == "LAYER": layer = w[1]
        elif pin and w[0] == "RECT": rects.append((layer, *map(float, w[-4 - (w[-1] == ";"):][:4])))
        elif pin and w[0] == "END" and len(w) > 1 and w[1] == pin:
            if pin in r.power: r.power[pin] = rects
            elif rects: r.pins[pin] = rects[0]
            pin = None
    return r
