"""What the tests share with the runner: the seed, and the numbers that they have measured, kept in
results/<tag>.json next to the verdicts."""
import json
import os
from pathlib import Path

SHIFT = 1000 * (int(os.environ.get("SEED", "1")) - 1)       # added to the seed of every random generator


def save(**rows):
    if "TAG" not in os.environ:
        return
    f = Path(os.environ["RESULTS"]) / f"{os.environ['TAG']}.json"
    d = json.loads(f.read_text()) if f.exists() else {}
    d.setdefault("measured", {}).update(rows)
    f.write_text(json.dumps(d, indent=1) + "\n")
