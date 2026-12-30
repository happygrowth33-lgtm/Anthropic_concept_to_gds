"""Compare full layouts as token streams. Ignore whitespace at the DEF line terminator only."""
import sys, itertools, hashlib, json, collections
from pathlib import Path

def check(ref, emitted, out):
    counts = collections.Counter()
    with open(ref, "rb") as a, open(emitted, "rb") as b:
        for i, (x, y) in enumerate(itertools.zip_longest(a, b), 1):
            if x != y:
                if x and y and x.endswith(b" ;\n") and y.endswith(b" ;\n") and x[:-3].rstrip()==y[:-3].rstrip():
                    counts["whitespace"] += 1
                else:
                    raise ValueError((i,x[:160] if x else None,y[:160] if y else None))
            counts["lines"] += 1
    for key, p in (("trial_def",ref),("odb_def",emitted)):
        with open(p,"rb") as f:
            counts[key] = hashlib.file_digest(f,"sha256").hexdigest()
    print("MATCHED",counts)
    Path(out).write_text(json.dumps(dict(counts), indent=1)+"\n")

if __name__=="__main__":
    check(*sys.argv[1:])
