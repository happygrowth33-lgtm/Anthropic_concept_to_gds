> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Bump map of the HBF base die (OCP HBF v0.7.0, figure 37, page 110; "initial, needs to be refined"), measured from the picture 25 Dec 03:25 UTC
View from below (dead bug), x along the 10.975 mm edge, y along 16 mm, origin in the middle of the die. Pixel scale 47.25 px/mm in x, 45.08 px/mm in y, so +-0.03 mm.
- The 16 UCIe modules stand at ONE 10.975 mm edge in FOUR groups of four, not side by side: x = -4.69..-3.12, -2.10..-0.52, +0.52..+2.11, +3.12..+4.69 mm (4 x 388.8 um each, gaps about 1.03 mm);
  y = 6.09..7.15 mm, that is 0.85 mm from the die edge (y = 8.0). Module 0 on the left, 15 on the right.
- Rest of the die: power bumps (VCC, VCCQ, VCCT, VPPH, VPPL, VSS) in stripes, 65 um pitch; gaps at y = 3.05..3.45 and -2.84..-3.59 mm; DA port at the opposite edge in the middle (x about -1.5..+1.5 mm, y about -7 mm).
Consequence for the NPU die: its HBF modules must stand opposite in the same four groups; edge used per stack 9.4 mm (groups) instead of 6.2 mm in one piece. Reach: 0.85 mm + gap between the dies + distance on the NPU side must stay below 2 mm.
