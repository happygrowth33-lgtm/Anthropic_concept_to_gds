"""Rules of our own that run beside the kit's unchanged deck: statements of the kit that can never find anything, as they were meant.

M5.S.3, M5.S.4, M7.S.3, M7.S.4 (ends of wires on neighbouring tracks) grow the wires along their length; M4 and M6 show the meaning:
across it, so that neighbours melt together and only the ends face each other. GATE.S.2 asks whether a gate grown by 55 nm touches a
gate, and it always touches itself. The distance rules of M1 to M3 leave out markers at short edges; nothing may be nearer than 18 nm.
"""
from klayout_drc import nm, projection


def drc(deck):
    for number, m in ((50, "M5"), (70, "M7")):
        wire = deck.input(number); plain = wire.space(nm(40), projection).edges().with_angle(0); wide = wire.sized(nm(48), 0)
        for rule, ends in ((3, wide.space(nm(40), projection)), (4, wide.notch(nm(40), projection))):
            ends.edges().with_angle(0).not_(plain).and_(wire).output(f"OWN.{m}.S.{rule}", f"{m}.S.{rule} as meant : Min. vertical tip-to-tip spacing between two {m} on adjacent tracks : 40nm")
    for number, m in ((19, "M1"), (20, "M2"), (30, "M3")):
        deck.input(number).space(nm(18), projection).output(f"OWN.{m}.S.0", f"Min. spacing between any two {m} : 18nm")
    gate, cut, sram = deck.input(7), deck.input(10), deck.input(99)
    near = gate.space(nm(54.25), projection).with_angle(90).polygons()
    gate.not_(cut).not_(sram).not_interacting(near).output("OWN.GATE.S.2", "GATE.S.2 as meant : Every GATE (not cut by GCUT, not in SRAMDRC) has another GATE within 54 nm along the horizontal axis")
