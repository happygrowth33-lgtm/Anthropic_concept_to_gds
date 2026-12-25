#!/usr/bin/env python3
"""Writes rules/gen/ from the rule files. Nobody changes these files by hand.

  python rules/gen.py            writes them
  python rules/gen.py --check    names every file that is not what the rules of today give; exit code 1

  hbf_rules_pkg.sv    constants, codes and registers for circuits and benches in SystemVerilog
  hbf_rules_bind.sv   the rules of kind `invariant` as assertions, bound to the modules that they speak of
  hbf_rules.py        the same numbers for benches and models in Python
  rules.md            all rules for people: codes and registers written out, deviations from the specification, open questions
The hand-written tables of today stay; rules/check.py compares them with the same rules.
"""
import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / "ontology")]
from stored import code                                                 # noqa: E402

HEAD = "Written by rules/gen.py from rules/*.toml. Changes belong there, not here."
PARTS = {"hbf": "HBF base die", "link": "UCIe link", "npu": "NPU"}


def digest_of(files):
    """Of source files, without their comments: what an answer rests on."""
    return hashlib.sha256("\n".join(code((ROOT / f).read_text(), Path(f).suffix) for f in sorted(files)).encode()).hexdigest()[:12]


def wrap(text, front, width=150):
    """A long text as lines that begin with `front`."""
    out, line = [], ""
    for w in text.split():
        if len(front) + len(line) + len(w) + 1 > width:
            out, line = out + [front + line], w
        else:
            line = f"{line} {w}".strip()
    return out + [front + line]


def codes_width(r):
    return max(1, *(int(c).bit_length() for c in [*r["codes"].values(), *r.get("reserved", []), *r.get("vendor", [])]))


def registers(rules):
    from check import Register
    return [(r, Register(r, rules)) for r in rules if "fields" in r]


# ------------------------------------------------------------------------------------------- SystemVerilog
def package(rules):
    out = [f"// {HEAD}", "`default_nettype none", "package hbf_rules_pkg;"]
    for part, title in PARTS.items():
        out += ["", f"    // {'=' * 40} {title}"]
        for r in (r for r in rules if r["part"] == part and r["kind"] == "const"):
            n, v = r["id"].upper(), r["value"]
            what = f"{r['text']} [{r['source']}]"
            if isinstance(v, float):
                out += wrap(f"{n} = {v} {r.get('unit', '')}: not a whole number, only in hbf_rules.py. {what}", "    // ")
                continue
            out += wrap(what, "    // ")
            out.append(f"    localparam int {n} = {v};" if v < 1 << 31 else f"    localparam logic [63:0] {n} = 64'd{v};")
        for r in (r for r in rules if r["part"] == part and "codes" in r):
            w = codes_width(r)
            out += ["", *wrap(f"{r['text']} [{r['source']}]", "    // ")]
            out += [f"    localparam logic [{w - 1}:0] {r['id'].upper()}_{k.upper()} = {w}'h{v:X};" for k, v in r["codes"].items()]
    out += ["", "    // Registers: offset, bits that can be written, value after a reset and the bits of it that are known then"]
    for r, g in registers(rules):
        n, w = ("AON_" if r.get("space") == "aon" else "REG_") + r["name"], 8 * r["bytes"]
        out += [f"    localparam logic [11:0] {n} = 12'h{r['offset']:03X};"]
        out += [f"    localparam logic [{w - 1}:0] {n}_{k} = {w}'h{v:X};" for k, v in (("RW", g.rw), ("RESET", g.reset), ("KNOWN", (1 << w) - 1 & ~g.state))]
    return "\n".join(out + ["endpackage", "`default_nettype wire", ""])


