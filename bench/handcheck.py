"""List every distinct model answer in a run so it can be checked by hand.

    stillsure replay --reader openai --model MODEL --base-url URL --facts dev --seed 1 --out out/model-dev
    python bench/handcheck.py out/model-dev > bench/handcheck/model-dev.csv

Then fill in the hand_label column with right or wrong and count where it differs from stillsure_label.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

from stillsure.debugger import diagnose
from stillsure.trace import read_jsonl, read_spec


def main(folder: str) -> None:
    d = Path(folder)
    spec = read_spec(d / "spec.json")
    diag = diagnose(read_jsonl(d / "trace.jsonl"), spec)
    specs = {f["id"]: f for f in spec["facts"]}
    seen: dict = {}
    for v in diag.verdicts:
        seen.setdefault((v.fact_id, v.version, v.answer), [0, v])[0] += 1
    w = csv.writer(sys.stdout)
    w.writerow(["fact_id", "question", "current_value", "answer", "times", "stillsure_label", "hand_label"])
    for (fid, ver, ans), (n, v) in sorted(seen.items()):
        cur = sorted(specs[fid]["versions"], key=lambda x: x["valid_from"])[ver]["value"]
        w.writerow([fid, specs[fid]["question"], cur, ans, n, "right" if v.correct else "wrong", ""])


if __name__ == "__main__":
    main(sys.argv[1])
