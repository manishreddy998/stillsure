"""Score a model run against hand labels.

    python bench/score_handcheck.py out/model-heldout bench/handcheck/model-heldout.csv

StillSure's verdict is compared with the hand label. For answers that are wrong by hand label, its stage is compared
with the stage from note provenance in truth.jsonl.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

from stillsure.debugger import STAGES, diagnose
from stillsure.trace import read_jsonl, read_spec


def score(folder: str, labels: str) -> dict:
    d = Path(folder)
    spec = read_spec(d / "spec.json")
    diag = diagnose(read_jsonl(d / "trace.jsonl"), spec)
    truth = read_jsonl(d / "truth.jsonl")
    hand = {(r["fact_id"], r["current_value"], r["answer"]): r["hand_label"] for r in csv.DictReader(open(labels))}
    values = {}
    for f in spec["facts"]:
        values[f["id"]] = [v["value"] for v in sorted(f["versions"], key=lambda x: x["valid_from"])]
    verdicts = {(v.session, v.fact_id): v for v in diag.verdicts}
    c = Counter()
    for t in truth:
        v = verdicts[(t["session"], t["fact_id"])]
        label = hand[(t["fact_id"], values[t["fact_id"]][v.version], v.answer)]
        right = label == "right"
        c["answers"] += 1
        c["hand_wrong"] += not right
        c["verdict_agree"] += v.correct == right
        c["false_alarm"] += (not v.correct) and right
        c["miss"] += v.correct and not right
        if not right:
            c["wrong_and_sure"] += v.sure
            c[f"{t['stage_if_wrong']}_n"] += 1
            c[f"{t['stage_if_wrong']}_ok"] += v.stage == t["stage_if_wrong"]
    out = dict(c)
    out["stage_accuracy"] = {s: (c[f"{s}_ok"] / c[f"{s}_n"] if c[f"{s}_n"] else None) for s in STAGES}
    out["stage_accuracy_overall"] = sum(c[f"{s}_ok"] for s in STAGES) / max(1, c["hand_wrong"])
    return out


if __name__ == "__main__":
    print(json.dumps(score(sys.argv[1], sys.argv[2]), indent=1))