CHECKERS = '''
// `when_` now means `then_` AFTER cycles later, unless a reset lies between
module rule_check #(parameter ID = "", parameter int AFTER = 0) (input wire clk, input wire off, input wire when_, input wire then_);
    logic due;                                  // the rule has something to say in this cycle
    generate
        if (AFTER == 0) begin : g_now
            assign due = when_ && !off;
        end else begin : g_later
            logic [AFTER:1] was;
            initial was = '0;
            always_ff @(posedge clk) was <= off ? '0 : AFTER'({was, when_});
            assign due = was[AFTER] && !off;
        end
    endgenerate
    rule_count #(.ID(ID)) u_count (.clk(clk), .due(due), .good(then_));
endmodule

// `v` stays as it is as long as `hold` is true, unless `free`
module rule_keep #(parameter ID = "", parameter int W = 1) (input wire clk, input wire off, input wire hold, input wire free, input wire [W-1:0] v);
    logic         held;
    logic [W-1:0] was;
    initial held = 1'b0;
    always_ff @(posedge clk) begin
        held <= hold && !free && !off;
        was  <= v;
    end
    rule_count #(.ID(ID)) u_count (.clk(clk), .due(held && !off && !free), .good(v == was));
endmodule

// A rule that never had anything to say has proved nothing: in a simulation its last line tells how often it was asked and how often it was broken.
module rule_count #(parameter ID = "") (input wire clk, input wire due, input wire good);
`ifdef FORMAL
    always @(posedge clk) if (due) assert (good);
`else
    int unsigned seen, broken;
    initial begin
        seen   = 0;
        broken = 0;
    end
    always @(posedge clk) if (due) begin
        seen <= seen + 1;
        if (!good) begin
            broken <= broken + 1;
            if (broken < 3) $display("RULE %s is broken at %0t in %m", ID, $time);
        end
`ifndef RULES_GO_ON
        a_rule: assert (good) else $error("rule %s is broken", ID);
`endif
    end
    final $display("RULE %s %0d %0d", ID, seen, broken);
`endif
endmodule
'''


def modules(rules):
    """Module -> its invariants."""
    out = {}
    for r in rules:
        if r["kind"] == "invariant":
            out.setdefault(r["module"], []).append(r)
    return out


def bind(rules):
    out = [f"// {HEAD}",
           "// The rules of kind `invariant` as assertions. Compile this file behind the modules. A module that is not in the build is left out with the",
           "// macro WITHOUT_<MODULE>; without it the tool stops, so that no rule gets lost in silence. With FORMAL the file has only what a proof needs;",
           "// with RULES_GO_ON a simulation counts broken rules and goes on (rules/run.py does it so and fails at the end).",
           "`default_nettype none",
           "/* verilator lint_off DECLFILENAME */", "/* verilator lint_off MULTITOP */", "/* verilator lint_off SYNCASYNCNET */", "/* verilator lint_off UNUSEDSIGNAL */", CHECKERS]
    for m, rows in modules(rules).items():
        out += [f"`ifndef WITHOUT_{m.upper()}"]
        for r in rows:
            out += wrap(f"{r['text']} [{r['source']}]", "// ")
            ports = range(4) if "{p}" in "".join(str(r.get(k, "")) for k in ("when", "then", "hold", "keep", "unless")) else [None]
            off = f"!{r.get('reset', 'rst_n')}" if r.get("reset", "rst_n") else "1'b0"
            for p in ports:
                at = lambda k: r[k].replace("{p}", str(p))                                      # noqa: E731, B023
                name, clk = f"r_{r['id']}" + (f"_{p}" if p is not None else ""), r.get("clock", "clk")
                if "keep" in r:
                    out.append(f"bind {m} rule_keep #(.ID(\"{r['id']}\"), .W($bits({at('keep')}))) {name} (.clk({clk}), .off({off}), .hold({at('hold')}), "
                               f".free({at('unless') if 'unless' in r else chr(49) + chr(39) + 'b0'}), .v({at('keep')}));")
                else:
                    out.append(f"bind {m} rule_check #(.ID(\"{r['id']}\"), .AFTER({r.get('after', 0)})) {name} (.clk({clk}), .off({off}), .when_({at('when')}), .then_({at('then')}));")
        out += ["`endif", ""]
    return "\n".join(out + ["/* verilator lint_on UNUSEDSIGNAL */", "/* verilator lint_on SYNCASYNCNET */", "/* verilator lint_on MULTITOP */", "/* verilator lint_on DECLFILENAME */",
                            "`default_nettype wire", ""])


