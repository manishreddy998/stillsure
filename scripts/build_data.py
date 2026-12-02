"""Build the fact set and filler sentences from LongMemEval.

Source is the cleaned LongMemEval oracle file on Hugging Face (MIT license).
https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned

    curl -L -o data-raw/longmemeval_oracle.json \
      https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/main/longmemeval_oracle.json
    python scripts/build_data.py data-raw/longmemeval_oracle.json

Only knowledge update questions are used as facts. For each one, the old and new value were labeled by hand in
scripts/labels.json. This script finds the real user sentence that states each value and keeps it unchanged.
Filler sentences are real user sentences from the other question types.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from stillsure.values import about, content_words, mentions  # noqa: E402

OUT = ROOT / "src" / "stillsure" / "data"
FILLER_COUNT = 2400
_SPLIT = re.compile(r"(?<!\bDr\.)(?<!\bMr\.)(?<!\bMrs\.)(?<!\bMs\.)(?<!\bSt\.)(?<=[.!?])\s+")


def sentences(text: str) -> list[str]:
    out = []
    for part in text.split("\n"):
        out.extend(s.strip() for s in _SPLIT.split(part) if s.strip())
    return out


def user_sentences(session: list[dict]) -> list[str]:
    return [s for turn in session if turn["role"] == "user" for s in sentences(turn["content"])]


def pick(session: list[dict], want: list[str], avoid: list[str], topic: set[str]) -> str | None:
    found = [s for s in user_sentences(session) if mentions(s, want) and not mentions(s, avoid)]
    on_topic = [s for s in found if about(s, topic, 1)]
    return (on_topic or found or [None])[0]


def stable_hash(text: str) -> int:
    return int(hashlib.sha1(text.encode()).hexdigest()[:8], 16)


def main(path: str) -> None:
    data = json.loads(Path(path).read_text())
    by_id = {x["question_id"]: x for x in data}
    labels = json.loads((ROOT / "scripts" / "labels.json").read_text())
    facts, dropped = [], []
    for lab in labels:
        item = by_id[lab["qid"]]
        topic = content_words(item["question"])
        old_s, new_s = item["haystack_sessions"]
        old_text = pick(old_s, lab["old"], lab["new"], topic)
        new_text = pick(new_s, lab["new"], lab["old"], topic)
        if not old_text or not new_text:
            dropped.append(lab["qid"])
            continue
        facts.append(
            {
                "id": lab["qid"],
                "question": item["question"],
                "answer": item["answer"],
                "split": "heldout" if stable_hash(lab["qid"]) % 3 == 0 else "dev",
                "versions": [
                    {"value": lab["old"][0], "aliases": lab["old"], "text": old_text},
                    {"value": lab["new"][0], "aliases": lab["new"], "text": new_text},
                ],
            }
        )
    used = {f["id"] for f in facts}
    pool = set()
    for x in data:
        if x["question_type"] == "knowledge-update" or x["question_id"] in used:
            continue
        for session in x["haystack_sessions"]:
            for s in user_sentences(session):
                if 40 <= len(s) <= 200 and "\n" not in s:
                    pool.add(s)
    filler = sorted(pool, key=stable_hash)[:FILLER_COUNT]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "facts.json").write_text(json.dumps(facts, indent=1, ensure_ascii=False) + "\n")
    (OUT / "filler.json").write_text(json.dumps(sorted(filler), indent=0, ensure_ascii=False) + "\n")
    dev = sum(f["split"] == "dev" for f in facts)
    print(f"facts {len(facts)} (dev {dev}, heldout {len(facts) - dev}), dropped {dropped}, filler {len(filler)}")


if __name__ == "__main__":
    main(sys.argv[1])
