"""python pictures.py: cuts the pictures of finished layouts to their outline, turns them so that the UCIe side is on the left,
and writes pic/<block>.webp at 2 pixels per um (large ones 1.4). build.py puts them into the page."""
import glob, os, sys
from PIL import Image
Image.MAX_IMAGE_PIXELS = None
S = "@ROOT@/lay/runs/"
F = {  # block: (run, width, height in um)
 "hbf_blk": ("hbf_blk_asap7_1000_cg_v3", 146.88, 518.4), "hbf_wr_ctl": ("hbf_wr_ctl_asap7_1000_cg_v2", 190.08, 241.92),
 "hbf_rd_dir": ("hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3", 86.4, 86.4), "hbf_rd_port": ("hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3", 105.84, 86.4),
 "hbf_ecc_dec": ("hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d1", 105.84, 237.6),
 "hbf_wr_dir": ("hbf_wr_dir_asap7_900_cg_hard_v4", 130.896, 70.2), "hbf_wr_pln": ("hbf_wr_pln_asap7_900_cg_hard", 74.304, 70.2),
 "hbf_die_aon": ("hbf_die_aon_asap7_5000_cg_hard", 30.24, 198.72),
 "pe_group_fp4": ("P/pe_group_fp4", 389.232, 743.04), "pe_row_fp4": ("P/pe_row_fp4", 92.016, 91.8), "fp8_row": ("P/fp8_row", 79.31, 79.31)}
if __name__ == "__main__":
    for name, (run, w, h) in F.items():
        if run[0] != "P" and not os.path.exists(f"{S}{run}/{name}.png"): print(name, "keeps its old picture"); continue
        im = Image.open(f"@ROOT@/dbg/pics/{name}.png" if run[0] == "P" else f"{S}{run}/{name}.png").convert("RGB")
        side = im.size[0]; s = side / max(w, h)
        c = im.crop((round((side - w * s) / 2), round((side - h * s) / 2), round((side + w * s) / 2), round((side + h * s) / 2))).rotate(90, expand=True)
        k = 2.2 if max(w, h) < 280 else 1.6 if max(w, h) < 600 else 1.3
        c = c.resize((round(h * k), round(w * k)), Image.BOX if s / k > 2.5 else Image.LANCZOS)
        c.save(f"pic/{name}.webp", quality=74, method=6); print(name, side, round(s, 2), "px/um", c.size, os.path.getsize(f"pic/{name}.webp") // 1024, "KB")