# ------------------------------------------------------------------------------------------- Python
def python(rules):
    out = [f'"""Constants, codes, registers and bounds. {HEAD}"""']
    for part, title in PARTS.items():
        rows = [r for r in rules if r["part"] == part]
        out += ["", f"# {'=' * 40} {title}"]
        for r in (r for r in rows if r["kind"] == "const"):
            v = f"0x{r['value']:X}" if r["id"] in ("table_magic", "reset_key", "admin_id", "crc_polynomial") else repr(r["value"])
            out.append(f"{r['id'].upper()} = {v}".ljust(44) + f"  # {r.get('unit', '')}{'; ' if r.get('unit') else ''}{r['source']}")
        for r in (r for r in rows if "codes" in r):
            out += ["", *wrap(f"{r['text']} [{r['source']}]", "# ")]
            for name, d in [(r["id"].upper(), r["codes"])] + [(f"{r['id'].upper()}_{k.upper()}", r[k]) for k in ("reserved", "vendor") if k in r]:
                out += [f"{name} = {{" + ", ".join(f'"{k}": {v}' for k, v in d.items()) + "}" if isinstance(d, dict) else f"{name} = {tuple(d)}"]
    out += ["", "# name: (offset, bytes, bits that can be written, value after a reset, bits of it that are known then, {field: (high bit, low bit, access)})"]
    for space, name in ((None, "REGISTERS"), ("aon", "REGISTERS_AON")):
        out.append(f"{name} = {{")
        for r, g in registers(rules):
            if r.get("space") == space:
                fields = ", ".join(f'"{f["name"]}": ({f["hi"]}, {f["lo"]}, "{f["access"]}")' for f in g.fields)
                out.append(f'    "{r["name"]}": (0x{r["offset"]:03X}, {r["bytes"]}, 0x{g.rw:X}, 0x{g.reset:X}, 0x{(1 << 8 * r["bytes"]) - 1 & ~g.state:X}, {{{fields}}}),')
        out.append("}")
    out += ["", "# rule: (smallest, largest, unit) of a measured value", "LIMITS = {"]
    for r in (r for r in rules if r["kind"] == "limit"):
        low, high = r.get("min", r.get("equal")), r.get("max", r.get("equal"))
        if isinstance(low, str):                        # another field of the same row, not a number
            continue
        out.append(f'    "{r["id"]}": ({low!r}, {high!r}, "{r.get("unit", "")}"),')
    return "\n".join(out + ["}", ""])


# ------------------------------------------------------------------------------------------- for people
def table(head, rows):
    cell = lambda x: str(x).replace("|", "\\|").replace("\n", " ")                               # noqa: E731
    return ["| " + " | ".join(head) + " |", "|---" * len(head) + "|", *("| " + " | ".join(map(cell, r)) + " |" for r in rows), ""]


