"""Field of wires between two macros of the die that stand one above the other with 8.64 um between them.

The same nets leave both edges on M5, at places that differ by some um. Each net comes down on M5, goes sideways on M4, goes on
down on M3, and is back on M5 at the lower edge. M5 above and M3 below never meet, so the nets may have any order; two wires
only must not share a track of M4. That is all the "routing" there is: a macro with new pin places needs no new layout beside it.
Only every second track of M4 is used, which keeps clear of the rules for wires on neighbouring tracks.
"""
import klayout.db as db

HEIGHT = 8.64
M3, V3, M4, V4, M5 = (30, 35, 40, 45, 50)       # GDS layers of the kit
LOW = (0.300, 0.396)                            # the two rows of vias at the lower edge, for pins on neighbouring tracks
FIRST, STEP = 0.636, 0.096                      # lowest track of the turns


def jog(ly, name, width, upper, lower, height=HEIGHT, layer=M5):
    """New cell <name>; upper, lower: {net: x of the pin in um}. Returns the cell and the number of tracks used."""
    assert upper.keys() == lower.keys(), sorted(upper.keys() ^ lower.keys())[:5]
    cell = ly.create_cell(name)
    sh = {l: cell.shapes(ly.layer(l, 0)) for l in (M3, V3, M4, V4, M5)}

    def box(l, x, y, hx, hy, x2=None, y2=None):
        sh[l].insert(db.DBox(x - hx, y - hy, (x if x2 is None else x2) + hx, (y if y2 is None else y2) + hy))
    ends, used = [], 0                          # right end of the last wire on each track
    for n in sorted(upper, key=lambda n: min(upper[n], lower[n])):
        a, b = upper[n], lower[n]
        if abs(a - b) < 0.0005:
            sh[M5].insert(db.DBox(a - 0.012, 0, a + 0.012, height)); continue
        l, r = min(a, b) - 0.023, max(a, b) + 0.023
        t = next((k for k, e in enumerate(ends) if e + 0.048 < l), len(ends))
        if t == len(ends): ends.append(r)
        ends[t] = r
        y = FIRST + STEP * t
        box(M4, min(a, b), y, 0.023, 0.012, x2=max(a, b))
        box(M5, a, y, 0.012, 0.023); sh[M5].insert(db.DBox(a - 0.012, y - 0.023, a + 0.012, height))
        box(V4, a, y, 0.012, 0.012); box(V3, b, y, 0.009, 0.012)
        q = LOW[round((b - 0.012) / 0.048) % 2]
        sh[M3].insert(db.DBox(b - 0.009, q - 0.017, b + 0.009, y + 0.017))
        box(V3, b, q, 0.009, 0.012); box(M4, b, q, 0.023, 0.012); box(V4, b, q, 0.012, 0.012)
        sh[M5].insert(db.DBox(b - 0.012, 0, b + 0.012, q + 0.023))
    used = len(ends)
    assert FIRST + STEP * used < height - 0.2, f"{name}: {used} tracks do not fit"
    cell.shapes(ly.layer(235, 0)).insert(db.DBox(0, 0, width, height))
    return cell, used


if __name__ == "__main__":                      # trial: the two fields of a strip with shifts of some um
    import geo
    ly = db.Layout(); ly.dbu = 0.001
    top = ly.create_cell("trial")
    for i, pins in enumerate(geo.planned_strip()):
        # odd and even shifts of up to 3.7 um that change along the edge
        order = sorted(pins, key=pins.get)
        other, last = {}, 0
        for k, n in enumerate(order):
            last = max(last + 1, round((pins[n] - 0.012) / 0.048) + (77 * k) // len(order) - (38 if i and k > 40 else 0))
            other[n] = round(0.012 + 0.048 * last, 3)
        c, k = jog(ly, f"jog_{i}", geo.STRIP_W, pins, other)
        far = max(abs(pins[n] - other[n]) for n in pins)
        print(f"jog_{i}: {len(pins)} nets, largest shift {far:.1f} um, {k} of {int((HEIGHT - 0.2 - FIRST) / STEP)} tracks")
        top.insert(db.DCellInstArray(c.cell_index(), db.DTrans(0, i * 20)))
    ly.write(str(geo.LAY / "die/trial_jog.gds.gz"))
