"""Future B (2-bit experts) as a 4-bit build: the circuits of the brief have no 2-bit weights."""
src = open("design.py").read()
exec(compile(src.split('if __name__ == "__main__":')[0], "design.py", "exec"))
m = [mf.load(f) for f in sorted((M / "models" / "future").glob("*.toml")) if "two" in f.name][0]
print(m["model"]["name"], m["moe"]["weight"], m["moe"].get("weight_run"))
print("2 bits", [(r["requests"], round(r["util"], 3), r["tok_s"]) for r in (best_run(m, c) for c in (8000, 114400, 294000))])
m["moe"]["weight_run"] = "fp4_32"
for k, L in m["layer"].items():
    if "moe" in L and ("weight" in L["moe"] or "weight_run" in L["moe"]): print("layer has its own", k, L["moe"])
print("4 bits", [(r["requests"], round(r["util"], 3), r["tok_s"]) for r in (best_run(m, c) for c in (8000, 114400, 294000))])