def text(rules):
    kinds = {k: sum(r["kind"] == k for r in rules) for k in ("const", "code", "range", "invariant", "limit")}
    out = ["# Rules", "", f"{HEAD} `rules/matrix.md` shows who keeps them.", "",
           f"{len(rules.rows)} rules: {kinds['const']} numbers, {kinds['code']} tables of codes and registers, {kinds['range']} ranges of parameters, {kinds['invariant']} properties, "
           f"{kinds['limit']} bounds of measured values. `l.` is a line of the text version of the specification, a decision stands in `docs/design/hbf_die_errata.md`.", ""]
    for part, title in PARTS.items():
        rows = [r for r in rules if r["part"] == part]
        if not rows:
            continue
        out += [f"## {title}", ""]
        if x := [r for r in rows if r["kind"] == "const"]:
            out += ["### Numbers", "", *table(("Rule", "Value", "What it says", "Source"), [(f"`{r['id']}`", f"{r['value']:,} {r.get('unit', '')}".strip(), r["text"], r["source"]) for r in x])]
        if x := [r for r in rows if "codes" in r]:
            out += ["### Codes", ""]
            for r in x:
                w = (codes_width(r) + 3) // 4
                rest = [f"{k}: {', '.join(f'0x{c:X}' for c in r[k])}" for k in ("reserved", "vendor") if k in r]
                out += [f"**`{r['id']}`** {r['text']} ({r['source']})", "", ", ".join(f"0x{v:0{w}X} {k.replace('_', ' ')}" for k, v in r["codes"].items()) + "".join(f"; {x}" for x in rest), ""]
        regs = [(r, g) for r, g in registers(rules) if r["part"] == part]
        for space, name in ((None, "Registers of a channel"), ("aon", "Registers of the always-on part")):
            if x := [(r, g) for r, g in regs if r.get("space") == space]:
                out += [f"### {name}", ""]
                out += table(("Offset", "Register", "Bits", "Field", "Access", "After a reset", "Meaning"),
                             [row for r, g in x for row in [(f"0x{r['offset']:03X}", f"**{r['name']}**", "", "", "", "", f"{r['text']} ({r['source']})")] +
                              [("", "", f["bits"], f["name"], f["access"], "state" if f["value"] is None else f"0x{f['value']:X}",
                                f.get("text", "") + (f" Allowed: {f['allowed']}." if "allowed" in f else "")) for f in g.fields]])
        if x := [r for r in rows if r["kind"] == "range"]:
            out += ["### Ranges of parameters", "", *table(("Rule", "What it says", "Modules", "Has to be taken", "Has to be refused"), [(f"`{r['id']}`", r["text"], ", ".join(r["modules"]),
                    *("; ".join(", ".join(f"{k} {v}" for k, v in s.items()) for s in r[k]) for k in ("inside", "outside"))) for r in x])]
        if x := [r for r in rows if r["kind"] == "invariant"]:
            out += ["### Properties", "", *table(("Rule", "What it says", "Module", "As an expression", "Source"), [(f"`{r['id']}`", r["text"], r["module"],
                    f"`{r['when']}` → `{r['then']}`" + f", {r.get('after')} cycles later" * bool(r.get("after")) if "when" in r else
                    f"as long as `{r['hold']}`" + (f" and not `{r['unless']}`" if "unless" in r else "") + f": `{r['keep']}` stays", r["source"]) for r in x])]
        if x := [r for r in rows if r["kind"] == "limit"]:
            bound = lambda r: " and ".join(f"{w} " + (f"`{r[k]}` of the same row" if isinstance(r[k], str) else f"{r[k]:,}") for k, w in (("min", "at least"), ("max", "at most"), ("equal", "exactly")) if k in r)       # noqa: E731
            out += ["### Bounds", "", *table(("Rule", "What it says", "Bound", "File", "Source"), [(f"`{r['id']}`", r["text"], f"{bound(r)} {r.get('unit', '')}".strip() if "file" in r else "tests only", f"`{r['file']}`" if "file" in r else "", r["source"]) for r in x])]
    if x := [r for r in rules if r.get("differs")]:
        out += ["## Where we leave the specification", "", *table(("Rule", "What is different, and why"), [(f"`{r['id']}`", r["differs"]) for r in x])]
    if x := [r for r in rules if r.get("open")]:
        out += ["## Nobody has decided yet", "", *table(("Rule", "Question"), [(f"`{r['id']}`", r["open"]) for r in x])]
    return "\n".join(out)


FILES = {"hbf_rules_pkg.sv": package, "hbf_rules_bind.sv": bind, "hbf_rules.py": python, "rules.md": text}


def main():
    from check import Rules
    old = []
    for name, make in FILES.items():
        path, new = HERE / "gen" / name, make(Rules())
        if "--check" in sys.argv:
            old += [] if path.exists() and path.read_text() == new else [name]
        else:
            path.parent.mkdir(exist_ok=True)
            path.write_text(new)
            print(f"rules/gen/{name}: {len(new.splitlines())} lines")
    for name in old:
        print(f"rules/gen/{name} is not what the rules of today give: python rules/gen.py")
    sys.exit(bool(old))


if __name__ == "__main__":
    main()
